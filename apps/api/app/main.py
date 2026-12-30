from contextlib import asynccontextmanager
import logging
import time
import uuid

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse

from app.core.config import get_settings
from app.core.db import check_db_health, record_db_pool_metrics
from app.core.events import check_redis_health, event_bus
from app.core.http_pool import close_http_client
from app.core.job_queue import queue_stats
from app.core.metrics import metrics
from app.core.otel import init_otel
from app.core.telemetry import configure_logging, request_id_var, trace_id_var
from app.modules.agents.router import router as agents_router
from app.modules.audit.router import router as audit_router
from app.modules.connectors.router import router as connectors_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.documents.router import router as documents_router
from app.modules.findings.router import router as findings_router
from app.modules.identity.router import router as identity_router
from app.modules.mcp.router import router as mcp_router
from app.modules.models.router import router as models_router
from app.modules.monitoring.router import router as monitoring_router
from app.modules.orchestration.workflows_router import router as workflows_router
from app.modules.plumbline.router import router as plumbline_router
from app.modules.products.router import router as products_router
from app.modules.publishing.router import router as publishing_router
from app.modules.quality.router import router as quality_router
from app.modules.runs.router import router as runs_router
from app.modules.settings_router import router as settings_router
from app.modules.studio.router import router as studio_router
from app.modules.trace.router import router as trace_router

logger = logging.getLogger("apila.http")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        from app.agent_sdk.registry import get_default_registry
        from app.modules.models.registry import get_model_registry
        from app.modules.orchestration.workflow_loader import list_workflows

        init_otel(settings.otel_service_name)
        drift = get_default_registry().validate_against_yaml(settings.config_dir / "agents.yaml")
        if drift:
            raise RuntimeError("Agent registry contract drift detected: " + "; ".join(drift))
        list_workflows()
        get_model_registry()
        try:
            yield
        finally:
            await event_bus.close()
            await close_http_client()

    application = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="APILA Platform API (Release 1 — Enterprise NFR Waves A/B/C)",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.middleware("http")
    async def security_and_correlation_middleware(request: Request, call_next) -> Response:
        req_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:12]}"
        tid = request.headers.get("X-Trace-ID") or uuid.uuid4().hex
        tok_req = request_id_var.set(req_id)
        tok_trace = trace_id_var.set(tid)
        t0 = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            elapsed = time.perf_counter() - t0
            request_id_var.reset(tok_req)
            trace_id_var.reset(tok_trace)

        elapsed_ms = round(elapsed * 1000, 1)
        route_obj = request.scope.get("route")
        route_label = getattr(route_obj, "path", request.url.path)

        if settings.metrics_enabled and request.url.path != "/metrics":
            metrics.inc(
                "apila_http_requests_total",
                help_text="Total HTTP requests served by APILA API",
                method=request.method,
                path=route_label,
                status=str(response.status_code),
            )
            metrics.observe(
                "apila_http_request_duration_seconds",
                elapsed,
                help_text="HTTP request latency in seconds",
                method=request.method,
                path=route_label,
            )
            if response.status_code == 403:
                metrics.inc(
                    "apila_policy_blocks_total",
                    help_text="Security/policy HTTP 403 blocks",
                    reason="http_403",
                )

        response.headers["X-Request-ID"] = req_id
        response.headers["X-Trace-ID"] = tid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith(settings.api_prefix):
            response.headers["Cache-Control"] = "no-store"

        logger.info(
            f"{request.method} {request.url.path} -> {response.status_code} ({elapsed_ms}ms) [{req_id}]"
        )
        return response

    @application.get("/health", tags=["platform"])
    def health() -> dict:
        db_ok = check_db_health()
        redis_ok = check_redis_health()
        q = queue_stats()
        return {
            "status": "ok" if db_ok else "degraded",
            "service": "apila-api",
            "version": "1.0.0",
            "source_mode": settings.source_mode,
            "auth_mode": settings.auth_mode,
            "dependencies": {
                "postgres": "up" if db_ok else "down",
                "redis": "up" if redis_ok else "down",
            },
            "queue": q,
        }

    @application.get("/ready", tags=["platform"])
    def ready() -> Response:
        db_ok = check_db_health()
        redis_ok = check_redis_health()
        body = {
            "ready": db_ok,
            "postgres": "up" if db_ok else "down",
            "redis": "up" if redis_ok else "down",
        }
        return JSONResponse(status_code=200 if db_ok else 503, content=body)

    @application.get("/metrics", tags=["observability"], response_class=PlainTextResponse)
    def prometheus_metrics() -> PlainTextResponse:
        """Prometheus 0.0.4 scrape endpoint for HTTP, agent, LLM, cache, queue, SSE & DB pool metrics."""
        record_db_pool_metrics()
        queue_stats()
        return PlainTextResponse(
            content=metrics.render_prometheus(),
            media_type="text/plain; version=0.0.4; charset=utf-8",
        )

    @application.get("/.well-known/agent.json", tags=["discovery"])
    def well_known_agent_card() -> dict:
        from app.agent_sdk.registry import get_default_registry

        reg = get_default_registry()
        return {
            "name": "APILA",
            "full_name": settings.app_name,
            "version": "1.0.0",
            "protocol": "a2a-discovery/1.0",
            "description": "Autonomous Product Intelligence & Living Architecture — 19 decoupled contract-validated agents.",
            "capabilities": {
                "streaming": True,
                "mcp_endpoint": f"{settings.api_prefix}/mcp",
                "schemas_endpoint": f"{settings.api_prefix}/agents/schemas",
                "workflows_endpoint": f"{settings.api_prefix}/workflows",
                "models_endpoint": f"{settings.api_prefix}/models/catalog",
                "metrics_endpoint": "/metrics",
            },
            "agents": [
                {
                    "agent_id": a.spec.agent_id,
                    "agent_ref": a.spec.agent_ref,
                    "reuse_tier": a.spec.reuse_tier,
                    "card_url": f"{settings.api_prefix}/agents/{a.spec.agent_id}/card",
                    "invoke_url": f"{settings.api_prefix}/agents/{a.spec.agent_id}/invoke",
                }
                for a in reg.list_agents()
            ],
        }

    prefix = settings.api_prefix
    for r in (
        identity_router,
        dashboard_router,
        products_router,
        connectors_router,
        documents_router,
        trace_router,
        findings_router,
        plumbline_router,
        studio_router,
        publishing_router,
        monitoring_router,
        agents_router,
        models_router,
        workflows_router,
        mcp_router,
        runs_router,
        quality_router,
        settings_router,
        audit_router,
    ):
        application.include_router(r, prefix=prefix)

    return application


app = create_app()
