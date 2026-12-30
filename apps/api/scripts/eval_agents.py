"""Multi-Product Per-Agent Evaluation Suite CLI for APILA.

Measures Precision, Recall, F1, Faithfulness, and Exact-Match Accuracy across
labeled ground-truth JSONL fixtures spanning PAY-CORE, LEDGER-X, and IAM-CORE.

Examples:
    # Fast deterministic CI gate (zero LLM spend)
    cd apps/api && .venv/bin/python scripts/eval_agents.py

    # Filter one agent and one product
    cd apps/api && .venv/bin/python scripts/eval_agents.py --agent fact_checker_agent --product PAY-CORE

    # Live BYOM benchmarking (compare local Ollama vs Azure AI Foundry vs OpenRouter)
    cd apps/api && .venv/bin/python scripts/eval_agents.py --mode live --provider ollama --model qwen3:8b
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agent_sdk.evals import run_agent_eval_suite

DEFAULT_FIXTURES_DIR = Path(__file__).resolve().parents[1] / "evals" / "fixtures"


def _build_live_llm(provider: str | None, model: str | None):
    from app.core.config import get_settings
    from app.modules.agents.llm_gateway import ConfigurableLLMPort
    from app.modules.models.schemas import ModelSelectionOverride

    settings = get_settings()
    override = None
    if provider or model:
        override = ModelSelectionOverride(provider_id=provider, model=model)
    llm = ConfigurableLLMPort(settings, model_override=override)
    if llm.provider == "deterministic":
        raise RuntimeError(
            "Live eval mode requires LLM_PROVIDER='registry' or 'openai_compatible' (currently 'deterministic')."
        )
    return llm, (provider or llm.provider), (model or llm.resolve_model("reasoning_high"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Run APILA multi-product per-agent evaluation suite.")
    parser.add_argument(
        "--agent",
        default="all",
        choices=[
            "all",
            "fact_checker_agent",
            "conflict_detector_agent",
            "gap_finder_agent",
            "reviewer_agent",
            "researcher_agent",
        ],
    )
    parser.add_argument("--product", default="all", help="Filter product code (e.g. PAY-CORE) or 'all'.")
    parser.add_argument("--mode", default="deterministic", choices=["deterministic", "live"])
    parser.add_argument("--provider", default=None, help="Optional BYOM provider_id override for --mode live.")
    parser.add_argument("--model", default=None, help="Optional BYOM model override for --mode live.")
    parser.add_argument("--fixtures-dir", default=str(DEFAULT_FIXTURES_DIR))
    parser.add_argument("--min-precision", type=float, default=0.80)
    parser.add_argument("--min-recall", type=float, default=0.80)
    parser.add_argument("--min-faithfulness", type=float, default=0.90)
    parser.add_argument("--json-out", default=None, help="Optional path to write full JSON report.")
    args = parser.parse_args()

    llm = None
    provider = "deterministic"
    model = "deterministic-nli"
    if args.mode == "live":
        llm, provider, model = _build_live_llm(args.provider, args.model)

    report = asyncio.run(
        run_agent_eval_suite(
            Path(args.fixtures_dir),
            agent_filter=args.agent,
            product_filter=args.product,
            mode=args.mode,
            llm=llm,
            provider=provider,
            model=model,
            min_precision=args.min_precision,
            min_recall=args.min_recall,
            min_faithfulness=args.min_faithfulness,
        )
    )

    payload = report.model_dump(mode="json")
    if args.json_out:
        out_path = Path(args.json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(json.dumps(payload, indent=2))
    return 0 if report.passed_gates else 1


if __name__ == "__main__":
    raise SystemExit(main())
