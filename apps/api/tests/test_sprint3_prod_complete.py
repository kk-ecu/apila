"""Sprint 3 production-completeness tests:
- Binary ArtifactStore put_bytes/get_bytes on LocalArtifactStore and S3ArtifactStore (via fake boto3 client)
- Zero direct LocalArtifactStore bypasses in studio/{engine,router}.py
- Zero silent `except ...: pass` blocks in core/{db,cache,events,job_queue}.py, worker.py, and github.py
- AgentContext.invoke_llm_or_fallback() live success, exception fallback, and deterministic mode
- Live BYOM LLM invocation & token metering in RequirementsAgent, ArchitectureAgent,
  ConflictDetectorAgent, BridgeGapAgent, and ReviewerAgent
"""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path

from app.agent_sdk.agents.assurance import (
    BridgeGapAgent,
    ConflictDetectorAgent,
    ReviewerAgent,
)
from app.agent_sdk.agents.research import ArchitectureAgent, RequirementsAgent
from app.agent_sdk.contracts import BudgetSpec, PermissionScope, TraceContext
from app.agent_sdk.ports import AgentContext
from app.agent_sdk.schemas import (
    BridgeGapInput,
    ConflictInput,
    FindingSnapshot,
    ResearchQuerySpec,
    ReviewerInput,
    TrackInput,
)
from app.modules.connectors.adapters.storage import LocalArtifactStore, S3ArtifactStore


class _FakeS3Body:
    def __init__(self, data: bytes) -> None:
        self._data = data

    def read(self) -> bytes:
        return self._data


class _FakeS3Client:
    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], dict] = {}

    def put_object(
        self,
        Bucket: str,
        Key: str,
        Body: bytes,
        ContentType: str,
        Metadata: dict | None = None,
    ) -> None:
        self.objects[(Bucket, Key)] = {
            "Body": bytes(Body),
            "ContentType": ContentType,
            "Metadata": Metadata or {},
        }

    def get_object(self, Bucket: str, Key: str) -> dict:
        item = self.objects[(Bucket, Key)]
        return {"Body": _FakeS3Body(item["Body"]), "ContentType": item["ContentType"]}


class _FakeToolBroker:
    async def acall(self, name: str, **kwargs):
        if kwargs.get("mode") == "persist_conflicts_and_gaps":
            return {"conflicts_persisted": 1, "gaps_persisted": 2}
        if kwargs.get("mode") == "conflict_edges":
            return {"count": 1, "external_ids": ["DOC-1"]}
        if "retrieve" in name or "search" in name:
            return [
                {
                    "version_id": "ver-1",
                    "chunk_id": "chk-1",
                    "external_id": "DOC-1",
                    "source_type": "confluence",
                    "version_label": "v2",
                    "title": "Architecture Spec",
                    "section_path": "1.2",
                    "authority_class": "current_approved",
                    "content": "Service exposes REST API and enforces TLS 1.3.",
                    "url": "https://confluence.local/pages/DOC-1",
                    "score": 0.91,
                }
            ]
        if "conflict_edges" in name or "detect_conflicts" in name:
            return {"count": 1, "external_ids": ["DOC-1"]}
        if "bridge" in name or "persist" in name:
            return {"conflicts_persisted": 1, "gaps_persisted": 2}
        return {"ok": True}


class _FakeLiveLLM:
    provider = "ollama"

    def __init__(self, fail: bool = False) -> None:
        self.calls: list[dict] = []
        self.fail = fail

    def record_usage(self, input_tokens: int, output_tokens: int, rate_per_k: float) -> tuple[int, int, float]:
        return input_tokens, output_tokens, round(((input_tokens + output_tokens) / 1000.0) * rate_per_k, 5)

    async def complete(self, *, system_prompt: str, user_prompt: str, **kwargs):
        self.calls.append({"system": system_prompt, "user": user_prompt})
        if self.fail:
            raise RuntimeError("simulated provider timeout")
        return {"content": "synthesized live analysis", "input_tokens": 120, "output_tokens": 45}


class _FakeDeterministicLLM:
    provider = "deterministic"

    def record_usage(self, input_tokens: int, output_tokens: int, rate_per_k: float) -> tuple[int, int, float]:
        return input_tokens, output_tokens, round(((input_tokens + output_tokens) / 1000.0) * rate_per_k, 5)


def _make_ctx(llm) -> AgentContext:
    return AgentContext(
        broker=_FakeToolBroker(),
        permission_scope=PermissionScope(product_id="p1", product_code="BILL-1", caller_acl_groups=["eng"]),
        budget=BudgetSpec(timeout_seconds=15, max_tokens=50000, max_cost_usd=2.0, max_tool_calls=25),
        trace=TraceContext(correlation_id="sprint3-corr"),
        llm=llm,
    )


def test_artifact_store_binary_roundtrip_local_and_s3(tmp_path: Path) -> None:
    payload = b"%PDF-1.7\x00binary-bytes\xff"
    local = LocalArtifactStore(base_dir=str(tmp_path))
    safe_key, digest = local.put_bytes("exports/dossier.pdf", payload, content_type="application/pdf")
    assert safe_key == "exports/dossier.pdf"
    assert digest.startswith("sha256:")
    assert local.get_bytes("exports/dossier.pdf") == payload

    fake_client = _FakeS3Client()
    s3 = S3ArtifactStore(bucket="apila-test-bucket", client=fake_client)
    s3_key, s3_digest = s3.put_bytes(
        "exports/dossier.docx",
        payload,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    assert s3_key == "exports/dossier.docx"
    assert s3_digest == digest
    assert s3.get_bytes("exports/dossier.docx") == payload
    stored = fake_client.objects[("apila-test-bucket", "exports/dossier.docx")]
    assert stored["ContentType"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert stored["Metadata"]["sha256"] == digest


def test_studio_uses_factory_and_core_has_zero_silent_excepts() -> None:
    api_root = Path(__file__).resolve().parents[1] / "app"
    for rel in ("modules/studio/engine.py", "modules/studio/router.py"):
        src = (api_root / rel).read_text(encoding="utf-8")
        assert "LocalArtifactStore" not in src, f"{rel} still bypasses get_artifact_store()"
        assert "get_artifact_store" in src

    for rel in (
        "core/db.py",
        "core/cache.py",
        "core/events.py",
        "core/job_queue.py",
        "worker.py",
        "modules/connectors/adapters/github.py",
    ):
        tree = ast.parse((api_root / rel).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                assert not (len(node.body) == 1 and isinstance(node.body[0], ast.Pass)), (
                    f"{rel}:{node.lineno} still contains a silent `except: pass`"
                )


def test_invoke_llm_or_fallback_modes() -> None:
    async def _run() -> None:
        # 1. Live success meters real tokens
        live_llm = _FakeLiveLLM()
        live_ctx = _make_ctx(live_llm)
        text, warns = await live_ctx.invoke_llm_or_fallback(
            system_prompt="sys",
            user_prompt="usr",
            fallback_in_tokens=10,
            fallback_out_tokens=5,
            rate_per_k=0.002,
        )
        assert text == "synthesized live analysis"
        assert warns == []
        assert live_ctx.metrics.input_tokens == 120
        assert live_ctx.metrics.output_tokens == 45

        # 2. Live failure emits warning + falls back to deterministic tokens
        failing_ctx = _make_ctx(_FakeLiveLLM(fail=True))
        text_fb, warns_fb = await failing_ctx.invoke_llm_or_fallback(
            system_prompt="sys",
            user_prompt="usr",
            fallback_in_tokens=30,
            fallback_out_tokens=12,
            rate_per_k=0.002,
        )
        assert text_fb is None
        assert len(warns_fb) == 1
        assert failing_ctx.metrics.input_tokens == 30
        assert failing_ctx.metrics.output_tokens == 12

        # 3. Deterministic provider skips live call and preserves fallback counts
        det_ctx = _make_ctx(_FakeDeterministicLLM())
        text_det, warns_det = await det_ctx.invoke_llm_or_fallback(
            system_prompt="sys",
            user_prompt="usr",
            fallback_in_tokens=20,
            fallback_out_tokens=8,
            rate_per_k=0.002,
        )
        assert text_det is None
        assert warns_det == []
        assert det_ctx.metrics.input_tokens == 20
        assert det_ctx.metrics.output_tokens == 8

    asyncio.run(_run())


def test_five_reasoning_agents_invoke_live_llm_and_meter_tokens() -> None:
    llm = _FakeLiveLLM()
    ctx = _make_ctx(llm)
    spec = ResearchQuerySpec(
        finding_code="F-101",
        component="Billing API",
        category="architecture",
        query="architecture requirements API",
        claim_template="Billing service exposes REST API over TLS 1.3.",
        confidence=0.88,
        confidence_method="evidence_weighted_deterministic",
    )

    async def _run() -> None:
        _, req_w, _ = await RequirementsAgent().execute(
            TrackInput(product_code="BILL-1", query_specs=[spec]), ctx
        )
        _, arch_w, _ = await ArchitectureAgent().execute(
            TrackInput(product_code="BILL-1", query_specs=[spec]), ctx
        )
        _, conf_w, _ = await ConflictDetectorAgent().execute(
            ConflictInput(product_code="BILL-1", conflict_probes=[spec]), ctx
        )
        _, br_w, _ = await BridgeGapAgent().execute(
            BridgeGapInput(product_code="BILL-1", run_id="RUN-S3"), ctx
        )
        _, rev_w, _ = await ReviewerAgent().execute(
            ReviewerInput(
                product_code="BILL-1",
                findings=[
                    FindingSnapshot(
                        id="f-101",
                        finding_code="F-101",
                        component_name="Billing API",
                        category="architecture",
                        claim="Billing service exposes REST API over TLS 1.3.",
                        evidence_status="verified",
                        validity="current",
                        evidence_count=1,
                    )
                ],
            ),
            ctx,
        )
        for warns in (req_w, arch_w, conf_w, br_w, rev_w):
            assert warns == []

    asyncio.run(_run())
    assert len(llm.calls) == 5
    assert ctx.metrics.input_tokens == 600
    assert ctx.metrics.output_tokens == 225
