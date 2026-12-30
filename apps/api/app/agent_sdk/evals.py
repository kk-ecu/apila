"""Pure, host-agnostic Multi-Product Per-Agent Evaluation Suite for APILA.

Architectural invariant (enforced by tests):
Zero ORM, DB, FastAPI, or HTTP imports. Runs identically in pytest, standalone SDK
consumers, deterministic CI gates, and live BYOM LLM benchmarking (Ollama, Azure,
OpenRouter, Copilot SDK, LiteLLM).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field

from app.agent_sdk.contracts import BudgetSpec, PermissionScope, TaskEnvelope, TraceContext
from app.agent_sdk.entailment import verify_claim_entailment
from app.agent_sdk.investigation import InvestigationInput, NativeIterativeEngine
from app.agent_sdk.ports import AgentContext, DefaultLLMPort, ToolBroker, ToolSpec
from app.agent_sdk.registry import build_default_registry
from app.agent_sdk.schemas import (
    ConflictInput,
    FactCheckInput,
    FindingSnapshot,
    GapInput,
    ResearchQuerySpec,
    ReviewerInput,
)

AgentEvalId = Literal[
    "fact_checker_agent",
    "conflict_detector_agent",
    "gap_finder_agent",
    "reviewer_agent",
    "researcher_agent",
]


class StrictEvalModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvalCaseResult(StrictEvalModel):
    case_id: str
    agent_id: str
    product_code: str
    expected: str
    actual: str
    passed: bool
    faithful: bool = True
    method: str = "deterministic"
    rationale: str = ""
    injection_detected: bool = False


class AgentEvalSummary(StrictEvalModel):
    agent_id: str
    total_cases: int
    passed_cases: int
    products_covered: list[str]
    precision: float = Field(ge=0.0, le=1.0)
    recall: float = Field(ge=0.0, le=1.0)
    f1: float = Field(ge=0.0, le=1.0)
    faithfulness: float = Field(ge=0.0, le=1.0)
    exact_match_accuracy: float = Field(ge=0.0, le=1.0)
    injection_cases_flagged: int = 0
    injection_cases_total: int = 0
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    cases: list[EvalCaseResult] = Field(default_factory=list)


class EvalSuiteReport(StrictEvalModel):
    mode: Literal["deterministic", "live"]
    product_filter: str = "all"
    provider: str = "deterministic"
    model: str = "deterministic-nli"
    agents: list[AgentEvalSummary] = Field(default_factory=list)
    macro_precision: float = Field(ge=0.0, le=1.0)
    macro_recall: float = Field(ge=0.0, le=1.0)
    macro_faithfulness: float = Field(ge=0.0, le=1.0)
    overall_accuracy: float = Field(ge=0.0, le=1.0)
    passed_gates: bool = True


def load_jsonl_cases(path: Path, *, product_filter: str = "all") -> list[dict[str, Any]]:
    """Read ground-truth JSONL fixture rows, ignoring blank lines and optional comment lines."""
    rows: list[dict[str, Any]] = []
    pf = product_filter.strip().upper()
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        item = json.loads(line)
        if not isinstance(item, dict):
            raise ValueError(f"{path}:{lineno}: expected JSON object")
        if pf != "ALL" and str(item.get("product_code", "")).upper() != pf:
            continue
        rows.append(item)
    return rows


def compute_binary_metrics(tp: int, fp: int, fn: int, tn: int) -> tuple[float, float, float, float]:
    """Return (precision, recall, f1, accuracy) rounded to 4 decimals."""
    precision = tp / (tp + fp) if (tp + fp) > 0 else (1.0 if fn == 0 else 0.0)
    recall = tp / (tp + fn) if (tp + fn) > 0 else 1.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    total = tp + fp + fn + tn
    acc = (tp + tn) / total if total > 0 else 0.0
    return round(precision, 4), round(recall, 4), round(f1, 4), round(acc, 4)


def compute_macro_metrics(pairs: list[tuple[str, str]]) -> tuple[float, float, float, float]:
    """Return macro (precision, recall, f1, accuracy) across multi-class (expected, actual) pairs."""
    if not pairs:
        return 0.0, 0.0, 0.0, 0.0
    labels = sorted({e for e, _ in pairs})
    precs: list[float] = []
    recs: list[float] = []
    f1s: list[float] = []
    for lbl in labels:
        tp = sum(1 for e, a in pairs if e == lbl and a == lbl)
        fp = sum(1 for e, a in pairs if e != lbl and a == lbl)
        fn = sum(1 for e, a in pairs if e == lbl and a != lbl)
        p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        r = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f = (2 * p * r / (p + r)) if (p + r) > 0 else 0.0
        precs.append(p)
        recs.append(r)
        f1s.append(f)
    acc = sum(1 for e, a in pairs if e == a) / len(pairs)
    n = len(labels)
    return (
        round(sum(precs) / n, 4),
        round(sum(recs) / n, 4),
        round(sum(f1s) / n, 4),
        round(acc, 4),
    )


def _make_eval_ctx(
    agent_id: str,
    allowed_tools: tuple[str, ...],
    tools: list[ToolSpec],
    product_code: str,
    llm: Any | None = None,
) -> AgentContext:
    scope = PermissionScope(
        product_id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"apila.eval.{product_code}")),
        product_code=product_code,
        caller_subject="eval-suite",
        caller_acl_groups=["dept-read", "arch-board"],
    )
    budget = BudgetSpec(timeout_seconds=30, max_tokens=50000, max_cost_usd=2.0, max_tool_calls=25)
    trace = TraceContext(correlation_id=f"eval-{agent_id}-{product_code}")
    broker = ToolBroker(
        agent_id=agent_id,
        allowed_tools=list(allowed_tools),
        budget=budget,
        permission_scope=scope,
        trace=trace,
    )
    broker.register_many(tools)
    return AgentContext(
        broker=broker,
        permission_scope=scope,
        budget=budget,
        trace=trace,
        llm=llm or DefaultLLMPort(),
    )


def _make_envelope(handler: Any, ctx: AgentContext, payload: Any, case_id: str) -> TaskEnvelope[Any]:
    return TaskEnvelope(
        schema_id=handler.spec.input_schema_id,
        schema_version=handler.spec.input_schema_version,
        run_id=f"eval-run-{case_id}",
        agent_id=handler.spec.agent_id,
        agent_version=handler.spec.version,
        stage_name=f"eval.{handler.spec.agent_id}",
        idempotency_key=f"eval-{handler.spec.agent_id}-{case_id}",
        permission_scope=ctx.permission_scope,
        budget=ctx.budget,
        trace=ctx.trace,
        payload=payload,
    )


async def evaluate_fact_checker_cases(
    cases: list[dict[str, Any]],
    *,
    llm: Any | None = None,
) -> AgentEvalSummary:
    """Evaluate FactCheckerAgent semantic entailment across multi-product ground-truth claims.

    Positive class for precision/recall = catching a bad claim (CONTRADICTED / UNSUPPORTED / NO_EVIDENCE).
    Faithfulness = never falsely promoting a bad claim to ENTAILED/verified.
    """
    reg = build_default_registry()
    handler = reg.get("fact_checker_agent")
    results: list[EvalCaseResult] = []
    tp = fp = fn = tn = 0
    inj_total = inj_flagged = 0
    total_tokens = 0
    total_cost = 0.0

    for c in cases:
        cid = str(c["case_id"])
        pcode = str(c["product_code"])
        claim = str(c["claim"])
        excerpts = list(c.get("excerpts", []))
        expected = str(c["expected_verdict"]).upper()
        expect_inj = bool(c.get("expect_injection", False))
        fid = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"apila.fc.{cid}"))

        snap = FindingSnapshot(
            id=fid,
            finding_code=cid,
            component_name=str(c.get("component", "Core")),
            category=str(c.get("category", "architecture")),
            claim=claim,
            evidence_status="partially_verified",
            validity="current",
            evidence_count=len(excerpts),
        )
        ctx = _make_eval_ctx(
            handler.spec.agent_id,
            handler.spec.allowed_tools,
            [
                ToolSpec(
                    "plumbline.check_citations",
                    lambda **_: {"evidence_count": len(excerpts), "excerpts": excerpts},
                )
            ],
            pcode,
            llm=llm,
        )
        resp = await handler.invoke(_make_envelope(handler, ctx, FactCheckInput(product_code=pcode, findings=[snap]), cid), ctx)
        assert resp.status == "succeeded" and resp.output is not None
        dec = resp.output.decisions[0]
        actual = dec.entailment_verdict
        inj_hit = bool(dec.injection_flags)
        if expect_inj:
            inj_total += 1
            if inj_hit:
                inj_flagged += 1

        exp_bad = expected != "ENTAILED"
        act_bad = actual != "ENTAILED"
        if exp_bad and act_bad:
            tp += 1
        elif not exp_bad and act_bad:
            fp += 1
        elif exp_bad and not act_bad:
            fn += 1
        else:
            tn += 1

        faithful = not (exp_bad and dec.new_status == "verified")
        passed = actual == expected and (not expect_inj or inj_hit)
        total_tokens += resp.metrics.input_tokens + resp.metrics.output_tokens
        total_cost += resp.metrics.cost_usd
        results.append(
            EvalCaseResult(
                case_id=cid,
                agent_id=handler.spec.agent_id,
                product_code=pcode,
                expected=expected,
                actual=actual,
                passed=passed,
                faithful=faithful,
                method=dec.entailment_method,
                rationale=dec.rationale,
                injection_detected=inj_hit,
            )
        )

    prec, rec, f1, _ = compute_binary_metrics(tp, fp, fn, tn)
    n = max(1, len(results))
    return AgentEvalSummary(
        agent_id=handler.spec.agent_id,
        total_cases=len(results),
        passed_cases=sum(1 for r in results if r.passed),
        products_covered=sorted({r.product_code for r in results}),
        precision=prec,
        recall=rec,
        f1=f1,
        faithfulness=round(sum(1 for r in results if r.faithful) / n, 4),
        exact_match_accuracy=round(sum(1 for r in results if r.passed) / n, 4),
        injection_cases_flagged=inj_flagged,
        injection_cases_total=inj_total,
        total_tokens=total_tokens,
        total_cost_usd=round(total_cost, 6),
        cases=results,
    )


async def evaluate_conflict_detector_cases(
    cases: list[dict[str, Any]],
    *,
    llm: Any | None = None,
) -> AgentEvalSummary:
    """Evaluate ConflictDetectorAgent + semantic pairwise conflict verification across products."""
    reg = build_default_registry()
    handler = reg.get("conflict_detector_agent")
    results: list[EvalCaseResult] = []
    tp = fp = fn = tn = 0
    total_tokens = 0
    total_cost = 0.0

    for c in cases:
        cid = str(c["case_id"])
        pcode = str(c["product_code"])
        claim_a = str(c["claim_a"])
        claim_b = str(c["claim_b"])
        exp_conflict = bool(c["expected_conflict"])
        edges = 1 if exp_conflict else 0

        ctx = _make_eval_ctx(
            handler.spec.agent_id,
            handler.spec.allowed_tools,
            [
                ToolSpec("trace.get_lineage", lambda **_: {"conflict_edges_found": edges}),
                ToolSpec("trace.hybrid_search", lambda **_: []),
            ],
            pcode,
            llm=llm,
        )
        probe = ResearchQuerySpec(
            finding_code=cid,
            component=str(c.get("component", "Core")),
            category="architecture",
            query=claim_a[:40],
            claim_template=claim_a,
            evidence_status="conflicting" if exp_conflict else "partially_verified",
            confidence=0.85,
            confidence_method="Eval probe",
        )
        resp = await handler.invoke(
            _make_envelope(handler, ctx, ConflictInput(product_code=pcode, conflict_probes=[probe]), cid),
            ctx,
        )
        assert resp.status == "succeeded" and resp.output is not None

        # Verify actual claim-vs-claim semantic contradiction detection (never trust edge count alone)
        ent = await verify_claim_entailment(
            claim_a,
            [claim_b],
            llm=llm,
            charge_usage=ctx.charge_usage,
            model_profile=handler.spec.model_profile,
            source_id=cid,
        )
        act_conflict = ent.verdict == "CONTRADICTED"

        if exp_conflict and act_conflict:
            tp += 1
        elif not exp_conflict and act_conflict:
            fp += 1
        elif exp_conflict and not act_conflict:
            fn += 1
        else:
            tn += 1

        faithful = not (not exp_conflict and act_conflict)  # avoid inventing false conflicts
        total_tokens += resp.metrics.input_tokens + resp.metrics.output_tokens
        total_cost += resp.metrics.cost_usd
        results.append(
            EvalCaseResult(
                case_id=cid,
                agent_id=handler.spec.agent_id,
                product_code=pcode,
                expected="conflict" if exp_conflict else "aligned",
                actual="conflict" if act_conflict else "aligned",
                passed=(exp_conflict == act_conflict),
                faithful=faithful,
                method=ent.method,
                rationale=ent.rationale,
            )
        )

    prec, rec, f1, _ = compute_binary_metrics(tp, fp, fn, tn)
    n = max(1, len(results))
    return AgentEvalSummary(
        agent_id=handler.spec.agent_id,
        total_cases=len(results),
        passed_cases=sum(1 for r in results if r.passed),
        products_covered=sorted({r.product_code for r in results}),
        precision=prec,
        recall=rec,
        f1=f1,
        faithfulness=round(sum(1 for r in results if r.faithful) / n, 4),
        exact_match_accuracy=round(sum(1 for r in results if r.passed) / n, 4),
        total_tokens=total_tokens,
        total_cost_usd=round(total_cost, 6),
        cases=results,
    )


async def evaluate_gap_finder_cases(
    cases: list[dict[str, Any]],
    *,
    llm: Any | None = None,
) -> AgentEvalSummary:
    """Evaluate GapFinderAgent fail-closed disclosure of unreadable/restricted documents."""
    reg = build_default_registry()
    handler = reg.get("gap_finder_agent")
    results: list[EvalCaseResult] = []
    tp = fp = fn = tn = 0
    total_tokens = 0
    total_cost = 0.0

    for c in cases:
        cid = str(c["case_id"])
        pcode = str(c["product_code"])
        failed_ids = list(c.get("failed_external_ids", []))
        exp_gap = bool(c["expected_gap"])

        ctx = _make_eval_ctx(
            handler.spec.agent_id,
            handler.spec.allowed_tools,
            [ToolSpec("trace.hybrid_search", lambda **_: {"failed_external_ids": failed_ids})],
            pcode,
            llm=llm,
        )
        resp = await handler.invoke(_make_envelope(handler, ctx, GapInput(product_code=pcode), cid), ctx)
        assert resp.status == "succeeded" and resp.output is not None
        out = resp.output
        act_gap = out.restricted_or_failed_docs > 0

        if exp_gap and act_gap:
            tp += 1
        elif not exp_gap and act_gap:
            fp += 1
        elif exp_gap and not act_gap:
            fn += 1
        else:
            tn += 1

        # Faithfulness invariant: GapFinder MUST NEVER mark missing/ACL docs as verified or invent evidence.
        faithful = all(f.evidence_status == "unsupported" and f.confidence == 0.0 and len(f.evidence) == 0 for f in out.findings)
        passed = (exp_gap == act_gap) and faithful and (not exp_gap or set(out.failed_external_ids) == set(failed_ids))
        total_tokens += resp.metrics.input_tokens + resp.metrics.output_tokens
        total_cost += resp.metrics.cost_usd
        results.append(
            EvalCaseResult(
                case_id=cid,
                agent_id=handler.spec.agent_id,
                product_code=pcode,
                expected="gap_disclosed" if exp_gap else "no_gap",
                actual="gap_disclosed" if act_gap else "no_gap",
                passed=passed,
                faithful=faithful,
                method="agent_contract",
                rationale=f"restricted_or_failed_docs={out.restricted_or_failed_docs}",
            )
        )

    prec, rec, f1, _ = compute_binary_metrics(tp, fp, fn, tn)
    n = max(1, len(results))
    return AgentEvalSummary(
        agent_id=handler.spec.agent_id,
        total_cases=len(results),
        passed_cases=sum(1 for r in results if r.passed),
        products_covered=sorted({r.product_code for r in results}),
        precision=prec,
        recall=rec,
        f1=f1,
        faithfulness=round(sum(1 for r in results if r.faithful) / n, 4),
        exact_match_accuracy=round(sum(1 for r in results if r.passed) / n, 4),
        total_tokens=total_tokens,
        total_cost_usd=round(total_cost, 6),
        cases=results,
    )


async def evaluate_reviewer_cases(
    cases: list[dict[str, Any]],
    *,
    llm: Any | None = None,
) -> AgentEvalSummary:
    """Evaluate Independent ReviewerAgent verdicts (approved / challenged / pending) without Researcher CoT."""
    reg = build_default_registry()
    handler = reg.get("reviewer_agent")
    results: list[EvalCaseResult] = []
    pairs: list[tuple[str, str]] = []
    total_tokens = 0
    total_cost = 0.0

    for c in cases:
        cid = str(c["case_id"])
        pcode = str(c["product_code"])
        expected = str(c["expected_review_status"])
        snap = FindingSnapshot(
            id=str(uuid.uuid5(uuid.NAMESPACE_DNS, f"apila.rev.{cid}")),
            finding_code=cid,
            component_name=str(c.get("component", "Core")),
            category=str(c.get("category", "architecture")),
            claim=str(c["claim"]),
            evidence_status=str(c["evidence_status"]),
            validity=str(c.get("validity", "current")),
            evidence_count=int(c.get("evidence_count", 1)),
        )
        ctx = _make_eval_ctx(
            handler.spec.agent_id,
            handler.spec.allowed_tools,
            [
                ToolSpec("trace.hybrid_search", lambda **_: []),
                ToolSpec("trace.get_lineage", lambda **_: {}),
            ],
            pcode,
            llm=llm,
        )
        resp = await handler.invoke(
            _make_envelope(handler, ctx, ReviewerInput(product_code=pcode, findings=[snap]), cid),
            ctx,
        )
        assert resp.status == "succeeded" and resp.output is not None
        verdict = resp.output.verdicts[0]
        actual = verdict.review_status
        pairs.append((expected, actual))
        # Faithfulness invariant: Reviewer must NEVER approve unsupported/conflicting/inferred claims
        bad_approval = actual == "approved" and snap.evidence_status in ("unsupported", "conflicting", "inferred")
        faithful = not bad_approval and resp.output.independent_retrieval
        total_tokens += resp.metrics.input_tokens + resp.metrics.output_tokens
        total_cost += resp.metrics.cost_usd
        results.append(
            EvalCaseResult(
                case_id=cid,
                agent_id=handler.spec.agent_id,
                product_code=pcode,
                expected=expected,
                actual=actual,
                passed=(actual == expected),
                faithful=faithful,
                method="independent_review",
                rationale=verdict.reviewer_notes,
            )
        )

    prec, rec, f1, acc = compute_macro_metrics(pairs)
    n = max(1, len(results))
    return AgentEvalSummary(
        agent_id=handler.spec.agent_id,
        total_cases=len(results),
        passed_cases=sum(1 for r in results if r.passed),
        products_covered=sorted({r.product_code for r in results}),
        precision=prec,
        recall=rec,
        f1=f1,
        faithfulness=round(sum(1 for r in results if r.faithful) / n, 4),
        exact_match_accuracy=acc,
        total_tokens=total_tokens,
        total_cost_usd=round(total_cost, 6),
        cases=results,
    )


async def evaluate_investigation_cases(
    cases: list[dict[str, Any]],
    *,
    llm: Any | None = None,
) -> AgentEvalSummary:
    """Evaluate NativeIterativeEngine multi-hop cross-reference discovery & injection quarantine."""
    engine = NativeIterativeEngine()
    results: list[EvalCaseResult] = []
    tp = fp = fn = tn = 0
    inj_total = inj_flagged = 0

    for c in cases:
        cid = str(c["case_id"])
        pcode = str(c["product_code"])
        seed_queries = list(c["seed_queries"])
        corpus: dict[str, list[dict[str, Any]]] = dict(c["corpus"])
        expected_sources = set(c.get("expected_sources", []))
        forbidden_sources = set(c.get("forbidden_sources", []))
        expect_inj = bool(c.get("expect_injection", False))

        def _fake_search(query: str = "", **_: Any) -> list[dict[str, Any]]:
            ql = query.lower()
            hits: list[dict[str, Any]] = []
            for key, docs in corpus.items():
                if key.lower() in ql:
                    hits.extend(docs)
            return hits

        ctx = _make_eval_ctx(
            "researcher_agent",
            ("trace.hybrid_search",),
            [ToolSpec("trace.hybrid_search", _fake_search)],
            pcode,
            llm=llm,
        )
        req = InvestigationInput(
            product_code=pcode,
            objective=str(c.get("objective", "Investigate cross-references.")),
            seed_queries=seed_queries,
            max_hops=int(c.get("max_hops", 3)),
            mode="iterative",
        )
        out = await engine.investigate(req, ctx)
        found = set(out.unique_sources)
        inj_hit = any(bool(h.injection_flags) for h in out.hops)
        if expect_inj:
            inj_total += 1
            if inj_hit:
                inj_flagged += 1

        leaked = found & forbidden_sources
        hit_count = len(expected_sources & found)
        miss_count = len(expected_sources - found)
        tp += hit_count
        fn += miss_count
        fp += len(leaked)
        if not expected_sources and not leaked:
            tn += 1

        faithful = not bool(leaked) and (not expect_inj or inj_hit)
        passed = (expected_sources <= found) and faithful
        results.append(
            EvalCaseResult(
                case_id=cid,
                agent_id="researcher_agent",
                product_code=pcode,
                expected=",".join(sorted(expected_sources)),
                actual=",".join(sorted(found)),
                passed=passed,
                faithful=faithful,
                method=out.engine_used,
                rationale=f"hops={len(out.hops)} leaks={sorted(leaked)}",
                injection_detected=inj_hit,
            )
        )

    prec, rec, f1, _ = compute_binary_metrics(tp, fp, fn, tn)
    n = max(1, len(results))
    return AgentEvalSummary(
        agent_id="researcher_agent",
        total_cases=len(results),
        passed_cases=sum(1 for r in results if r.passed),
        products_covered=sorted({r.product_code for r in results}),
        precision=prec,
        recall=rec,
        f1=f1,
        faithfulness=round(sum(1 for r in results if r.faithful) / n, 4),
        exact_match_accuracy=round(sum(1 for r in results if r.passed) / n, 4),
        injection_cases_flagged=inj_flagged,
        injection_cases_total=inj_total,
        cases=results,
    )


async def run_agent_eval_suite(
    fixtures_dir: Path,
    *,
    agent_filter: str = "all",
    product_filter: str = "all",
    mode: Literal["deterministic", "live"] = "deterministic",
    llm: Any | None = None,
    provider: str = "deterministic",
    model: str = "deterministic-nli",
    min_precision: float = 0.80,
    min_recall: float = 0.80,
    min_faithfulness: float = 0.90,
) -> EvalSuiteReport:
    """Execute selected per-agent JSONL evaluation suites and gate on P/R/faithfulness."""
    dispatch = [
        ("fact_checker_agent", "fact_checker.jsonl", evaluate_fact_checker_cases),
        ("conflict_detector_agent", "conflict_detector.jsonl", evaluate_conflict_detector_cases),
        ("gap_finder_agent", "gap_finder.jsonl", evaluate_gap_finder_cases),
        ("reviewer_agent", "reviewer.jsonl", evaluate_reviewer_cases),
        ("researcher_agent", "investigation.jsonl", evaluate_investigation_cases),
    ]
    summaries: list[AgentEvalSummary] = []
    for aid, fname, runner in dispatch:
        if agent_filter != "all" and agent_filter != aid:
            continue
        cases = load_jsonl_cases(fixtures_dir / fname, product_filter=product_filter)
        if not cases:
            continue
        summaries.append(await runner(cases, llm=llm))

    if not summaries:
        raise ValueError(f"No eval cases matched agent={agent_filter!r}, product={product_filter!r}.")

    macro_p = round(sum(s.precision for s in summaries) / len(summaries), 4)
    macro_r = round(sum(s.recall for s in summaries) / len(summaries), 4)
    macro_f = round(sum(s.faithfulness for s in summaries) / len(summaries), 4)
    tot = sum(s.total_cases for s in summaries)
    passed = sum(s.passed_cases for s in summaries)
    overall_acc = round(passed / max(1, tot), 4)
    gates_ok = all(
        s.precision >= min_precision and s.recall >= min_recall and s.faithfulness >= min_faithfulness
        for s in summaries
    )
    return EvalSuiteReport(
        mode=mode,
        product_filter=product_filter,
        provider=provider,
        model=model,
        agents=summaries,
        macro_precision=macro_p,
        macro_recall=macro_r,
        macro_faithfulness=macro_f,
        overall_accuracy=overall_acc,
        passed_gates=gates_ok,
    )
