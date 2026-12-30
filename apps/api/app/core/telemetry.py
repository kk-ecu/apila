"""Structured JSON logging with secret redaction and automatic request/trace contextvars."""
from __future__ import annotations

from contextvars import ContextVar
from datetime import datetime, timezone
import json
import logging
import sys
from typing import Any

from app.core.security import redact_secrets

request_id_var: ContextVar[str | None] = ContextVar("apila_request_id", default=None)
trace_id_var: ContextVar[str | None] = ContextVar("apila_trace_id", default=None)
run_code_var: ContextVar[str | None] = ContextVar("apila_run_code", default=None)
agent_id_var: ContextVar[str | None] = ContextVar("apila_agent_id", default=None)
user_id_var: ContextVar[str | None] = ContextVar("apila_user_id", default=None)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_secrets(record.getMessage()),
        }
        for key, var in (
            ("request_id", request_id_var),
            ("trace_id", trace_id_var),
            ("run_code", run_code_var),
            ("agent_id", agent_id_var),
            ("user_id", user_id_var),
        ):
            val = var.get()
            if val:
                payload[key] = val
        if hasattr(record, "extra") and isinstance(record.extra, dict):
            payload["extra"] = redact_secrets(record.extra)
        if record.exc_info:
            payload["exception"] = redact_secrets(self.formatException(record.exc_info))
        return json.dumps(payload)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
