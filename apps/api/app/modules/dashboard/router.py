from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.cache import cache_get_json, cache_set_json, make_cache_key
from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import AuthUser, get_current_user
from app.models import AgentDefinition, Connector, Document, Product, ResearchRun

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/overview")
def get_overview(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    settings = get_settings()
    key = make_cache_key("dashboard", "overview", settings.source_mode)
    cached = cache_get_json("dashboard", key)
    if isinstance(cached, dict):
        return cached

    active_runs = db.scalar(
        select(func.count(ResearchRun.id)).where(
            ResearchRun.status.in_(["running", "awaiting_approval", "pending"])
        )
    ) or 0
    total_products = db.scalar(select(func.count(Product.id))) or 0
    total_docs = db.scalar(select(func.count(Document.id))) or 0
    total_connectors = db.scalar(select(func.count(Connector.id))) or 0
    healthy_connectors = db.scalar(
        select(func.count(Connector.id)).where(Connector.status == "healthy")
    ) or 0
    enabled_agents = db.scalar(
        select(func.count(AgentDefinition.id)).where(AgentDefinition.is_enabled.is_(True))
    ) or 0
    total_cost = db.scalar(select(func.coalesce(func.sum(ResearchRun.cost_usd_actual), 0))) or 0
    payload = {
        "source_mode": settings.source_mode,
        "active_research_runs": active_runs,
        "total_products": total_products,
        "indexed_documents": total_docs,
        "connectors_total": total_connectors,
        "connectors_healthy": healthy_connectors,
        "agents_enabled": enabled_agents,
        "total_run_cost_usd": float(total_cost),
    }
    cache_set_json("dashboard", key, payload, settings.dashboard_cache_ttl_seconds)
    return payload
