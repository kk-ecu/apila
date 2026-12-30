"""Sprint 1 production hardening tests:
- Ollama embedding dimension alignment (strict vs pad_normalize for 384/768/1024d models)
- Live Confluence Cloud REST v2 create_page / update_page adapter methods
- get_artifact_store() wiring across Trace & Agent adapter modules
"""

from __future__ import annotations

import asyncio
import json
import math
from unittest.mock import patch

import httpx
import pytest

from app.modules.connectors.adapters.confluence import ConfluenceConnector
from app.modules.connectors.adapters.storage import get_artifact_store
from app.modules.trace import indexing as trace_indexing
from app.modules.trace import lineage as trace_lineage
from app.modules.trace import router as trace_router
from app.modules.agents import adapters as agent_adapters


def test_embedding_pad_normalize_supports_ollama_768d() -> None:
    vec_768 = [0.5] * 768
    aligned = trace_indexing._align_embedding_dim(vec_768, 1536, "nomic-embed-text", "pad_normalize")
    assert len(aligned) == 1536
    assert math.isclose(sum(v * v for v in aligned), 1.0, rel_tol=1e-6)
    assert all(v == 0.0 for v in aligned[768:])


def test_embedding_strict_rejects_mismatch_with_helpful_hint() -> None:
    with pytest.raises(ValueError, match="EMBEDDING_DIM_STRATEGY=pad_normalize"):
        trace_indexing._align_embedding_dim([0.1] * 768, 1536, "nomic-embed-text", "strict")


def test_gateway_embed_ollama_pad_normalize_end_to_end() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={"data": [{"embedding": [0.25] * 768}]})

    transport = httpx.MockTransport(handler)
    vec = trace_indexing._gateway_embed(
        "test query",
        1536,
        base_url="http://localhost:11434/v1",
        model="nomic-embed-text",
        api_key=None,
        dim_strategy="pad_normalize",
        transport=transport,
    )
    assert captured["url"] == "http://localhost:11434/v1/embeddings"
    assert captured["auth"] is None
    assert len(vec) == 1536


def test_confluence_create_and_update_page_rest_v2() -> None:
    requests_seen: list[tuple[str, str, dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        requests_seen.append((request.method, request.url.path, body))
        if request.method == "GET" and request.url.path == "/api/v2/spaces":
            return httpx.Response(200, json={"results": [{"id": "42", "key": "ARCH"}]})
        if request.method == "POST" and request.url.path == "/api/v2/pages":
            return httpx.Response(
                200,
                json={"id": "9001", "version": {"number": 1}, "_links": {"webui": "/spaces/ARCH/pages/9001"}},
            )
        if request.method == "PUT" and request.url.path == "/api/v2/pages/9001":
            return httpx.Response(
                200,
                json={"id": "9001", "version": {"number": 2}, "_links": {"webui": "/spaces/ARCH/pages/9001"}},
            )
        return httpx.Response(404)

    async def _run() -> None:
        conn = ConfluenceConnector(
            "https://example.atlassian.net",
            "tok",
            email="bot@example.com",
            transport=httpx.MockTransport(handler),
        )
        created = await conn.create_page(space_key="ARCH", title="APILA Dossier", storage_html="<h1>Hi</h1>")
        assert created["page_id"] == "9001"
        assert created["version"] == 1
        assert created["url"] == "https://example.atlassian.net/spaces/ARCH/pages/9001"

        updated = await conn.update_page(
            page_id="9001",
            title="APILA Dossier",
            storage_html="<h1>Updated</h1>",
            version_number=2,
        )
        assert updated["version"] == 2

    asyncio.run(_run())
    assert [m for m, _, _ in requests_seen] == ["GET", "POST", "PUT"]


def test_storage_factory_wired_across_modules() -> None:
    assert hasattr(trace_indexing, "get_artifact_store")
    assert hasattr(trace_lineage, "get_artifact_store")
    assert hasattr(trace_router, "get_artifact_store")
    assert hasattr(agent_adapters, "get_artifact_store")
    store = get_artifact_store()
    assert callable(getattr(store, "get_text", None))
