"""Optional OpenTelemetry OTLP bootstrap.

Zero hard dependency: when `OTEL_EXPORTER_OTLP_ENDPOINT` is configured and
`opentelemetry-sdk` + `opentelemetry-exporter-otlp-proto-http` are installed,
APILA automatically emits real distributed waterfall traces to Tempo / Jaeger /
Datadog / Azure Monitor. Otherwise it cleanly no-ops and logs status.
"""
from __future__ import annotations

from contextlib import contextmanager
import importlib
import logging
from typing import Any, Iterator

from app.core.config import get_settings

logger = logging.getLogger("apila.otel")

_TRACER: Any = None
_ACTIVE: bool = False


def init_otel(service_name: str = "apila-api") -> bool:
    """Initialize OTLP tracing if configured and optional packages are present."""
    global _TRACER, _ACTIVE
    endpoint = get_settings().otel_exporter_otlp_endpoint.strip()
    if not endpoint:
        _ACTIVE = False
        return False
    try:
        trace = importlib.import_module("opentelemetry.trace")
        resources = importlib.import_module("opentelemetry.sdk.resources")
        sdk_trace = importlib.import_module("opentelemetry.sdk.trace")
        export = importlib.import_module("opentelemetry.sdk.trace.export")
        otlp = importlib.import_module("opentelemetry.exporter.otlp.proto.http.trace_exporter")

        resource = resources.Resource.create({"service.name": service_name})
        provider = sdk_trace.TracerProvider(resource=resource)
        exporter = otlp.OTLPSpanExporter(endpoint=endpoint)
        provider.add_span_processor(export.BatchSpanProcessor(exporter))
        trace.set_tracer_provider(provider)
        _TRACER = trace.get_tracer(service_name)
        _ACTIVE = True
        logger.info(f"OpenTelemetry OTLP tracing enabled -> {endpoint}")
        return True
    except ModuleNotFoundError:
        logger.info("OTEL_EXPORTER_OTLP_ENDPOINT set, but optional opentelemetry packages are not installed; running without OTLP export.")
        _ACTIVE = False
        return False
    except Exception as exc:
        logger.warning(f"Failed to initialize OpenTelemetry OTLP exporter: {type(exc).__name__}: {exc}")
        _ACTIVE = False
        return False


def is_otel_active() -> bool:
    return _ACTIVE


@contextmanager
def trace_span(name: str, attributes: dict[str, Any] | None = None) -> Iterator[Any]:
    """Emit an OpenTelemetry span when active, else yield None at zero overhead."""
    if not _ACTIVE or _TRACER is None:
        yield None
        return
    with _TRACER.start_as_current_span(name) as span:
        if attributes:
            for k, v in attributes.items():
                if v is not None:
                    span.set_attribute(k, v if isinstance(v, (bool, int, float, str)) else str(v))
        yield span
