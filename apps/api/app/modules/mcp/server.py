from __future__ import annotations

import json
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent_sdk.registry import get_default_registry
from app.agent_sdk.safety import wrap_untrusted_source_data
from app.core.security import AuthUser
from app.models import Document, Product
from app.modules.agents.adapters import list_product_conflict_edges, list_product_failed_versions
from app.modules.trace.retrieval import hybrid_search

MCP_PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "apila-mcp-server", "version": "1.0.0"}

MCP_TOOL_CATALOG: list[dict[str, Any]] = [
    {
        "name": "trace.hybrid_search",
        "description": "ACL-aware hybrid retrieval (pgvector + FTS + version authority). Returns untrusted-framed passages.",
        "inputSchema": {
            "type": "object",
            "required": ["product_code", "query"],
            "properties": {
                "product_code": {"type": "string"},
                "query": {"type": "string"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 25, "default": 5},
                "include_historical": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "trace.list_sources",
        "description": "List discovered source document external IDs for a product.",
        "inputSchema": {
            "type": "object",
            "required": ["product_code"],
            "properties": {
                "product_code": {"type": "string"},
                "source_types": {"type": "array", "items": {"type": "string"}},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "trace.get_conflict_edges",
        "description": "Return product-scoped version conflict lineage edges (never leaks cross-product records).",
        "inputSchema": {
            "type": "object",
            "required": ["product_code"],
            "properties": {"product_code": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "trace.get_failed_versions",
        "description": "Return product-scoped failed or ACL-denied document versions.",
        "inputSchema": {
            "type": "object",
            "required": ["product_code"],
            "properties": {"product_code": {"type": "string"}},
            "additionalProperties": False,
        },
    },
    {
        "name": "agents.list_cards",
        "description": "List A2A-compatible Agent Cards for all registered APILA agents.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "reuse_tier": {
                    "type": "string",
                    "enum": ["tier_1_core", "tier_2_domain", "tier_3_host_bound"],
                }
            },
            "additionalProperties": False,
        },
    },
]


def _resolve_product(db: Session, product_code: str) -> Product:
    prod = db.scalar(select(Product).where(Product.code == product_code))
    if prod is None:
        raise ValueError(f"Product '{product_code}' not found.")
    return prod


def execute_mcp_tool(db: Session, *, name: str, arguments: dict[str, Any], user: AuthUser) -> dict[str, Any]:
    """Execute one MCP tool under caller ACLs and return structured MCP content."""
    if name == "trace.hybrid_search":
        pcode = str(arguments["product_code"])
        query = str(arguments["query"])
        limit = int(arguments.get("limit", 5))
        include_hist = bool(arguments.get("include_historical", False))
        hits = hybrid_search(db, query=query, user=user, product_code=pcode, limit=limit, include_historical=include_hist)
        safe_hits = []
        for h in hits:
            wrapped, flags = wrap_untrusted_source_data(str(h.get("external_id", "unknown")), str(h.get("content", "")))
            safe_hits.append({**h, "content": wrapped, "injection_flags": flags})
        return {"tool": name, "count": len(safe_hits), "hits": safe_hits}

    if name == "trace.list_sources":
        prod = _resolve_product(db, str(arguments["product_code"]))
        stmt = select(Document).where(Document.product_id == prod.id)
        stypes = arguments.get("source_types")
        if stypes:
            stmt = stmt.where(Document.source_type.in_(stypes))
        docs = db.scalars(stmt).all()
        return {
            "tool": name,
            "product_code": prod.code,
            "count": len(docs),
            "external_ids": [d.external_id for d in docs],
        }

    if name == "trace.get_conflict_edges":
        prod = _resolve_product(db, str(arguments["product_code"]))
        edges = list_product_conflict_edges(db, prod.id)
        return {
            "tool": name,
            "product_code": prod.code,
            "count": len(edges),
            "edges": [
                {
                    "id": str(e.id),
                    "from_version_id": str(e.from_version_id),
                    "to_version_id": str(e.to_version_id),
                    "relation_type": e.relation_type,
                    "confidence": float(e.confidence) if e.confidence is not None else None,
                }
                for e in edges
            ],
        }

    if name == "trace.get_failed_versions":
        prod = _resolve_product(db, str(arguments["product_code"]))
        rows = list_product_failed_versions(db, prod.id)
        return {
            "tool": name,
            "product_code": prod.code,
            "count": len(rows),
            "failed_versions": [
                {
                    "external_id": doc.external_id,
                    "version_label": ver.version_label,
                    "extraction_status": ver.extraction_status,
                    "error": ver.extraction_error,
                }
                for doc, ver in rows
            ],
        }

    if name == "agents.list_cards":
        tier = arguments.get("reuse_tier")
        cards = get_default_registry().export_cards()
        if tier:
            cards = [c for c in cards if c.get("reuse_tier") == tier]
        return {"tool": name, "count": len(cards), "agents": cards}

    raise KeyError(f"Unknown MCP tool: {name}")


def handle_jsonrpc(db: Session, payload: dict[str, Any], user: AuthUser) -> dict[str, Any]:
    """Process a single MCP JSON-RPC 2.0 request."""
    req_id = payload.get("id")
    if payload.get("jsonrpc") != "2.0" or "method" not in payload:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32600, "message": "Invalid Request: expected JSON-RPC 2.0 with method."},
        }

    method = str(payload["method"])
    params = payload.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": MCP_TOOL_CATALOG}}

    if method == "tools/call":
        tool_name = str(params.get("name", ""))
        args = params.get("arguments") or {}
        if not tool_name:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "Invalid params: missing tool 'name'."},
            }
        try:
            data = execute_mcp_tool(db, name=tool_name, arguments=args, user=user)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(data, default=str)}],
                    "structuredContent": data,
                    "isError": False,
                },
            }
        except KeyError as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": str(exc)},
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                    "trace_id": uuid.uuid4().hex,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }
