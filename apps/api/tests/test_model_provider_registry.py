from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
import httpx
from pydantic import ValidationError
import pytest

from app.core.config import Settings, get_settings
from app.main import app
from app.modules.agents.llm_gateway import ConfigurableLLMPort
from app.modules.models.adapters import (
    ModelPolicyViolation,
    ProviderUnavailableError,
    build_auth_headers,
    build_chat_completions_url,
    build_models_discovery_url,
    compute_model_cost,
    discover_provider_models,
    invoke_provider_completion,
    test_provider_connection as probe_provider_connection,
)
from app.modules.models.registry import ModelProviderRegistry, reset_model_registry_singleton
from app.modules.models.schemas import (
    FallbackTarget,
    ModelEntry,
    ModelRoutingConfig,
    ModelSelectionOverride,
    ProfileRoute,
    ProviderConfig,
)

client = TestClient(app)


def _token(roles: list[str] | None = None, email: str = "models@example-corp.local") -> dict[str, str]:
    body: dict = {"email": email, "display_name": "Models Tester"}
    if roles is not None:
        body["roles"] = roles
    res = client.post("/api/v1/auth/dev-token", json=body)
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _isolated_registry(tmp_path: Path) -> ModelProviderRegistry:
    return ModelProviderRegistry(
        yaml_path=get_settings().config_dir / "models.yaml",
        override_path=tmp_path / "models_registry_overrides.json",
    )


def test_config_models_yaml_loads_all_8_providers_and_rejects_raw_secrets(tmp_path: Path) -> None:
    reg = _isolated_registry(tmp_path)
    ids = {p.id for p in reg.list_providers()}
    assert {
        "deterministic",
        "ollama-local",
        "openrouter",
        "azure-ai-foundry",
        "azure-openai",
        "github-copilot-sdk",
        "litellm-gateway",
        "openai-direct",
    }.issubset(ids)

    # Raw plaintext secrets MUST be rejected
    with pytest.raises(ValidationError, match="Raw secrets are forbidden"):
        ProviderConfig(
            id="bad-prov",
            name="Bad",
            provider_type="openai_compatible",
            base_url="https://example.com/v1",
            auth_type="bearer",
            secret_ref="sk-raw-plaintext-secret-1234567890",
        )


def test_url_and_header_builders_for_ollama_openrouter_foundry_azure_openai(tmp_path: Path) -> None:
    reg = _isolated_registry(tmp_path)

    # 1. Keyless local Ollama
    ollama = reg.get_provider("ollama-local")
    assert build_auth_headers(ollama, "") == {"Content-Type": "application/json"}
    assert build_chat_completions_url(ollama, "qwen2.5-coder:14b") == "http://localhost:11434/v1/chat/completions"
    assert build_models_discovery_url(ollama) == "http://localhost:11434/api/tags"

    # 2. OpenRouter Bearer + extra headers
    openrouter = reg.get_provider("openrouter")
    hdrs = build_auth_headers(openrouter, "or-test-key")
    assert hdrs["Authorization"] == "Bearer or-test-key"
    assert hdrs["X-Title"] == "APILA"
    assert build_chat_completions_url(openrouter, "openai/gpt-4.1") == "https://openrouter.ai/api/v1/chat/completions"

    # 3. Azure AI Foundry api-key header
    foundry = reg.get_provider("azure-ai-foundry")
    fh = build_auth_headers(foundry, "foundry-key")
    assert fh["api-key"] == "foundry-key"
    assert build_chat_completions_url(foundry, "DeepSeek-R1").endswith("/models/chat/completions")

    # 4. Azure OpenAI deployments path + api-version
    az = reg.get_provider("azure-openai")
    az_url = build_chat_completions_url(az, "gpt-4o-mini")
    assert "/openai/deployments/gpt-4o-mini/chat/completions?api-version=2024-10-21" in az_url


def test_four_level_resolution_classification_policy_and_persistence(tmp_path: Path) -> None:
    reg = _isolated_registry(tmp_path)

    # Global default
    r0 = reg.resolve(data_classification="internal")
    assert r0.provider_id == "deterministic" and r0.resolution_source == "global_default"

    # Update routing: profile route + agent override
    routing = reg.get_routing()
    routing.profile_routes["reasoning_high"] = ProfileRoute(
        provider_id="ollama-local", model="llama3.3:70b", temperature=0.1, max_tokens=4096
    )
    routing.agent_overrides["reviewer_agent"] = ProfileRoute(
        provider_id="ollama-local", model="deepseek-r1:14b", temperature=0.0, max_tokens=2048
    )
    reg.update_routing(routing)

    # Level 3: profile route
    r1 = reg.resolve(model_profile="reasoning_high", data_classification="restricted")
    assert (r1.provider_id, r1.model, r1.resolution_source) == ("ollama-local", "llama3.3:70b", "profile_route")

    # Level 2: agent override beats profile route
    r2 = reg.resolve(agent_id="reviewer_agent", model_profile="reasoning_high", data_classification="restricted")
    assert (r2.provider_id, r2.model, r2.resolution_source) == ("ollama-local", "deepseek-r1:14b", "agent_override")

    # Level 1: explicit user override beats agent override
    r3 = reg.resolve(
        agent_id="reviewer_agent",
        model_profile="reasoning_high",
        data_classification="internal",
        override=ModelSelectionOverride(provider_id="openrouter", model="anthropic/claude-sonnet-4"),
    )
    assert (r3.provider_id, r3.model, r3.resolution_source) == (
        "openrouter",
        "anthropic/claude-sonnet-4",
        "user_override",
    )

    # Data classification gate BLOCKS restricted data on OpenRouter!
    with pytest.raises(ModelPolicyViolation, match="restricted"):
        reg.resolve(
            data_classification="restricted",
            override=ModelSelectionOverride(provider_id="openrouter", model="openai/gpt-4.1"),
        )

    # Runtime overrides persist cleanly across reloads!
    reloaded = _isolated_registry(tmp_path)
    assert reloaded.resolve(agent_id="reviewer_agent").model == "deepseek-r1:14b"


async def test_keyless_ollama_discovery_fallback_chain_and_copilot_sdk(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    reg = _isolated_registry(tmp_path)
    real_client = httpx.AsyncClient

    def _handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/api/tags"):
            return httpx.Response(200, json={"models": [{"name": "qwen2.5-coder:14b"}, {"name": "llama3.3:70b"}]})
        if url.endswith("/v1/chat/completions") and "fail-host" in url:
            return httpx.Response(503, text="upstream down")
        if url.endswith("/v1/chat/completions"):
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "Hello from local Ollama"}}],
                    "usage": {"prompt_tokens": 50, "completion_tokens": 25},
                },
            )
        if url.endswith("/models"):
            return httpx.Response(200, json={"data": [{"id": "openai/gpt-4.1", "name": "GPT-4.1", "context_length": 1000000}]})
        return httpx.Response(404)

    transport = httpx.MockTransport(_handler)
    monkeypatch.setattr(httpx, "AsyncClient", lambda *a, **kw: real_client(*a, **{**kw, "transport": transport}))

    # 1. Keyless Ollama live completion ($0 cost) & discovery
    ollama = reg.get_provider("ollama-local")
    out = await invoke_provider_completion(ollama, model="qwen2.5-coder:14b", system_prompt="s", user_prompt="u")
    assert out["content"] == "Hello from local Ollama"
    assert out["cost_usd"] == 0.0
    assert out["is_simulated"] is False

    entries, src = await discover_provider_models(ollama)
    assert src == "live_discovery"
    assert {e.id for e in entries} == {"qwen2.5-coder:14b", "llama3.3:70b"}

    # Unlisted local Ollama tags (e.g. user's Qwen 8B) MUST default to $0.00, while unlisted cloud models keep fallback pricing
    assert compute_model_cost(ollama, "qwen3:8b", 1000, 1000) == 0.0
    assert compute_model_cost(reg.get_provider("openrouter"), "vendor/new-unlisted-model", 1000, 1000) == 0.004

    # 2. OpenRouter discovery with env secret
    monkeypatch.setenv("OPENROUTER_API_KEY", "or-env-placeholder")
    or_entries, or_src = await discover_provider_models(reg.get_provider("openrouter"))
    assert or_src == "live_discovery" and or_entries[0].id == "openai/gpt-4.1"

    # 3. Copilot SDK test handles missing optional package gracefully
    cop_test = await probe_provider_connection(reg.get_provider("github-copilot-sdk"))
    assert cop_test.status == "unavailable"

    # 4. Automatic fallback chain: failing primary -> deterministic
    reg.upsert_provider(
        ProviderConfig(
            id="flaky-primary",
            name="Flaky",
            provider_type="openai_compatible",
            base_url="http://fail-host/v1",
            auth_type="none",
            allowed_classifications=["public", "internal"],
            default_model="flaky-1",
            models=[ModelEntry(id="flaky-1")],
        )
    )
    fb_res = await reg.complete_with_fallback(
        system_prompt="sys",
        user_prompt="hello",
        data_classification="internal",
        override=ModelSelectionOverride(
            provider_id="flaky-primary",
            model="flaky-1",
            fallback_chain=[FallbackTarget(provider_id="deterministic", model="deterministic-meter")],
        ),
    )
    assert fb_res["provider_id"] == "deterministic"
    assert fb_res["fallback_used"] is True
    assert len(fb_res["attempted_errors"]) == 1

    # 5. ConfigurableLLMPort in 'registry' mode delegates cleanly
    port = ConfigurableLLMPort(Settings(llm_provider="registry"))
    assert "/" in port.resolve_model("reasoning_high")


def test_models_rest_api_crud_rbac_governance_and_agent_invoke_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Point singleton registry to isolated temp override path so repo stays clean
    monkeypatch.setattr(get_settings(), "storage_local_dir", str(tmp_path))
    reset_model_registry_singleton()

    admin = _token()
    viewer = _token(roles=["VIEWER"], email="viewer-models@example-corp.local")

    # List & catalog
    provs = client.get("/api/v1/models/providers", headers=admin)
    assert provs.status_code == 200 and len(provs.json()) >= 8

    restricted_cat = client.get("/api/v1/models/catalog?classification=restricted", headers=admin).json()
    prov_ids = {m["provider_id"] for m in restricted_cat["models"]}
    assert "ollama-local" in prov_ids
    assert "openrouter" not in prov_ids

    # RBAC blocks VIEWER from creating provider
    custom_body = {
        "id": "custom-vllm",
        "name": "Custom vLLM",
        "provider_type": "ollama",
        "base_url": "http://gpu.internal:8000/v1",
        "auth_type": "none",
        "allowed_classifications": ["internal", "restricted"],
        "default_model": "mistral-7b",
        "models": [{"id": "mistral-7b"}],
    }
    assert client.post("/api/v1/models/providers", headers=viewer, json=custom_body).status_code == 403

    # Raw secret rejected at API boundary (422)
    bad_sec = {**custom_body, "id": "bad-sec", "secret_ref": "sk-plaintext-nope-123456"}
    assert client.post("/api/v1/models/providers", headers=admin, json=bad_sec).status_code == 422

    # Admin create -> duplicate 409 -> patch -> delete -> 404
    assert client.post("/api/v1/models/providers", headers=admin, json=custom_body).status_code == 201
    assert client.post("/api/v1/models/providers", headers=admin, json=custom_body).status_code == 409
    assert client.patch("/api/v1/models/providers/custom-vllm", headers=admin, json={"timeout_seconds": 150}).status_code == 200
    assert client.delete("/api/v1/models/providers/custom-vllm", headers=admin).status_code == 204
    assert client.get("/api/v1/models/providers/custom-vllm", headers=admin).status_code == 404
    assert client.delete("/api/v1/models/providers/deterministic", headers=admin).status_code == 409

    # Resolve policy enforcement (403 on restricted -> openrouter)
    denied = client.post(
        "/api/v1/models/resolve",
        headers=admin,
        json={
            "data_classification": "restricted",
            "override": {"provider_id": "openrouter", "model": "openai/gpt-4.1"},
        },
    )
    assert denied.status_code == 403

    # Test & discover deterministic provider
    assert client.post("/api/v1/models/providers/deterministic/test", headers=admin).json()["ok"] is True
    assert client.get("/api/v1/models/providers/deterministic/discover", headers=admin).json()["count"] >= 1

    # Complete playground call
    comp = client.post(
        "/api/v1/models/complete",
        headers=admin,
        json={"user_prompt": "Summarize architecture", "data_classification": "restricted"},
    )
    assert comp.status_code == 200 and comp.json()["provider_id"] == "deterministic"

    # Routing GET/PUT
    rt = client.get("/api/v1/models/routing", headers=admin).json()
    assert client.put("/api/v1/models/routing", headers=admin, json=rt).status_code == 200

    # Standalone agent invoke accepts model_override & data_classification
    inv = client.post(
        "/api/v1/agents/discovery_agent/invoke",
        headers=admin,
        json={
            "product_code": "PAY-CORE",
            "data_classification": "restricted",
            "model_override": {"provider_id": "ollama-local", "model": "qwen2.5-coder:14b"},
            "payload": {"product_code": "PAY-CORE"},
        },
    )
    assert inv.status_code == 200 and inv.json()["status"] == "succeeded"

    # A2A well-known card exposes models_endpoint
    assert client.get("/.well-known/agent.json").json()["capabilities"]["models_endpoint"] == "/api/v1/models/catalog"

    reset_model_registry_singleton()
