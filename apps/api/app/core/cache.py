"""Redis-backed multi-tier cache with graceful in-memory fallback and Prometheus counters."""
from __future__ import annotations

import logging

import hashlib
import json
import threading
import time
from typing import Any

import redis

from app.core.config import get_settings
from app.core.metrics import metrics

_sync_pool: redis.ConnectionPool | None = None
_sync_pool_url: str | None = None
_pool_lock = threading.RLock()

_mem_lock = threading.RLock()
_mem_cache: dict[str, tuple[float, str]] = {}


def get_sync_redis() -> redis.Redis | None:
    """Return a pooled sync Redis client, or None if unavailable."""
    global _sync_pool, _sync_pool_url
    settings = get_settings()
    with _pool_lock:
        if _sync_pool is None or _sync_pool_url != settings.redis_url:
            _sync_pool = redis.ConnectionPool.from_url(
                settings.redis_url,
                max_connections=settings.redis_max_connections,
                decode_responses=True,
                socket_connect_timeout=1.0,
                socket_timeout=1.0,
            )
            _sync_pool_url = settings.redis_url
        try:
            return redis.Redis(connection_pool=_sync_pool)
        except Exception:
            return None


def close_sync_redis() -> None:
    global _sync_pool, _sync_pool_url
    with _pool_lock:
        if _sync_pool is not None:
            try:
                _sync_pool.disconnect()
            except Exception as exc:
                logging.getLogger("apila.cache").debug("Redis fallback triggered: %s", exc)
        _sync_pool = None
        _sync_pool_url = None


def make_cache_key(namespace: str, *parts: Any) -> str:
    raw = json.dumps(parts, sort_keys=True, default=str)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    return f"apila:cache:{namespace}:{digest}"


def cache_get_json(namespace: str, key: str) -> Any | None:
    client = get_sync_redis()
    if client is not None:
        try:
            val = client.get(key)
            if val is not None:
                metrics.inc("apila_cache_hits_total", cache=namespace, help_text="Cache hit count by namespace")
                return json.loads(val)
        except Exception as exc:
            logging.getLogger("apila.cache").debug("Redis fallback triggered: %s", exc)
    with _mem_lock:
        entry = _mem_cache.get(key)
        if entry is not None:
            exp, payload = entry
            if exp > time.monotonic():
                metrics.inc("apila_cache_hits_total", cache=namespace, help_text="Cache hit count by namespace")
                return json.loads(payload)
            _mem_cache.pop(key, None)
    metrics.inc("apila_cache_misses_total", cache=namespace, help_text="Cache miss count by namespace")
    return None


def cache_set_json(namespace: str, key: str, value: Any, ttl_seconds: int) -> None:
    if ttl_seconds <= 0:
        return
    serialized = json.dumps(value, default=str)
    client = get_sync_redis()
    if client is not None:
        try:
            client.setex(key, ttl_seconds, serialized)
            return
        except Exception as exc:
            logging.getLogger("apila.cache").debug("Redis fallback triggered: %s", exc)
    with _mem_lock:
        if len(_mem_cache) > 1000:
            now = time.monotonic()
            for k in [k for k, (exp, _) in _mem_cache.items() if exp <= now]:
                _mem_cache.pop(k, None)
        _mem_cache[key] = (time.monotonic() + ttl_seconds, serialized)


def cache_invalidate_namespace(namespace: str) -> int:
    prefix = f"apila:cache:{namespace}:"
    removed = 0
    client = get_sync_redis()
    if client is not None:
        try:
            keys = list(client.scan_iter(match=f"{prefix}*", count=200))
            if keys:
                removed += int(client.delete(*keys))
        except Exception as exc:
            logging.getLogger("apila.cache").debug("Redis fallback triggered: %s", exc)
    with _mem_lock:
        for k in [k for k in _mem_cache if k.startswith(prefix)]:
            _mem_cache.pop(k, None)
            removed += 1
    return removed
