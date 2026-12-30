from __future__ import annotations

import asyncio
from typing import Any

import httpx

from app.modules.connectors.adapters.base import (
    AttachmentRef,
    ConnectorError,
    ConnectorPermissionError,
    ConnectorRateLimitError,
    ConnectionTestResult,
    DiscoveryPage,
    RateLimiter,
    SourceItem,
    SourceVersion,
    parse_iso_dt,
)


class JiraConnector:
    """Official Atlassian Jira Cloud REST API v3 adapter."""

    connector_type = "jira"
    is_mock = False

    def __init__(
        self,
        base_url: str,
        api_token: str,
        *,
        email: str | None = None,
        rate_limit_rpm: int = 240,
        transport: httpx.AsyncBaseTransport | None = None,
        max_retries: int = 2,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._limiter = RateLimiter(rate_limit_rpm)
        self._max_retries = max_retries
        self._auth = (email, api_token) if email else None
        self._headers = (
            {"Accept": "application/json"}
            if email
            else {"Accept": "application/json", "Authorization": f"Bearer {api_token}"}
        )
        self._transport = transport

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        for attempt in range(self._max_retries + 1):
            await self._limiter.acquire()
            async with httpx.AsyncClient(
                transport=self._transport,
                headers=self._headers,
                auth=self._auth,
                timeout=20.0,
            ) as client:
                resp = await client.get(url, params=params)
            if resp.status_code in (401, 403):
                raise ConnectorPermissionError(f"Jira denied access ({resp.status_code}) on {path}")
            if resp.status_code == 429:
                if attempt >= self._max_retries:
                    raise ConnectorRateLimitError(f"Jira rate limit exceeded on {path}")
                retry_after = float(resp.headers.get("Retry-After", "0.25"))
                await asyncio.sleep(min(retry_after, 5.0))
                continue
            if resp.status_code >= 400:
                raise ConnectorError(f"Jira API error {resp.status_code} on {path}")
            return resp.json()
        raise ConnectorError("Unexpected retry exit")

    async def test_connection(self) -> ConnectionTestResult:
        try:
            await self._get("/rest/api/3/myself")
            return ConnectionTestResult(ok=True, status="healthy", source_mode="live", message="Jira REST v3 reachable.")
        except ConnectorPermissionError as exc:
            return ConnectionTestResult(ok=False, status="error", source_mode="live", message=str(exc))
        except ConnectorError as exc:
            return ConnectionTestResult(ok=False, status="degraded", source_mode="live", message=str(exc))

    def _issue_to_item(self, issue: dict[str, Any]) -> SourceItem:
        fields = issue.get("fields") or {}
        comments = ((fields.get("comment") or {}).get("comments")) or []
        links = fields.get("issuelinks") or []
        histories = ((issue.get("changelog") or {}).get("histories")) or []

        comment_text = "\n".join(
            f"Comment ({(c.get('author') or {}).get('displayName', 'unknown')}): {c.get('body', '')}"
            for c in comments
        )
        transitions = [
            f"{h.get('created', '')}: {it.get('field')} {it.get('fromString')} -> {it.get('toString')}"
            for h in histories
            for it in h.get("items", [])
            if it.get("field") == "status"
        ]
        related = []
        for lk in links:
            target = lk.get("outwardIssue") or lk.get("inwardIssue") or {}
            if target.get("key"):
                related.append(target["key"])

        summary = fields.get("summary", "")
        desc = fields.get("description") or ""
        text_parts = [f"Summary: {summary}", f"Description: {desc}"]
        if transitions:
            text_parts.append("Status transitions:\n" + "\n".join(transitions))
        if comment_text:
            text_parts.append(comment_text)

        return SourceItem(
            external_id=issue["key"],
            source_type="jira_issue",
            title=summary,
            url=f"{self.base_url}/browse/{issue['key']}",
            content_text="\n\n".join(text_parts),
            version_label=f"rev-{len(histories) or 1}",
            revision_number=len(histories) or 1,
            owner_name=(fields.get("assignee") or {}).get("displayName"),
            author_name=(fields.get("reporter") or {}).get("displayName"),
            approval_status="unknown",
            modified_at=parse_iso_dt(fields.get("updated")),
            labels=list(fields.get("labels") or []),
            related_external_ids=related,
            is_mock=False,
            metadata={
                "issue_type": (fields.get("issuetype") or {}).get("name"),
                "status": (fields.get("status") or {}).get("name"),
                "changelog_count": len(histories),
                "comment_count": len(comments),
            },
        )

    async def discover(self, scope: str, *, cursor: str | None = None, page_size: int = 50) -> DiscoveryPage:
        start_at = int(cursor) if cursor else 0
        data = await self._get(
            "/rest/api/3/search",
            params={
                "jql": f"project = {scope} ORDER BY updated DESC",
                "startAt": start_at,
                "maxResults": page_size,
                "expand": "changelog",
                "fields": "summary,description,issuetype,status,labels,comment,issuelinks,assignee,reporter,updated",
            },
        )
        issues = data.get("issues", [])
        total = int(data.get("total", len(issues)))
        next_start = start_at + len(issues)
        next_cursor = str(next_start) if next_start < total and issues else None
        return DiscoveryPage(items=[self._issue_to_item(i) for i in issues], next_cursor=next_cursor)

    async def fetch_item(self, external_id: str) -> SourceItem:
        issue = await self._get(f"/rest/api/3/issue/{external_id}", params={"expand": "changelog"})
        return self._issue_to_item(issue)

    async def list_versions(self, external_id: str) -> list[SourceVersion]:
        issue = await self._get(f"/rest/api/3/issue/{external_id}", params={"expand": "changelog"})
        histories = ((issue.get("changelog") or {}).get("histories")) or []
        return [
            SourceVersion(
                version_label=f"rev-{idx + 1}",
                revision_number=idx + 1,
                content_text="; ".join(
                    f"{it.get('field')}: {it.get('fromString')} -> {it.get('toString')}"
                    for it in h.get("items", [])
                ),
                author_name=(h.get("author") or {}).get("displayName"),
                approval_status="unknown",
                modified_at=parse_iso_dt(h.get("created")),
            )
            for idx, h in enumerate(histories)
        ]

    async def list_attachments(self, external_id: str) -> list[AttachmentRef]:
        issue = await self._get(f"/rest/api/3/issue/{external_id}", params={"fields": "attachment"})
        atts = (issue.get("fields") or {}).get("attachment") or []
        return [
            AttachmentRef(
                external_id=str(a["id"]),
                filename=a.get("filename", ""),
                media_type=a.get("mimeType", "application/octet-stream"),
                size_bytes=int(a.get("size", 0)),
                download_url=a.get("content", ""),
            )
            for a in atts
        ]

    async def sync_incremental(self, scope: str, *, cursor: str | None = None) -> DiscoveryPage:
        return await self.discover(scope, cursor=cursor)
