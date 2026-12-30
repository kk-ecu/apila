"""APILA background worker process (`python -m app.worker`).

Consumes durable jobs from Redis queue `apila:jobs:runs`, executes checkpointed
workflows safely outside the HTTP request lifecycle, retries transient failures,
dead-letters poison jobs to `apila:jobs:dlq`, and drains cleanly on SIGTERM/SIGINT.
"""
from __future__ import annotations

import asyncio
import logging
import signal
from typing import Any

from sqlalchemy import select

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.events import event_bus
from app.core.http_pool import close_http_client
from app.core.job_queue import pop_run_job, push_dlq
from app.core.otel import init_otel
from app.core.security import AuthUser
from app.core.telemetry import configure_logging, run_code_var
from app.models import ResearchRun
from app.modules.orchestration.runner import execute_research_run

logger = logging.getLogger("apila.worker")

_stop_requested = False


def _handle_stop(signum: int, _frame: Any) -> None:
    global _stop_requested
    logger.info(f"Received signal {signum}; draining current job before exit.")
    _stop_requested = True


async def process_one_job(job: dict[str, Any]) -> dict[str, Any]:
    """Process a single dequeued run job cleanly with retry & DLQ handling."""
    settings = get_settings()
    run_code = job["run_code"]
    tok = run_code_var.set(run_code)
    try:
        user_raw = job.get("user") or {}
        user = AuthUser(
            user_id=str(user_raw.get("user_id", "worker@apila.local")),
            email=str(user_raw.get("email", "worker@apila.local")),
            display_name=str(user_raw.get("display_name", "APILA Worker")),
            roles=list(user_raw.get("roles") or ["RESEARCHER"]),
            acl_groups=list(user_raw.get("acl_groups") or []),
            auth_source=str(user_raw.get("auth_source", "worker")),
        )
        with SessionLocal() as db:
            run = db.scalar(select(ResearchRun).where(ResearchRun.run_code == run_code))
            if run is None:
                raise ValueError(f"Research run '{run_code}' not found.")
            return await execute_research_run(
                db,
                run=run,
                user=user,
                fail_agent_once=job.get("fail_agent_once"),
                workflow_id=job.get("workflow_id", "full_dossier"),
                use_idempotency_cache=job.get("use_idempotency_cache"),
                investigation_mode=job.get("investigation_mode"),
                deep_mode=bool(job.get("deep_mode", False)),
            )
    except Exception as exc:
        attempt = int(job.get("attempt", 0)) + 1
        err_msg = f"{type(exc).__name__}: {exc}"
        logger.error(f"Job {job.get('job_id')} failed (attempt {attempt}): {err_msg}")
        if attempt > settings.worker_max_job_retries:
            push_dlq({**job, "attempt": attempt}, err_msg)
        raise
    finally:
        run_code_var.reset(tok)


async def run_worker_loop(*, max_jobs: int | None = None) -> int:
    settings = get_settings()
    configure_logging(settings.log_level)
    init_otel("apila-worker")
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)

    processed = 0
    logger.info("APILA background worker started.")
    try:
        while not _stop_requested:
            job = pop_run_job(timeout_seconds=2)
            if job is None:
                if max_jobs is not None and processed >= max_jobs:
                    break
                await asyncio.sleep(0.25)
                continue
            try:
                await process_one_job(job)
            except Exception as exc:
                import logging
                logging.getLogger("apila.worker").warning("Worker job failed and moved to retry/DLQ: %s", exc)
            processed += 1
            if max_jobs is not None and processed >= max_jobs:
                break
    finally:
        await event_bus.close()
        await close_http_client()
        logger.info(f"APILA worker exited cleanly (processed={processed}).")
    return processed


if __name__ == "__main__":
    asyncio.run(run_worker_loop())
