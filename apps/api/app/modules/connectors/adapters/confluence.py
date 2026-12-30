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


class ConfluenceConnector:
    """Official Atlassian Confluence Cloud REST API v2 adapter."""

    connector_type = "confluence"
    is_mock = False

    def __init__(
        self,
        base_url: str,
        api_token: str,
        *,
        email: str | None = None,
        rate_limit_rpm: int = 180,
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
                raise ConnectorPermissionError(f"Confluence denied access ({resp.status_code}) on {path}")
            if resp.status_code == 429:
                if attempt >= self._max_retries:
                    raise ConnectorRateLimitError(f"Confluence rate limit exceeded on {path}")
                retry_after = float(resp.headers.get("Retry-After", "0.25"))
                await asyncio.sleep(min(retry_after, 5.0))
                continue
            if resp.status_code >= 400:
                raise ConnectorError(f"Confluence API error {resp.status_code} on {path}")
            return resp.json()
        raise ConnectorError("Unexpected retry exit")

    async def test_connection(self) -> ConnectionTestResult:
        try:
            await self._get("/api/v2/spaces", params={"limit": 1})
            return ConnectionTestResult(ok=True, status="healthy", source_mode="live", message="Confluence REST v2 reachable.")
        except ConnectorPermissionError as exc:
            return ConnectionTestResult(ok=False, status="error", source_mode="live", message=str(exc))
        except ConnectorError as exc:
            return ConnectionTestResult(ok=False, status="degraded", source_mode="live", message=str(exc))

    async def discover(self, scope: str, *, cursor: str | None = None, page_size: int = 50) -> DiscoveryPage:
        params: dict[str, Any] = {"space-key": scope, "limit": page_size, "body-format": "storage"}
        if cursor:
            params["cursor"] = cursor
        data = await self._get("/api/v2/pages", params=params)
        items: list[SourceItem] = []
        for p in data.get("results", []):
            body = ((p.get("body") or {}).get("storage") or {}).get("value", "")
            ver = p.get("version") or {}
            items.append(
                SourceItem(
                    external_id=str(p["id"]),
                    source_type="confluence_page",
                    title=p.get("title", ""),
                    url=f"{self.base_url}{(p.get('_links') or {}).get('webui', '')}",
                    content_text=body,
                    version_label=f"v{ver.get('number', 1)}",
                    revision_number=ver.get("number"),
                    parent_external_id=str(p["parentId"]) if p.get("parentId") else None,
                    owner_name=p.get("ownerId"),
                    author_name=ver.get("authorId"),
                    approval_status="approved" if p.get("status") == "current" else str(p.get("status", "unknown")),
                    modified_at=parse_iso_dt(ver.get("createdAt")),
                    labels=[lbl.get("name", "") for lbl in (p.get("labels") or {}).get("results", [])],
                    acl_principals=list(p.get("aclPrincipals", [])),
                    is_mock=False,
                    metadata={"space_key": scope, "status": p.get("status")},
                )
            )
        next_link = (data.get("_links") or {}).get("next")
        next_cursor = None
        if next_link and "cursor=" in next_link:
            next_cursor = next_link.split("cursor=", 1)[1].split("&", 1)[0]
        return DiscoveryPage(items=items, next_cursor=next_cursor)

    async def fetch_item(self, external_id: str) -> SourceItem:
        p = await self._get(f"/api/v2/pages/{external_id}", params={"body-format": "storage"})
        body = ((p.get("body") or {}).get("storage") or {}).get("value", "")
        ver = p.get("version") or {}
        return SourceItem(
            external_id=str(p["id"]),
            source_type="confluence_page",
            title=p.get("title", ""),
            url=f"{self.base_url}{(p.get('_links') or {}).get('webui', '')}",
            content_text=body,
            version_label=f"v{ver.get('number', 1)}",
            revision_number=ver.get("number"),
            parent_external_id=str(p["parentId"]) if p.get("parentId") else None,
            author_name=ver.get("authorId"),
            approval_status="approved" if p.get("status") == "current" else "unknown",
            modified_at=parse_iso_dt(ver.get("createdAt")),
            attachments=await self.list_attachments(external_id),
            is_mock=False,
        )

    async def list_versions(self, external_id: str) -> list[SourceVersion]:
        data = await self._get(f"/api/v2/pages/{external_id}/versions", params={"limit": 50})
        return [
            SourceVersion(
                version_label=f"v{v.get('number', idx + 1)}",
                revision_number=v.get("number"),
                content_text=v.get("message") or "",
                author_name=(v.get("author") or {}).get("displayName"),
                approval_status="superseded" if idx > 0 else "approved",
                modified_at=parse_iso_dt(v.get("createdAt")),
                metadata={"minorEdit": v.get("minorEdit", False)},
            )
            for idx, v in enumerate(data.get("results", []))
        ]

    async def list_attachments(self, external_id: str) -> list[AttachmentRef]:
        data = await self._get(f"/api/v2/pages/{external_id}/attachments", params={"limit": 50})
        return [
            AttachmentRef(
                external_id=str(a["id"]),
                filename=a.get("title", ""),
                media_type=a.get("mediaType", "application/octet-stream"),
                size_bytes=int(a.get("fileSize", 0)),
                download_url=f"{self.base_url}{(a.get('_links') or {}).get('download', '')}",
            )
            for a in data.get("results", [])
        ]

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        for attempt in range(self._max_retries + 1):
            await self._limiter.acquire()
            async with httpx.AsyncClient(
                transport=self._transport,
                headers={**self._headers, "Content-Type": "application/json"},
                auth=self._auth,
                timeout=25.0,
            ) as client:
                resp = await client.request(method, url, params=params, json=json_body)
            if resp.status_code in (401, 403):
                raise ConnectorPermissionError(f"Confluence denied access ({resp.status_code}) on {method} {path}")
            if resp.status_code == 429:
                if attempt >= self._max_retries:
                    raise ConnectorRateLimitError(f"Confluence rate limit exceeded on {method} {path}")
                retry_after = float(resp.headers.get("Retry-After", "0.25"))
                await asyncio.sleep(min(retry_after, 5.0))
                continue
            if resp.status_code >= 400:
                raise ConnectorError(f"Confluence API error {resp.status_code} on {method} {path}")
            return resp.json()
        raise ConnectorError("Unexpected retry exit")

    async def get_space_id(self, space_key: str) -> str:
        data = await self._get("/api/v2/spaces", params={"keys": space_key, "limit": 1})
        results = data.get("results", [])
        if not results:
            raise ConnectorError(f"Confluence space key '{space_key}' not found.")
        return str(results[0]["id"])

    async def create_page(
        self,
        *,
        space_key: str,
        title: str,
        storage_html: str,
        status: str = "current",
    ) -> dict[str, Any]:
        """Publish a new page via Confluence Cloud REST API v2."""
        space_id = await self.get_space_id(space_key)
        payload = {
            "spaceId": space_id,
            "status": status,
            "title": title,
            "body": {"representation": "storage", "value": storage_html},
        }
        data = await self._request("POST", "/api/v2/pages", json_body=payload)
        webui = (data.get("_links") or {}).get("webui", "")
        return {
            "page_id": str(data["id"]),
            "version": int((data.get("version") or {}).get("number", 1)),
            "url": f"{self.base_url}{webui}" if webui else f"{self.base_url}/wiki/spaces/{space_key}/pages/{data['id']}",
        }

    async def update_page(
        self,
        *,
        page_id: str,
        title: str,
        storage_html: str,
        version_number: int,
        message: str = "Published by APILA Publisher Agent",
        status: str = "current",
    ) -> dict[str, Any]:
        """Update an existing page via Confluence Cloud REST API v2."""
        payload = {
            "id": str(page_id),
            "status": status,
            "title": title,
            "body": {"representation": "storage", "value": storage_html},
            "version": {"number": version_number, "message": message},
        }
        data = await self._request("PUT", f"/api/v2/pages/{page_id}", json_body=payload)
        webui = (data.get("_links") or {}).get("webui", "")
        return {
            "page_id": str(data["id"]),
            "version": int((data.get("version") or {}).get("number", version_number)),
            "url": f"{self.base_url}{webui}" if webui else f"{self.base_url}/wiki/pages/{data['id']}",
        }

    async def sync_incremental(self, scope: str, *, cursor: str | None = None) -> DiscoveryPage:
        return await self.discover(scope, cursor=cursor)
