"""Golden-product evaluation harness for APILA Trace & Plumbline.

Measures measurable enterprise intelligence quality against the curated PAY-CORE
ground-truth benchmark (retrieval recall@k, version authority classification,
conflict recall, gap recall, citation coverage, and unsupported-claim rate).

Usage:
    cd apps/api && .venv/bin/python scripts/eval_golden.py [--min-pass-rate 0.8]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import (
    Conflict,
    Document,
    DocumentVersion,
    EvidenceRecord,
    Finding,
    Gap,
    Product,
)
from app.core.security import AuthUser
from app.modules.trace.retrieval import hybrid_search

GOLDEN_RETRIEVAL_CASES = [
    ("idempotency retention 48h 72h", {"PAYARCH-4120", "PAY-482"}),
    ("ISO 20022 clearing gateway", {"OAS-PAY-2.4", "SP-INT-2026-02"}),
    ("RabbitMQ legacy architecture", {"PAYARCH-1012", "PAYARCH-2294", "SP-ARCH-2023"}),
    ("deprecated synchronous fallback", {"SP-INT-2026-02", "PAY-519"}),
]

GOLDEN_AUTHORITY_EXPECTATIONS = {
    ("PAYARCH-4120", "v4"): "current_approved",
    ("OAS-PAY-2.4", "2.4.0"): "current_approved",
    ("PAYARCH-1012", "v1"): "historical",
    ("SP-ARCH-2023", "v3"): "historical",
    ("PAY-482", "rev-9"): "implemented_undocumented",
    ("SP-INT-2026-02", "v2"): "unresolved_contradiction",
    ("SP-SEC-HSM-09", "v1.4"): "unresolved",
}

EXPECTED_CONFLICT_CODES = {"C-001", "C-002"}
EXPECTED_GAP_CODES = {"G-001"}


def run_golden_eval(product_code: str = "PAY-CORE") -> dict:
    eval_user = AuthUser(
        user_id="eval-runner",
        email="eval@apila.internal",
        display_name="Golden Eval Runner",
        roles=["RESEARCHER", "ARCHITECT_REVIEWER"],
        acl_groups=["dept-payments-read", "arch-board"],
    )
    with SessionLocal() as db:
        product = db.scalar(select(Product).where(Product.code == product_code))
        if not product:
            raise RuntimeError(f"Product '{product_code}' not found. Run app.seed first.")

        # 1. Retrieval Recall@5 + ACL leak check
        retrieval_hits = 0
        acl_leaks = 0
        retrieval_details = []
        for query, expected_ids in GOLDEN_RETRIEVAL_CASES:
            items = hybrid_search(
                db,
                query=query,
                user=eval_user,
                product_code=product_code,
                limit=5,
            )
            found_ids = {item["external_id"] for item in items}
            if "SP-SEC-HSM-09" in found_ids:
                acl_leaks += 1
            hit = bool(found_ids.intersection(expected_ids))
            if hit:
                retrieval_hits += 1
            retrieval_details.append(
                {
                    "query": query,
                    "expected_any": sorted(expected_ids),
                    "found": sorted(found_ids),
                    "hit": hit,
                }
            )
        retrieval_recall = retrieval_hits / len(GOLDEN_RETRIEVAL_CASES)

        # 2. Version Authority Classification Accuracy
        docs = db.scalars(select(Document).where(Document.product_id == product.id)).all()
        doc_map = {d.id: d.external_id for d in docs}
        versions = db.scalars(
            select(DocumentVersion).where(DocumentVersion.document_id.in_(list(doc_map.keys())))
        ).all() if doc_map else []
        actual_auth = {(doc_map[v.document_id], v.version_label): v.authority_class for v in versions}
        auth_checked = 0
        auth_correct = 0
        auth_mismatches = []
        for key, expected_cls in GOLDEN_AUTHORITY_EXPECTATIONS.items():
            if key in actual_auth:
                auth_checked += 1
                if actual_auth[key] == expected_cls:
                    auth_correct += 1
                else:
                    auth_mismatches.append(
                        {"doc": key[0], "version": key[1], "expected": expected_cls, "actual": actual_auth[key]}
                    )
        authority_accuracy = (auth_correct / auth_checked) if auth_checked else 0.0

        # 3. Conflict & Gap Recall
        conflict_codes = set(db.scalars(select(Conflict.conflict_code)).all())
        gap_codes = set(db.scalars(select(Gap.gap_code)).all())
        conflict_recall = len(conflict_codes.intersection(EXPECTED_CONFLICT_CODES)) / len(EXPECTED_CONFLICT_CODES)
        gap_recall = len(gap_codes.intersection(EXPECTED_GAP_CODES)) / len(EXPECTED_GAP_CODES)

        # 4. Citation Coverage & Unsupported Material Claim Rate
        findings = db.scalars(
            select(Finding).where(Finding.product_id == product.id).limit(200)
        ).all()
        material = [f for f in findings if f.is_material]
        cited_count = 0
        unsupported_count = 0
        for f in material:
            has_ev = db.scalar(select(EvidenceRecord.id).where(EvidenceRecord.finding_id == f.id).limit(1)) is not None
            if has_ev or f.evidence_status == "inferred":
                cited_count += 1
            if f.evidence_status == "unsupported":
                unsupported_count += 1
        citation_coverage = (cited_count / len(material)) if material else 0.0
        unsupported_rate = (unsupported_count / len(material)) if material else 0.0

        composite = round(
            (
                retrieval_recall * 0.25
                + authority_accuracy * 0.25
                + conflict_recall * 0.15
                + gap_recall * 0.15
                + citation_coverage * 0.20
            ),
            4,
        )

        return {
            "product_code": product_code,
            "retrieval_recall_at_5": round(retrieval_recall, 4),
            "version_authority_accuracy": round(authority_accuracy, 4),
            "conflict_recall": round(conflict_recall, 4),
            "gap_recall": round(gap_recall, 4),
            "material_citation_coverage": round(citation_coverage, 4),
            "unsupported_material_claim_rate": round(unsupported_rate, 4),
            "acl_leaks": acl_leaks,
            "composite_score": composite,
            "material_findings_checked": len(material),
            "authority_checked": auth_checked,
            "authority_mismatches": auth_mismatches,
            "retrieval_details": retrieval_details,
        }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run APILA golden-product evaluation harness.")
    parser.add_argument("--product", default="PAY-CORE")
    parser.add_argument("--min-score", type=float, default=0.80)
    args = parser.parse_args()

    result = run_golden_eval(args.product)
    print(json.dumps(result, indent=2))
    return 0 if (result["composite_score"] >= args.min_score and result["acl_leaks"] == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
