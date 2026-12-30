from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
import yaml

from app.agent_sdk.registry import get_default_registry
from app.core.config import get_settings


class StepSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id: str
    version: str = "1.0.0"
    cacheable: bool = False
    input_overrides: dict[str, Any] = Field(default_factory=dict)

    @property
    def agent_ref(self) -> str:
        return f"{self.agent_id}@{self.version}"


class StageSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    progress_pct: int = Field(ge=0, le=100)
    depends_on: list[str] = Field(default_factory=list)
    steps: list[StepSpec] = Field(min_length=1)


class WorkflowSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workflow_id: str
    version: str = "1.0.0"
    name: str
    description: str = ""
    default_cache_enabled: bool = False
    investigation_mode: str = "single_pass"
    stages: list[StageSpec] = Field(min_length=1)

    def to_stage_plan(self) -> list[tuple[str, list[str], int]]:
        return [(s.name, [st.agent_id for st in s.steps], s.progress_pct) for s in self.stages]


def _workflows_dir() -> Path:
    return get_settings().config_dir / "workflows"


def validate_workflow(spec: WorkflowSpec) -> list[str]:
    """Fail-fast validation ensuring every pinned agent@version and depends_on target exists."""
    registry = get_default_registry()
    errors: list[str] = []
    seen_stages: set[str] = set()
    for stage in spec.stages:
        if stage.name in seen_stages:
            errors.append(f"{spec.workflow_id}: duplicate stage '{stage.name}'")
        for dep in stage.depends_on:
            if dep not in seen_stages:
                errors.append(f"{spec.workflow_id}: stage '{stage.name}' depends on unknown/later stage '{dep}'")
        seen_stages.add(stage.name)
        for step in stage.steps:
            try:
                registry.get(step.agent_id, step.version)
            except KeyError:
                errors.append(f"{spec.workflow_id}: pinned agent '{step.agent_ref}' not found in registry")
    return errors


def load_workflow(workflow_id: str = "full_dossier", *, path: Path | None = None) -> WorkflowSpec:
    wf_path = path or (_workflows_dir() / f"{workflow_id}.yaml")
    if not wf_path.exists():
        raise FileNotFoundError(f"Workflow '{workflow_id}' not found at {wf_path}")
    raw = yaml.safe_load(wf_path.read_text(encoding="utf-8"))
    spec = WorkflowSpec.model_validate(raw)
    errs = validate_workflow(spec)
    if errs:
        raise ValueError("Invalid workflow definition: " + "; ".join(errs))
    return spec


def list_workflows() -> list[WorkflowSpec]:
    wf_dir = _workflows_dir()
    if not wf_dir.exists():
        return []
    specs: list[WorkflowSpec] = []
    for p in sorted(wf_dir.glob("*.yaml")):
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
        spec = WorkflowSpec.model_validate(raw)
        errs = validate_workflow(spec)
        if errs:
            raise ValueError(f"Invalid workflow {p.name}: " + "; ".join(errs))
        specs.append(spec)
    return specs
