"""Stdio JSON-RPC 2.0 transport for APILA's MCP Server.

Usage:
    cd apps/api && .venv/bin/python scripts/mcp_stdio_server.py
"""

from __future__ import annotations

import json
from pathlib import Path
import sys

API_ROOT = Path(__file__).resolve().parents[1]
if str(API_ROOT) not in sys.path:
    sys.path.insert(0, str(API_ROOT))

from app.core.db import SessionLocal  # noqa: E402
from app.core.security import AuthUser  # noqa: E402
from app.modules.mcp.server import handle_jsonrpc  # noqa: E402


def main() -> None:
    user = AuthUser(
        user_id="mcp-stdio",
        email="mcp-stdio@local",
        display_name="MCP Stdio Client",
        roles=["RESEARCH_ANALYST"],
        acl_groups=["dept:payments", "engineering"],
    )
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        db = SessionLocal()
        try:
            payload = json.loads(raw)
            resp = handle_jsonrpc(db, payload, user)
        except Exception as exc:
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
        finally:
            db.close()
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
