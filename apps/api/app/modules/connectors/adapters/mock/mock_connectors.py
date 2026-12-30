from __future__ import annotations

import json
from pathlib import Path

from app.core.config import REPO_ROOT
from app.modules.connectors.adapters.base import (
    AttachmentRef,
    ConnectorPermissionError,
    ConnectionTestResult,
    DiscoveryPage,
    SourceItem,
    SourceVersion,
    parse_iso_dt,
)

DEMO_DIR = REPO_ROOT / "seed" / "enterprise_demo"


def _load_json(rel_path: str) -> dict:
    return json.loads((DEMO_DIR / rel_path).read_text(encoding="utf-8"))


class MockEnterpriseConnector:
    """Explicitly labelled mock adapter backed by seed/enterprise_demo/ JSON fixtures."""

    is_mock = True

    def __init__(self, connector_type: str, demo_dir: Path | None = None) -> None:
        self.connector_type = connector_type
        self._dir = demo_dir or DEMO_DIR

    def _raw_entries(self) -> list[dict]:
        if self.connector_type == "confluence":
            return json.loads((self._dir / "confluence" / "pages.json").read_text(encoding="utf-8"))["pages"]
        if self.connector_type == "jira":
            return json.loads((self._dir / "jira" / "issues.json").read_text(encoding="utf-8"))["issues"]
        if self.connector_type == "github":
            gh_file = self._dir / "github" / "items.json"
            if gh_file.exists():
                return json.loads(gh_file.read_text(encoding="utf-8"))["items"]
            return []
        if self.connector_type in ("sharepoint", "api", "upload"):
            return json.loads((self._dir / "sharepoint" / "items.json").read_text(encoding="utf-8"))["items"]
        return []

    def _source_type(self, raw: dict) -> str:
        if raw.get("source_type"):
            return str(raw["source_type"])
        if self.connector_type == "confluence":
            return "confluence_page"
        if self.connector_type == "jira":
            return "jira_issue"
        if self.connector_type == "github":
            return "github_doc"
        if raw.get("external_id", "").startswith("OAS-"):
            return "api_spec"
        return "sharepoint_file"

    def _to_item(self, raw: dict) -> SourceItem:
        denied = bool(raw.get("simulate_403", False))
        atts = [AttachmentRef(**a) for a in raw.get("attachments", [])]
        return SourceItem(
            external_id=raw["external_id"],
            source_type=self._source_type(raw),
            title=raw["title"],
            url=raw["url"],
            content_text="" if denied else raw.get("content_text", ""),
            version_label=raw.get("version_label", "v1"),
            revision_number=raw.get("revision_number"),
            parent_external_id=raw.get("parent_external_id"),
            owner_name=raw.get("owner_name"),
            author_name=raw.get("author_name"),
            approval_status=raw.get("approval_status", "unknown"),
            modified_at=parse_iso_dt(raw.get("modified_at")),
            labels=list(raw.get("labels", [])),
            acl_principals=list(raw.get("acl_principals", [])),
            attachments=atts,
            related_external_ids=list(raw.get("related_external_ids", [])),
            metadata={
                "is_mock": True,
                "comments": raw.get("comments", []),
                "changelog": raw.get("changelog", []),
                "era_label": raw.get("era_label"),
                "repo": raw.get("repo"),
                "scope": raw.get("scope"),
            },
            is_mock=True,
            access_denied=denied,
            access_error=(
                "403 Forbidden during mock sync — caller lacks required principal; failed closed."
                if denied
                else None
            ),
        )

    async def test_connection(self) -> ConnectionTestResult:
        entries = self._raw_entries()
        has_403 = any(e.get("simulate_403") for e in entries)
        if has_403:
            return ConnectionTestResult(
                ok=True,
                status="degraded",
                source_mode="mock",
                message="Mock adapter reachable; 1 restricted item simulates 403 Forbidden (fail closed).",
            )
        return ConnectionTestResult(
            ok=True,
            status="healthy",
            source_mode="mock",
            message=f"Mock {self.connector_type} adapter healthy ({len(entries)} illustrative records; no live API called).",
        )

    async def discover(self, scope: str, *, cursor: str | None = None, page_size: int = 50) -> DiscoveryPage:
        entries = self._raw_entries()
        sc = (scope or "default").strip()
        if sc and sc.lower() not in ("default", "all", "*"):
            if sc.startswith("org:"):
                prefix = sc.split(":", 1)[1].strip().lower() + "/"
                scoped = [e for e in entries if str(e.get("repo", e.get("scope", ""))).lower().startswith(prefix)]
            else:
                scoped = [
                    e for e in entries
                    if str(e.get("scope", "")).lower() == sc.lower()
                    or str(e.get("repo", "")).lower() == sc.lower()
                    or str(e.get("external_id", "")).lower().startswith(sc.lower())
                ]
            if scoped:
                entries = scoped
        offset = int(cursor) if cursor else 0
        slice_ = entries[offset : offset + page_size]
        next_cursor = str(offset + page_size) if offset + page_size < len(entries) else None
        return DiscoveryPage(items=[self._to_item(e) for e in slice_], next_cursor=next_cursor)

    async def fetch_item(self, external_id: str) -> SourceItem:
        for raw in self._raw_entries():
            if raw["external_id"] == external_id:
                if raw.get("simulate_403"):
                    raise ConnectorPermissionError(
                        f"403 Forbidden on {external_id}: caller lacks {raw.get('acl_principals')}"
                    )
                return self._to_item(raw)
        raise KeyError(f"Mock item not found: {external_id}")

    async def list_versions(self, external_id: str) -> list[SourceVersion]:
        for raw in self._raw_entries():
            if raw["external_id"] == external_id:
                if raw.get("simulate_403"):
                    raise ConnectorPermissionError(f"403 Forbidden listing versions for {external_id}")
                versions = raw.get("versions") or []
                if versions:
                    return [
                        SourceVersion(
                            version_label=v["version_label"],
                            revision_number=v.get("revision_number"),
                            content_text=v.get("content_text", ""),
                            author_name=v.get("author_name"),
                            approval_status=v.get("approval_status", "unknown"),
                            modified_at=parse_iso_dt(v.get("modified_at")),
                        )
                        for v in versions
                    ]
                # Fallback single current version (e.g. Jira)
                return [
                    SourceVersion(
                        version_label=raw.get("version_label", "rev-1"),
                        revision_number=raw.get("revision_number"),
                        content_text=raw.get("content_text", ""),
                        author_name=raw.get("author_name"),
                        approval_status=raw.get("approval_status", "unknown"),
                        modified_at=parse_iso_dt(raw.get("modified_at")),
                    )
                ]
        return []

    async def list_attachments(self, external_id: str) -> list[AttachmentRef]:
        for raw in self._raw_entries():
            if raw["external_id"] == external_id:
                return [AttachmentRef(**a) for a in raw.get("attachments", [])]
        return []

    async def sync_incremental(self, scope: str, *, cursor: str | None = None) -> DiscoveryPage:
        return await self.discover(scope, cursor=cursor)
