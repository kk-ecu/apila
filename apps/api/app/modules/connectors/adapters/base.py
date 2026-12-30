from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
import time
from typing import Any, Protocol, runtime_checkable


class ConnectorError(Exception):
    """Base error for enterprise repository connectors."""


class ConnectorPermissionError(ConnectorError):
    """Raised when source returns 401/403 (must fail closed)."""


class ConnectorRateLimitError(ConnectorError):
    """Raised when upstream returns 429 after retry exhaustion."""


@dataclass
class AttachmentRef:
    external_id: str
    filename: str
    media_type: str
    size_bytes: int
    download_url: str


@dataclass
class SourceVersion:
    version_label: str
    revision_number: int | None
    content_text: str
    author_name: str | None
    approval_status: str = "unknown"  # draft | approved | archived | superseded | unknown
    modified_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def content_hash(self) -> str:
        return "sha256:" + hashlib.sha256(self.content_text.encode("utf-8")).hexdigest()


@dataclass
class SourceItem:
    external_id: str
    source_type: str  # confluence_page | jira_issue | sharepoint_file | api_spec | upload
    title: str
    url: str
    content_text: str
    version_label: str
    revision_number: int | None = None
    parent_external_id: str | None = None
    owner_name: str | None = None
    author_name: str | None = None
    approval_status: str = "unknown"
    modified_at: datetime | None = None
    labels: list[str] = field(default_factory=list)
    acl_principals: list[str] = field(default_factory=list)
    attachments: list[AttachmentRef] = field(default_factory=list)
    related_external_ids: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    is_mock: bool = False
    access_denied: bool = False
    access_error: str | None = None

    @property
    def content_hash(self) -> str:
        return "sha256:" + hashlib.sha256(self.content_text.encode("utf-8")).hexdigest()


@dataclass
class DiscoveryPage:
    items: list[SourceItem]
    next_cursor: str | None = None


@dataclass
class ConnectionTestResult:
    ok: bool
    status: str  # healthy | degraded | error
    source_mode: str  # live | mock
    message: str
    checked_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class RateLimiter:
    """Simple async spacing limiter enforcing connector requests-per-minute."""

    def __init__(self, rpm: int = 120) -> None:
        self.rpm = max(1, rpm)
        self._min_interval = 60.0 / float(self.rpm)
        self._last_ts = 0.0
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self._min_interval - (now - self._last_ts)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_ts = time.monotonic()


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_iso_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


@runtime_checkable
class BaseConnector(Protocol):
    connector_type: str
    is_mock: bool

    async def test_connection(self) -> ConnectionTestResult: ...

    async def discover(
        self,
        scope: str,
        *,
        cursor: str | None = None,
        page_size: int = 50,
    ) -> DiscoveryPage: ...

    async def fetch_item(self, external_id: str) -> SourceItem: ...

    async def list_versions(self, external_id: str) -> list[SourceVersion]: ...

    async def list_attachments(self, external_id: str) -> list[AttachmentRef]: ...

    async def sync_incremental(
        self,
        scope: str,
        *,
        cursor: str | None = None,
    ) -> DiscoveryPage: ...
