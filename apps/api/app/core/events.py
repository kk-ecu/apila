"""Pooled Pub/Sub event bus for SSE run telemetry using Redis with in-memory fallback."""
from __future__ import annotations

import logging

import asyncio
from collections import defaultdict
from datetime import datetime, timezone
import json
from typing import Any, AsyncGenerator

import redis.asyncio as aioredis

from app.core.cache import close_sync_redis, get_sync_redis
from app.core.config import get_settings
from app.core.metrics import metrics


class RunEventBus:
    """Pub/Sub event bus reusing a single async Redis ConnectionPool across publishes."""

    def __init__(self) -> None:
        self._memory_queues: dict[str, list[asyncio.Queue[dict[str, Any]]]] = defaultdict(list)
        self._seq: dict[str, int] = defaultdict(int)
        self._async_pool: aioredis.ConnectionPool | None = None
        self._async_pool_url: str | None = None

    def _channel(self, run_id: str) -> str:
        return f"apila:run:{run_id}:events"

    def _get_async_redis(self) -> aioredis.Redis | None:
        settings = get_settings()
        try:
            if self._async_pool is None or self._async_pool_url != settings.redis_url:
                self._async_pool = aioredis.ConnectionPool.from_url(
                    settings.redis_url,
                    max_connections=settings.redis_max_connections,
                    decode_responses=True,
                    socket_connect_timeout=1.0,
                )
                self._async_pool_url = settings.redis_url
            return aioredis.Redis(connection_pool=self._async_pool)
        except Exception:
            return None

    async def close(self) -> None:
        if self._async_pool is not None:
            try:
                await self._async_pool.disconnect()
            except Exception as exc:
                logging.getLogger("apila.events").debug("Redis fallback triggered: %s", exc)
            self._async_pool = None
            self._async_pool_url = None
        close_sync_redis()

    async def publish(self, run_id: str, event_type: str, data: dict[str, Any]) -> dict[str, Any]:
        self._seq[run_id] += 1
        envelope = {
            "id": str(self._seq[run_id]),
            "event": event_type,
            "data": {
                **data,
                "run_id": run_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
        }
        # Local in-memory subscribers (single-process fast path / test path)
        for q in list(self._memory_queues.get(run_id, [])):
            await q.put(envelope)

        # Redis fan-out across replicas using shared connection pool
        client = self._get_async_redis()
        if client is not None:
            try:
                await client.publish(self._channel(run_id), json.dumps(envelope))
            except Exception as exc:
                logging.getLogger("apila.events").debug("Redis fallback triggered: %s", exc)
        return envelope

    async def subscribe(
        self,
        run_id: str,
        initial_events: list[dict[str, Any]] | None = None,
        max_events: int | None = None,
    ) -> AsyncGenerator[str, None]:
        sent = 0
        metrics.add_gauge(
            "apila_sse_active_subscribers",
            1.0,
            help_text="Active SSE client streams",
        )
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self._memory_queues[run_id].append(q)
        try:
            for ev in initial_events or []:
                yield f"id: {ev['id']}\nevent: {ev['event']}\ndata: {json.dumps(ev['data'])}\n\n"
                sent += 1
                if max_events is not None and sent >= max_events:
                    return

            while max_events is None or sent < max_events:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield f"id: {ev['id']}\nevent: {ev['event']}\ndata: {json.dumps(ev['data'])}\n\n"
                    sent += 1
                except asyncio.TimeoutError:
                    yield f"event: heartbeat\ndata: {json.dumps({'run_id': run_id})}\n\n"
                    sent += 1
        finally:
            metrics.add_gauge(
                "apila_sse_active_subscribers",
                -1.0,
                help_text="Active SSE client streams",
            )
            if q in self._memory_queues.get(run_id, []):
                self._memory_queues[run_id].remove(q)


event_bus = RunEventBus()


def check_redis_health() -> bool:
    client = get_sync_redis()
    if client is None:
        return False
    try:
        return bool(client.ping())
    except Exception:
        return False
