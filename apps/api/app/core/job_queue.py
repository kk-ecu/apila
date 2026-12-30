"""Durable Redis-backed background job queue with Dead-Letter Queue (DLQ) and in-memory fallback.

Enables `POST /api/v1/runs/{ref}/execute?async_mode=true` returning HTTP 202 Accepted
immediately so long-running LLM research workflows execute safely in `python -m app.worker`
without holding open HTTP gateway connections.
"""
from __future__ import annotations

import logging

from collections import deque
from datetime import datetime, timezone
import json
import threading
from typing import Any
import uuid

from app.core.cache import get_sync_redis
from app.core.metrics import metrics

QUEUE_KEY = "apila:jobs:runs"
DLQ_KEY = "apila:jobs:dlq"

_mem_lock = threading.RLock()
_mem_queue: deque[str] = deque()
_mem_dlq: deque[str] = deque()


def enqueue_run_job(
    *,
    run_code: str,
    user_payload: dict[str, Any],
    workflow_id: str = "full_dossier",
    use_idempotency_cache: bool | None = None,
    investigation_mode: str | None = None,
    deep_mode: bool = False,
    fail_agent_once: str | None = None,
) -> dict[str, Any]:
    job = {
        "job_id": f"job-{uuid.uuid4().hex[:10]}",
        "run_code": run_code,
        "user": user_payload,
        "workflow_id": workflow_id,
        "use_idempotency_cache": use_idempotency_cache,
        "investigation_mode": investigation_mode,
        "deep_mode": deep_mode,
        "fail_agent_once": fail_agent_once,
        "attempt": 0,
        "enqueued_at": datetime.now(timezone.utc).isoformat(),
    }
    raw = json.dumps(job)
    client = get_sync_redis()
    backend = "memory"
    if client is not None:
        try:
            depth = int(client.lpush(QUEUE_KEY, raw))
            metrics.set_gauge("apila_worker_queue_depth", depth, help_text="Queued background research run jobs")
            backend = "redis"
            return {**job, "queue_backend": backend, "queue_depth": depth}
        except Exception as exc:
            logging.getLogger("apila.job_queue").debug("Redis fallback triggered: %s", exc)
    with _mem_lock:
        _mem_queue.appendleft(raw)
        depth = len(_mem_queue)
    metrics.set_gauge("apila_worker_queue_depth", depth, help_text="Queued background research run jobs")
    return {**job, "queue_backend": backend, "queue_depth": depth}


def pop_run_job(timeout_seconds: int = 2) -> dict[str, Any] | None:
    client = get_sync_redis()
    if client is not None:
        try:
            item = client.brpop(QUEUE_KEY, timeout=timeout_seconds)
            depth = int(client.llen(QUEUE_KEY))
            metrics.set_gauge("apila_worker_queue_depth", depth, help_text="Queued background research run jobs")
            if item:
                _, raw = item
                return json.loads(raw)
            return None
        except Exception as exc:
            logging.getLogger("apila.job_queue").debug("Redis fallback triggered: %s", exc)
    with _mem_lock:
        if not _mem_queue:
            metrics.set_gauge("apila_worker_queue_depth", 0, help_text="Queued background research run jobs")
            return None
        raw = _mem_queue.pop()
        metrics.set_gauge("apila_worker_queue_depth", len(_mem_queue), help_text="Queued background research run jobs")
        return json.loads(raw)


def push_dlq(job: dict[str, Any], error: str) -> None:
    entry = {
        **job,
        "failed_at": datetime.now(timezone.utc).isoformat(),
        "error": error[:1000],
    }
    raw = json.dumps(entry)
    client = get_sync_redis()
    if client is not None:
        try:
            dlq_depth = int(client.lpush(DLQ_KEY, raw))
            metrics.set_gauge("apila_worker_dlq_depth", dlq_depth, help_text="Dead-lettered background jobs")
            return
        except Exception as exc:
            logging.getLogger("apila.job_queue").debug("Redis fallback triggered: %s", exc)
    with _mem_lock:
        _mem_dlq.appendleft(raw)
        metrics.set_gauge("apila_worker_dlq_depth", len(_mem_dlq), help_text="Dead-lettered background jobs")


def queue_stats() -> dict[str, Any]:
    client = get_sync_redis()
    if client is not None:
        try:
            q_len = int(client.llen(QUEUE_KEY))
            d_len = int(client.llen(DLQ_KEY))
            metrics.set_gauge("apila_worker_queue_depth", q_len, help_text="Queued background research run jobs")
            metrics.set_gauge("apila_worker_dlq_depth", d_len, help_text="Dead-lettered background jobs")
            return {"backend": "redis", "queue_depth": q_len, "dlq_depth": d_len}
        except Exception as exc:
            logging.getLogger("apila.job_queue").debug("Redis fallback triggered: %s", exc)
    with _mem_lock:
        return {"backend": "memory", "queue_depth": len(_mem_queue), "dlq_depth": len(_mem_dlq)}
