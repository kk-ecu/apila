from __future__ import annotations

import logging
from typing import Any

import httpx

from app.core.config import Settings, get_settings
from app.modules.models.registry import get_model_registry
from app.modules.models.schemas import DataClassification, ModelSelectionOverride

logger = logging.getLogger("apila.llm_gateway")

# Fallback profile rates when running legacy single-provider mode
_PROFILE_RATES: dict[str, tuple[str, float]] = {
    "extraction_fast": ("gpt-4o-mini", 0.0005),
    "reasoning_standard": ("gpt-4.1-mini", 0.0020),
    "reasoning_high": ("gpt-4.1", 0.0040),
}


class ConfigurableLLMPort:
    """Host-level LLMPort supporting deterministic metering, single OpenAI-compatible endpoint,
    or full multi-provider ``ModelProviderRegistry`` (Ollama, OpenRouter, Azure AI Foundry,
    Azure OpenAI, Copilot SDK, LiteLLM, etc.).

    Agents never read API keys or construct HTTP clients directly.
    """

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        agent_id: str | None = None,
        data_classification: DataClassification = "internal",
        model_override: ModelSelectionOverride | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._agent_id = agent_id
        self._data_classification = data_classification
        self._model_override = model_override

    @property
    def provider(self) -> str:
        return self._settings.llm_provider

    def resolve_model(self, model_profile: str | None = None) -> str:
        if self._settings.llm_provider == "registry":
            target = get_model_registry().resolve(
                agent_id=self._agent_id,
                model_profile=model_profile,
                data_classification=self._data_classification,
                override=self._model_override,
            )
            return f"{target.provider_id}/{target.model}"
        if model_profile and model_profile in _PROFILE_RATES:
            return self._settings.llm_model_default or _PROFILE_RATES[model_profile][0]
        return self._settings.llm_model_default

    def record_usage(self, input_tokens: int, output_tokens: int, rate_per_k: float) -> tuple[int, int, float]:
        cost = round(((input_tokens + output_tokens) / 1000.0) * rate_per_k, 5)
        return input_tokens, output_tokens, cost

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        model_profile: str | None = None,
        temperature: float = 0.0,
        max_tokens: int = 2048,
    ) -> dict[str, Any]:
        """Call multi-provider registry, configured single endpoint, or deterministic metering stub."""
        if self._settings.llm_provider == "registry":
            override = self._model_override
            if override is None and (temperature != 0.0 or max_tokens != 2048):
                override = ModelSelectionOverride(temperature=temperature, max_tokens=max_tokens)
            return await get_model_registry().complete_with_fallback(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                agent_id=self._agent_id,
                model_profile=model_profile,
                data_classification=self._data_classification,
                override=override,
            )

        model = self.resolve_model(model_profile)
        rate = _PROFILE_RATES.get(model_profile or "", (model, 0.002))[1]

        if self._settings.llm_provider == "deterministic":
            est_in = max(1, len(system_prompt + user_prompt) // 4)
            est_out = 64
            _, _, cost = self.record_usage(est_in, est_out, rate)
            return {
                "provider": "deterministic",
                "model": model,
                "content": "",
                "input_tokens": est_in,
                "output_tokens": est_out,
                "cost_usd": cost,
                "is_simulated": True,
            }

        if not self._settings.llm_base_url or not self._settings.llm_api_key:
            raise RuntimeError(
                "LLM_PROVIDER='openai_compatible' requires both LLM_BASE_URL and LLM_API_KEY."
            )

        url = self._settings.llm_base_url.rstrip("/") + "/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._settings.llm_api_key}",
            "Content-Type": "application/json",
        }
        body = {
            "model": model,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=self._settings.llm_timeout_seconds) as client:
            res = await client.post(url, headers=headers, json=body)
            res.raise_for_status()
            data = res.json()

        usage = data.get("usage") or {}
        in_tok = int(usage.get("prompt_tokens", 0))
        out_tok = int(usage.get("completion_tokens", 0))
        _, _, cost = self.record_usage(in_tok, out_tok, rate)
        content = ""
        choices = data.get("choices") or []
        if choices:
            content = str((choices[0].get("message") or {}).get("content", ""))

        logger.info("llm.completion", extra={"extra": {"model": model, "tokens": in_tok + out_tok, "cost_usd": cost}})
        return {
            "provider": "openai_compatible",
            "model": model,
            "content": content,
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "cost_usd": cost,
            "is_simulated": False,
        }
