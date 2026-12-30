"""Shared pooled httpx.AsyncClient for outbound LLM/connector calls."""
from __future__ import annotations

import asyncio

import httpx

_client: httpx.AsyncClient | None = None
_lock = asyncio.Lock()


async def get_http_client(timeout_seconds: float = 60.0) -> httpx.AsyncClient:
    """Return a shared keep-alive httpx.AsyncClient pool (per process)."""
    global _client
    async with _lock:
        if _client is None or _client.is_closed:
            limits = httpx.Limits(max_keepalive_connections=40, max_connections=100, keepalive_expiry=30.0)
            _client = httpx.AsyncClient(
                timeout=httpx.Timeout(timeout_seconds, connect=10.0),
                limits=limits,
                follow_redirects=False,
            )
        return _client


async def close_http_client() -> None:
    """Close shared httpx client cleanly on shutdown."""
    global _client
    async with _lock:
        if _client is not None and not _client.is_closed:
            await _client.aclose()
        _client = None
