from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent_sdk.contracts import ResponseEnvelope
from app.agent_sdk.schemas import (
    ArchitectureGraphDelta,
    ConflictRegister,
    EngineeringHistoryFindings,
    FindingDelta,
    GapRegister,
    RequirementsFindings,
    ReviewFindings,
    VerificationReport,
)
from app.models import EvidenceRecord, Finding, Product, ResearchRun


class HostPersistenceAdapter:
    """Single DB-write boundary translating pure agent output deltas into APILA ORM rows.

    Pure agents NEVER touch SQLAlchemy sessions directly.
    """

    @staticmethod
    def _upsert_finding_delta(
        db: Session,
        *,
        run: ResearchRun,
        product: Product,
        delta: FindingDelta,
    ) -> Finding:
        existing = db.scalar(
            select(Finding).where(Finding.run_id == run.id, Finding.finding_code == delta.code)
        )
        if existing is not None:
            return existing
        f = Finding(
            finding_code=delta.code,
            run_id=run.id,
            product_id=product.id,
            component_name=delta.component,
            category=delta.category,
            claim=delta.claim,
            is_material=delta.is_material,
            evidence_status=delta.evidence_status,
            validity=delta.validity,
            confidence=delta.confidence,
            confidence_method=delta.confidence_method,
            review_status="pending",
            created_by_agent=delta.created_by_agent,
        )
        db.add(f)
        db.flush()
        for hit in delta.evidence:
            db.add(
                EvidenceRecord(
                    finding_id=f.id,
                    document_version_id=uuid.UUID(hit.version_id),
                    chunk_id=uuid.UUID(hit.chunk_id) if hit.chunk_id else None,
                    source_section=hit.section_path,
                    excerpt=hit.content[:500],
                    stance=hit.stance,
                    source_url=hit.url,
                )
            )
        return f

    @classmethod
    def apply_response(
        cls,
        db: Session,
        *,
        run: ResearchRun,
        product: Product,
        response: ResponseEnvelope,
    ) -> int:
        """Persist pure typed output deltas from a succeeded agent ResponseEnvelope."""
        if response.status != "succeeded" or response.output is None:
            return 0
        out = response.output
        mutated = 0

        if isinstance(
            out,
            (
                RequirementsFindings,
                ArchitectureGraphDelta,
                EngineeringHistoryFindings,
                ConflictRegister,
                GapRegister,
            ),
        ):
            for delta in out.findings:
                cls._upsert_finding_delta(db, run=run, product=product, delta=delta)
                mutated += 1

        elif isinstance(out, ReviewFindings):
            for verdict in out.verdicts:
                f = db.get(Finding, uuid.UUID(verdict.finding_id))
                if f is None or f.run_id != run.id:
                    continue
                f.verified_by_agent = verdict.verified_by_agent
                f.review_status = verdict.review_status
                if verdict.reviewer_notes:
                    f.reviewer_notes = verdict.reviewer_notes
                mutated += 1

        elif isinstance(out, VerificationReport):
            for dec in out.decisions:
                f = db.get(Finding, uuid.UUID(dec.finding_id))
                if f is None or f.run_id != run.id:
                    continue
                changed = False
                if dec.new_status != dec.previous_status:
                    f.evidence_status = dec.new_status
                    f.verified_by_agent = dec.verified_by_agent
                    changed = True
                if dec.entailment_method != "citation_count_only" and dec.entailment_verdict != "NO_EVIDENCE":
                    f.verified_by_agent = dec.verified_by_agent
                    f.confidence = dec.entailment_confidence
                    f.confidence_method = f"FactChecker ({dec.entailment_method}: {dec.entailment_verdict})"
                    if dec.entailment_verdict in ("CONTRADICTED", "UNSUPPORTED") and dec.rationale:
                        note = f"[FactCheck {dec.entailment_verdict}] {dec.rationale}"
                        if note not in (f.reviewer_notes or ""):
                            f.reviewer_notes = f"{f.reviewer_notes}\n{note}".strip() if f.reviewer_notes else note
                    changed = True
                if changed:
                    mutated += 1

        return mutated
