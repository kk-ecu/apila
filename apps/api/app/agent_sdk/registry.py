from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from app.agent_sdk.base import BaseAgent
from app.agent_sdk.schemas import SCHEMA_REGISTRY, export_json_schemas


class AgentRegistry:
    """SemVer-aware registry of pure, host-agnostic APILA agents."""

    def __init__(self) -> None:
        self._by_ref: dict[str, BaseAgent[Any, Any]] = {}
        self._versions: dict[str, list[str]] = {}

    def register(self, agent: BaseAgent[Any, Any]) -> None:
        ref = agent.spec.agent_ref
        if ref in self._by_ref:
            raise ValueError(f"Duplicate agent registration: {ref}")
        self._by_ref[ref] = agent
        vers = self._versions.setdefault(agent.spec.agent_id, [])
        vers.append(agent.spec.version)
        vers.sort(key=_semver_sort_key)

    def get(self, agent_id: str, version: str | None = None) -> BaseAgent[Any, Any]:
        if "@" in agent_id and version is None:
            agent_id, version = agent_id.split("@", 1)
        if version is not None:
            ref = f"{agent_id}@{version}"
            if ref not in self._by_ref:
                raise KeyError(f"Agent '{ref}' is not registered.")
            return self._by_ref[ref]
        vers = self._versions.get(agent_id)
        if not vers:
            raise KeyError(f"Agent '{agent_id}' is not registered.")
        return self._by_ref[f"{agent_id}@{vers[-1]}"]

    def list_agents(self) -> list[BaseAgent[Any, Any]]:
        latest = [self.get(aid) for aid in self._versions]
        return sorted(latest, key=lambda a: a.spec.role_number)

    def list_refs(self) -> list[str]:
        return sorted(self._by_ref.keys())

    def export_cards(self) -> list[dict[str, Any]]:
        return [a.agent_card() for a in self.list_agents()]

    def export_schemas(self) -> dict[str, dict[str, Any]]:
        return export_json_schemas()

    def validate_against_yaml(self, yaml_path: Path) -> list[str]:
        """Fail-fast drift check between declarative config/agents.yaml and registered code."""
        data = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        yaml_agents = data.get("agents", [])
        errors: list[str] = []
        seen_ids: set[str] = set()

        for item in yaml_agents:
            aid = item["id"]
            seen_ids.add(aid)
            if aid not in self._versions:
                errors.append(f"YAML agent '{aid}' has no registered handler.")
                continue
            handler = self.get(aid)
            spec = handler.spec
            if item["input_schema_ref"] != spec.input_schema_ref:
                errors.append(
                    f"{aid}: input_schema_ref mismatch (yaml={item['input_schema_ref']}, code={spec.input_schema_ref})"
                )
            if item["output_schema_ref"] != spec.output_schema_ref:
                errors.append(
                    f"{aid}: output_schema_ref mismatch (yaml={item['output_schema_ref']}, code={spec.output_schema_ref})"
                )
            if item["input_schema_ref"] not in SCHEMA_REGISTRY:
                errors.append(f"{aid}: input_schema_ref '{item['input_schema_ref']}' missing from SCHEMA_REGISTRY")
            if item["output_schema_ref"] not in SCHEMA_REGISTRY:
                errors.append(f"{aid}: output_schema_ref '{item['output_schema_ref']}' missing from SCHEMA_REGISTRY")
            yaml_tools = set(item.get("allowed_tools", []))
            code_tools = set(spec.allowed_tools)
            if yaml_tools != code_tools:
                errors.append(
                    f"{aid}: allowed_tools drift (yaml={sorted(yaml_tools)}, code={sorted(code_tools)})"
                )

        for aid in self._versions:
            if aid not in seen_ids:
                errors.append(f"Registered agent '{aid}' missing from {yaml_path.name}.")
        return errors


def _semver_sort_key(version: str) -> tuple[int, ...]:
    parts: list[int] = []
    for chunk in version.split("."):
        try:
            parts.append(int(chunk))
        except ValueError:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


_DEFAULT_REGISTRY: AgentRegistry | None = None


def build_default_registry() -> AgentRegistry:
    """Construct a registry containing all 19 pure APILA agent handlers."""
    from app.agent_sdk.agents.assurance import (
        BridgeGapAgent,
        ConflictDetectorAgent,
        FactCheckerAgent,
        GapFinderAgent,
        ReviewerAgent,
    )
    from app.agent_sdk.agents.governance import AuditorAgent, PublisherAgent, RaterAgent
    from app.agent_sdk.agents.ingestion import (
        DiscoveryAgent,
        FinderAgent,
        ScraperAgent,
        VersionIntelligenceAgent,
    )
    from app.agent_sdk.agents.research import (
        ArchitectureAgent,
        JiraIntelligenceAgent,
        RequirementsAgent,
        ResearcherAgent,
    )
    from app.agent_sdk.agents.studio import DiagramAgent, EditorialAgent, TechnicalWriterAgent

    reg = AgentRegistry()
    for cls in (
        DiscoveryAgent,
        FinderAgent,
        ScraperAgent,
        VersionIntelligenceAgent,
        ResearcherAgent,
        RequirementsAgent,
        ArchitectureAgent,
        JiraIntelligenceAgent,
        ConflictDetectorAgent,
        GapFinderAgent,
        BridgeGapAgent,
        RaterAgent,
        ReviewerAgent,
        FactCheckerAgent,
        DiagramAgent,
        TechnicalWriterAgent,
        EditorialAgent,
        PublisherAgent,
        AuditorAgent,
    ):
        reg.register(cls())
    return reg


def get_default_registry() -> AgentRegistry:
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        _DEFAULT_REGISTRY = build_default_registry()
    return _DEFAULT_REGISTRY
