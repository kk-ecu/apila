from __future__ import annotations

from typing import Any

import httpx

from app.modules.connectors.adapters.base import (
    AttachmentRef,
    ConnectorError,
    ConnectorPermissionError,
    ConnectionTestResult,
    DiscoveryPage,
    RateLimiter,
    SourceItem,
    SourceVersion,
    parse_iso_dt,
)


class SharePointConnector:
    """Official Microsoft Graph SharePoint adapter (recommends Sites.Selected scope)."""

    connector_type = "sharepoint"
    is_mock = False

    def __init__(
        self,
        base_url: str,
        access_token: str,
        *,
        rate_limit_rpm: int = 90,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._limiter = RateLimiter(rate_limit_rpm)
        self._headers = {
            "Accept": "application/json",
            "Authorization": f"Bearer {access_token}",
        }
        self._transport = transport

    async def _get(self, url_or_path: str) -> dict[str, Any]:
        url = url_or_path if url_or_path.startswith("http") else f"{self.base_url}{url_or_path}"
        await self._limiter.acquire()
        async with httpx.AsyncClient(
            transport=self._transport,
            headers=self._headers,
            timeout=20.0,
        ) as client:
            resp = await client.get(url)
        if resp.status_code in (401, 403):
            raise ConnectorPermissionError(
                f"SharePoint denied access ({resp.status_code}) on {url_or_path}; failing closed."
            )
        if resp.status_code >= 400:
            raise ConnectorError(f"Microsoft Graph API error {resp.status_code} on {url_or_path}")
        return resp.json()

    async def test_connection(self) -> ConnectionTestResult:
        try:
            await self._get("/drives")
            return ConnectionTestResult(ok=True, status="healthy", source_mode="live", message="Microsoft Graph SharePoint reachable.")
        except ConnectorPermissionError as exc:
            return ConnectionTestResult(ok=False, status="error", source_mode="live", message=str(exc))
        except ConnectorError as exc:
            return ConnectionTestResult(ok=False, status="degraded", source_mode="live", message=str(exc))

    async def _item_permissions(self, drive_id: str, item_id: str) -> list[str]:
        try:
            data = await self._get(f"/drives/{drive_id}/items/{item_id}/permissions")
            principals: list[str] = []
            for p in data.get("value", []):
                g = p.get("grantedToV2") or p.get("grantedTo") or {}
                for key in ("group", "user", "siteGroup"):
                    ident = (g.get(key) or {}).get("displayName") or (g.get(key) or {}).get("id")
                    if ident:
                        principals.append(str(ident))
            return sorted(set(principals))
        except ConnectorPermissionError:
            return ["restricted-unknown"]

    async def discover(self, scope: str, *, cursor: str | None = None, page_size: int = 50) -> DiscoveryPage:
        # `scope` is drive_id or Graph delta URL when cursor is provided
        target = cursor if cursor else f"/drives/{scope}/root/delta?$top={page_size}"
        data = await self._get(target)
        items: list[SourceItem] = []
        for entry in data.get("value", []):
            if "folder" in entry or "deleted" in entry:
                continue
            item_id = str(entry["id"])
            perms = await self._item_permissions(scope, item_id) if not cursor else []
            items.append(
                SourceItem(
                    external_id=item_id,
                    source_type="sharepoint_file",
                    title=entry.get("name", ""),
                    url=entry.get("webUrl", ""),
                    content_text=entry.get("extractedText", ""),
                    version_label=f"eTag:{str(entry.get('eTag', '1'))[:8]}",
                    parent_external_id=(entry.get("parentReference") or {}).get("path"),
                    owner_name=((entry.get("createdBy") or {}).get("user") or {}).get("displayName"),
                    author_name=((entry.get("lastModifiedBy") or {}).get("user") or {}).get("displayName"),
                    approval_status="unknown",
                    modified_at=parse_iso_dt(entry.get("lastModifiedDateTime")),
                    acl_principals=perms,
                    is_mock=False,
                    metadata={"drive_id": scope, "size": entry.get("size", 0)},
                )
            )
        next_cursor = data.get("@odata.nextLink") or data.get("@odata.deltaLink")
        return DiscoveryPage(items=items, next_cursor=next_cursor)

    async def fetch_item(self, external_id: str) -> SourceItem:
        entry = await self._get(f"/items/{external_id}")
        return SourceItem(
            external_id=str(entry["id"]),
            source_type="sharepoint_file",
            title=entry.get("name", ""),
            url=entry.get("webUrl", ""),
            content_text=entry.get("extractedText", ""),
            version_label=f"eTag:{str(entry.get('eTag', '1'))[:8]}",
            modified_at=parse_iso_dt(entry.get("lastModifiedDateTime")),
            is_mock=False,
        )

    async def list_versions(self, external_id: str) -> list[SourceVersion]:
        data = await self._get(f"/items/{external_id}/versions")
        return [
            SourceVersion(
                version_label=str(v.get("id", "1.0")),
                revision_number=idx + 1,
                content_text=f"SharePoint version {v.get('id')} ({v.get('size', 0)} bytes)",
                author_name=((v.get("lastModifiedBy") or {}).get("user") or {}).get("displayName"),
                approval_status="unknown",
                modified_at=parse_iso_dt(v.get("lastModifiedDateTime")),
            )
            for idx, v in enumerate(data.get("value", []))
        ]

    async def list_attachments(self, external_id: str) -> list[AttachmentRef]:
        return []

    async def sync_incremental(self, scope: str, *, cursor: str | None = None) -> DiscoveryPage:
        return await self.discover(scope, cursor=cursor)
