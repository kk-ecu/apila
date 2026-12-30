from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings
from app.core.metrics import metrics


class Base(DeclarativeBase):
    pass


settings = get_settings()
engine = create_engine(
    settings.database_url,
    pool_pre_ping=True,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_recycle=settings.db_pool_recycle_seconds,
    pool_timeout=settings.db_pool_timeout_seconds,
    future=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def record_db_pool_metrics() -> None:
    """Publish live SQLAlchemy connection pool saturation gauges."""
    pool = engine.pool
    for getter, metric_name, help_text in (
        ("size", "apila_db_pool_size", "Configured SQLAlchemy pool size"),
        ("checkedin", "apila_db_pool_checked_in", "Idle connections in SQLAlchemy pool"),
        ("checkedout", "apila_db_pool_checked_out", "Active checked-out DB connections"),
        ("overflow", "apila_db_pool_overflow", "Current SQLAlchemy overflow connections"),
    ):
        fn = getattr(pool, getter, None)
        if callable(fn):
            try:
                metrics.set_gauge(metric_name, float(fn()), help_text=help_text)
            except Exception as exc:
                import logging
                logging.getLogger("apila.db").debug("DB pool metric '%s' unavailable: %s", metric_name, exc)


def apply_tenant_rls_context(db: Session, tenant_id: str | None = None) -> str:
    """Set transaction-local app.tenant_id for PostgreSQL Row-Level Security policies."""
    tid = (tenant_id or settings.default_tenant_id or "default").strip()
    db.execute(text("SELECT set_config('app.tenant_id', :tid, true)"), {"tid": tid})
    return tid


def check_db_health() -> bool:
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        record_db_pool_metrics()
        return True
    except Exception:
        return False
