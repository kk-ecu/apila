from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import AuthUser, get_current_user
from app.modules.mcp.server import MCP_PROTOCOL_VERSION, MCP_TOOL_CATALOG, SERVER_INFO, handle_jsonrpc

router = APIRouter(prefix="/mcp", tags=["mcp"])


@router.get("/tools")
def list_mcp_tools(_: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    """List APILA MCP tool definitions for external orchestrators and IDE/AI clients."""
    return {
        "protocol_version": MCP_PROTOCOL_VERSION,
        "server": SERVER_INFO,
        "tools": MCP_TOOL_CATALOG,
    }


@router.post("")
def mcp_jsonrpc_endpoint(
    payload: dict[str, Any],
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    """MCP JSON-RPC 2.0 endpoint supporting initialize, ping, tools/list, and tools/call."""
    return handle_jsonrpc(db, payload, user)
