from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import html
from io import BytesIO
import json
from pathlib import Path
from typing import Any

from docx import Document as DocxDocument
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session
import yaml

from app.core.config import get_settings
from app.models import (
    Conflict,
    Diagram,
    Document,
    DocumentVersion,
    Dossier,
    DossierSection,
    Entity,
    EntityRelationship,
    EvidenceRecord,
    ExportArtifact,
    Finding,
    Gap,
    LineageEdge,
    Product,
    QualityEvaluation,
    QualityGateResult,
    ResearchRun,
    ResolutionProposal,
)
from app.modules.connectors.adapters.storage import get_artifact_store


def _validate_mermaid(code: str) -> str:
    stripped = code.strip()
    valid_starts = ("flowchart ", "graph ", "sequenceDiagram", "stateDiagram", "erDiagram")
    if stripped.startswith(valid_starts) and len(stripped.splitlines()) >= 2:
        return "valid"
    return "warning"


def _build_section_content(
    num: int,
    title: str,
    *,
    product: Product,
    run: ResearchRun,
    findings: list[Finding],
    conflicts: list[Conflict],
    gaps: list[Gap],
    proposals_by_gap: dict[Any, list[ResolutionProposal]],
    entities: list[Entity],
    rels: list[EntityRelationship],
    edges: list[LineageEdge],
    ev: QualityEvaluation | None,
    gates: list[QualityGateResult],
) -> tuple[str, list[str]]:
    by_code = {f.finding_code: f for f in findings}
    score_str = f"{float(ev.weighted_score):.1f} / 100" if ev else "Not evaluated"
    gate_str = (
        "PASSED"
        if (ev and ev.gates_passed)
        else f"BLOCKED ({ev.critical_defects if ev else '?'} critical gate failures)"
    )

    if num == 1:
        banner = (
            f"> **PUBLICATION GATE: {gate_str}** · Weighted Score: **{score_str}** · Source Mode: `{'MOCK' if run.is_mock_data else 'LIVE'}`\n\n"
        )
        body = (
            f"**{product.code} ({product.name})** dossier generated autonomously from run `{run.run_code}`. "
            f"Findings recorded: **{len(findings)}** | Open/disclosed conflicts: **{len(conflicts)}** | "
            f"Documented gaps: **{len(gaps)}** | Entities mapped: **{len(entities)}**."
        )
        if ev and ev.limitations_note:
            body += f"\n\n*{ev.limitations_note}*"
        return banner + body, sorted(by_code.keys())

    if num == 2:
        return (
            f"**Business Unit:** {product.business_unit or 'Enterprise'} | **Owner:** {product.owner_name or 'Unassigned'}\n\n"
            f"{product.description}",
            [c for c in ("F-001",) if c in by_code],
        )

    if num in (4, 5):
        req_f = [f for f in findings if f.category == "requirement"]
        lines = [f"- **[{f.finding_code}]** ({f.evidence_status}) {f.claim}" for f in req_f] or [
            "No requirement findings extracted in this run."
        ]
        return "\n".join(lines), [f.finding_code for f in req_f]

    if num in (6, 7, 8, 9, 11, 14):
        arch_f = [f for f in findings if f.category in ("architecture", "integration", "api")]
        ent_list = ", ".join(e.name for e in entities[:12]) or "None mapped"
        lines = [f"**Mapped Entities ({len(entities)}):** {ent_list}", ""]
        lines.extend(f"- **[{f.finding_code}]** ({f.evidence_status}) {f.claim}" for f in arch_f)
        return "\n".join(lines), [f.finding_code for f in arch_f]

    if num == 10:
        apis = [e.name for e in entities if e.entity_type == "api"]
        api_lines = [f"- `{a}`" for a in apis] or ["- No APIs catalogued."]
        cited = [c for c in ("F-001", "F-003") if c in by_code]
        if "F-003" in by_code:
            api_lines.append(f"\n**Active Conflict [F-003]:** {by_code['F-003'].claim}")
        return "\n".join(api_lines), cited

    if num == 12:
        sec_f = [f for f in findings if f.category == "security"]
        lines = [f"- **[{f.finding_code}]** ({f.evidence_status}) {f.claim}" for f in sec_f] or [
            "No verified security findings extracted; verify access controls manually."
        ]
        return "\n".join(lines), [f.finding_code for f in sec_f]

    if num == 13:
        ops_f = [f for f in findings if f.category in ("ops", "requirement")]
        lines = [f"- **[{f.finding_code}]** ({f.evidence_status}) {f.claim}" for f in ops_f] or [
            "Operational procedures require runbook verification."
        ]
        return "\n".join(lines), [f.finding_code for f in ops_f]

    if num == 15:
        adrs = [e.name for e in entities if e.entity_type == "adr"]
        drift_note = (
            "Unratified engineering changes (e.g., Jira `PAY-482`) remain flagged until formal ADR approval."
            if product.code == "PAY-CORE"
            else "Unratified engineering or operational changes remain flagged until formal ADR approval."
        )
        cited = [f.finding_code for f in findings if f.evidence_status == "conflicting"]
        return (
            "Catalogued ADRs: " + (", ".join(f"`{a}`" for a in adrs) if adrs else "None found.")
            + f"\n\n{drift_note}",
            cited,
        )

    if num == 16:
        lines = [f"**Lineage Edges Preserved:** {len(edges)}", ""]
        for e in edges[:12]:
            lines.append(f"- `{e.relation_type}` ({e.detected_by}): {e.evidence_note or ''}")
        cited = [f.finding_code for f in findings if f.evidence_status in ("conflicting", "historical")]
        return "\n".join(lines), cited

    if num == 18:
        lines = []
        if conflicts:
            lines.append("### Preserved Conflicts")
            for c in conflicts:
                lines.append(f"- **{c.conflict_code} ({c.severity.upper()})** — {c.summary} *(A: {c.source_a} | B: {c.source_b})*")
        if gaps:
            lines.append("\n### Documented Gaps & Bridge Proposals")
            for g in gaps:
                props = proposals_by_gap.get(g.id, [])
                prop_txt = f" [{props[0].proposal_kind}: {props[0].proposal_text}]" if props else ""
                lines.append(f"- **{g.gap_code} ({g.severity.upper()})** — {g.description}{prop_txt}")
        return "\n".join(lines) or "No gaps or conflicts recorded.", sorted(by_code.keys())

    if num == 19:
        failed_gates = [g for g in gates if not g.passed]
        lines = [f"**Quality Gate Posture:** {gate_str}", ""]
        for g in failed_gates:
            lines.append(f"- **FAIL [{g.gate_key}]** — {g.detail}")
        if not failed_gates:
            lines.append("- All mandatory quality gates passed.")
        flagged = [f.finding_code for f in findings if f.evidence_status in ("conflicting", "unsupported")]
        return "\n".join(lines), flagged

    if num == 20:
        lines = ["| Finding | Component | Status | Review |", "| :--- | :--- | :--- | :--- |"]
        for f in findings:
            lines.append(f"| {f.finding_code} | {f.component_name or '-'} | {f.evidence_status} | {f.review_status} |")
        return "\n".join(lines), [f.finding_code for f in findings]

    if num == 21:
        lines = [
            f"Run ID: `{run.run_code}` | Generated: `{datetime.now(timezone.utc).isoformat()}` | Source Mode: `{'MOCK' if run.is_mock_data else 'LIVE'}`",
            "",
        ]
        for f in findings:
            lines.append(f"- **[{f.finding_code}]** {f.confidence_method or f.evidence_status}")
        return "\n".join(lines), [f.finding_code for f in findings]

    return (
        f"Section **{title}** synthesised for `{product.code}` from {len(findings)} findings, "
        f"{len(entities)} entities, and {len(rels)} entity relationships.",
        [f.finding_code for f in findings[:2]],
    )


def _safe_node_id(raw: str) -> str:
    import re as _re
    cleaned = _re.sub(r"[^a-zA-Z0-9_]", "_", raw).strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"n_{cleaned}"
    return cleaned[:32]


def _generate_diagrams(
    product: Product,
    entities: list[Entity],
    rels: list[EntityRelationship],
    edges: list[LineageEdge],
    conflicts: list[Conflict] | None = None,
) -> list[dict[str, Any]]:
    ent_by_id = {e.id: e for e in entities}
    dep_lines = ["flowchart LR"]
    for r in rels[:12]:
        fe = ent_by_id.get(r.from_entity_id)
        te = ent_by_id.get(r.to_entity_id)
        if fe and te:
            fn = _safe_node_id(fe.canonical_key)
            tn = _safe_node_id(te.canonical_key)
            safe_fn_lbl = fe.name.replace('"', "'")
            safe_tn_lbl = te.name.replace('"', "'")
            dep_lines.append(f'  {fn}["{safe_fn_lbl}"] -->|{r.relation_type}| {tn}["{safe_tn_lbl}"]')
    if len(dep_lines) == 1:
        dep_lines.append(f'  prod["{product.code}"] --> empty["Awaiting extracted relationships"]')

    if product.code == "PAY-CORE":
        c4_code = (
            "flowchart LR\n"
            '  BANKS["Partner Banks (ISO 20022)"] --> GW["Clearing Gateway"]\n'
            '  GW --> KAFKA["Kafka clearing.tx.v1"]\n'
            '  KAFKA --> SETTLE["Settlement Engine"]\n'
            '  SETTLE --> IDEM[("Idempotency Ledger (48h V4 / 72h PAY-482*)")]\n'
            '  SETTLE -.->|"DLQ"| DLQ["clearing.tx.dlq"]'
        )
        seq_code = (
            "sequenceDiagram\n"
            "  participant B as Partner Bank\n"
            "  participant G as Clearing Gateway\n"
            "  participant K as Kafka clearing.tx.v1\n"
            "  participant S as Settlement Engine\n"
            "  B->>G: POST /v2/instructions\n"
            "  G->>K: Publish event\n"
            "  G-->>B: 202 Accepted\n"
            "  K->>S: Async consume"
        )
        lin_code = (
            "flowchart LR\n"
            '  V1["V1 · 2021 Sync"] --> V2["V2 · 2022 RabbitMQ"]\n'
            '  V2 --> V3["V3 · 2023 Copy"]\n'
            '  V3 --> V4["V4 · 2025 Approved Kafka"]\n'
            '  V4 -.->|"Drift"| J482["PAY-482 · 72h"]\n'
            '  V4 -.->|"Conflict"| SP2["SP-INT-2026-02 Draft"]'
        )
        c4_refs, seq_refs, lin_refs, dep_refs = ["F-001", "F-002"], ["F-001"], ["F-002", "F-006"], ["F-001", "F-005"]
    else:
        # Fully dynamic Mermaid diagrams generated from this product's actual DB entities, edges & conflicts
        comps = [e for e in entities if e.entity_type == "component"][:6]
        apis = [e for e in entities if e.entity_type == "api"][:6]
        stores = [e for e in entities if e.entity_type == "database"][:4]
        c4_lines = ["flowchart LR", f'  P["{product.name} ({product.code})"]']
        for c in comps:
            cid = _safe_node_id(c.canonical_key)
            c4_lines.append(f'  P --> {cid}["{c.name.replace(chr(34), chr(39))}"]')
        for a in apis:
            aid = _safe_node_id(a.canonical_key)
            target = _safe_node_id(comps[0].canonical_key) if comps else "P"
            c4_lines.append(f'  {target} --> {aid}["{a.name.replace(chr(34), chr(39))}"]')
        for st in stores:
            sid = _safe_node_id(st.canonical_key)
            target = _safe_node_id(comps[0].canonical_key) if comps else "P"
            c4_lines.append(f'  {target} --> {sid}[("{st.name.replace(chr(34), chr(39))}")]')
        c4_code = "\n".join(c4_lines)

        seq_lines = ["sequenceDiagram", "  participant U as Caller / Client", f"  participant S as {product.code}"]
        if apis:
            for a in apis[:4]:
                seq_lines.append(f"  U->>S: {a.name}")
                seq_lines.append("  S-->>U: Evidence-verified response")
        else:
            seq_lines.append("  U->>S: Query / Workflow Request")
            seq_lines.append("  S-->>U: Traceable Response")
        seq_code = "\n".join(seq_lines)

        lin_lines = ["flowchart LR"]
        if edges:
            for idx, ed in enumerate(edges[:8]):
                fn = f"v_{str(ed.from_version_id)[:6]}"
                tn = f"v_{str(ed.to_version_id)[:6]}"
                lin_lines.append(f'  {tn}["{tn}"] -->|"{ed.relation_type}"| {fn}["{fn}"]')
        for idx, cf in enumerate((conflicts or [])[:4], start=1):
            sa = cf.source_a.replace('"', "'")[:32]
            sb = cf.source_b.replace('"', "'")[:32]
            lin_lines.append(f'  ca_{idx}["{sa}"] -.->|"Conflict {cf.conflict_code}"| cb_{idx}["{sb}"]')
        if len(lin_lines) == 1:
            lin_lines.append(f'  base["{product.code} Baseline"] --> cur["Current Indexed Versions"]')
        lin_code = "\n".join(lin_lines)
        c4_refs, seq_refs, lin_refs, dep_refs = [], [], [cf.conflict_code for cf in (conflicts or [])[:4]], []

    specs = [
        ("diag-c4", f"{product.code} C4 Container Architecture", "c4_container", c4_code, c4_refs),
        ("diag-seq", f"{product.code} Interaction Sequence", "sequence", seq_code, seq_refs),
        ("diag-lineage", f"{product.code} Historical Version Lineage", "lineage", lin_code, lin_refs),
        ("diag-deps", f"{product.code} Relational Dependency Graph", "dependency_graph", "\n".join(dep_lines), dep_refs),
    ]
    return [
        {
            "key": k,
            "title": t,
            "type": dt,
            "code": c,
            "findings": fcs,
            "validation_status": _validate_mermaid(c),
        }
        for k, t, dt, c, fcs in specs
    ]


def generate_dossier_for_run(db: Session, run: ResearchRun) -> Dossier:
    product = db.get(Product, run.product_id)
    if product is None:
        raise ValueError("Product not found.")

    tpl_path = get_settings().config_dir / "dossier_template.yaml"
    tpl = yaml.safe_load(tpl_path.read_text(encoding="utf-8"))

    next_ver = int(
        db.scalar(select(func.coalesce(func.max(Dossier.version_number), 0)).where(Dossier.product_id == product.id)) or 0
    ) + 1

    findings = db.scalars(select(Finding).where(Finding.run_id == run.id).order_by(Finding.finding_code)).all()
    conflicts = db.scalars(select(Conflict).where(Conflict.run_id == run.id).order_by(Conflict.conflict_code)).all()
    gaps = db.scalars(select(Gap).where(Gap.run_id == run.id).order_by(Gap.gap_code)).all()
    proposals_by_gap: dict[Any, list[ResolutionProposal]] = {
        g.id: db.scalars(select(ResolutionProposal).where(ResolutionProposal.gap_id == g.id)).all()
        for g in gaps
    }
    entities = db.scalars(select(Entity).where(Entity.product_id == product.id)).all()
    rels = db.scalars(select(EntityRelationship).where(EntityRelationship.product_id == product.id)).all()
    from app.models import DocumentProductLink as _DocLink
    from sqlalchemy import or_ as _or
    linked_sub = select(_DocLink.document_id).where(_DocLink.product_id == product.id)
    docs = db.scalars(
        select(Document).where(_or(Document.product_id == product.id, Document.id.in_(linked_sub)))
    ).all()
    doc_ids = [d.id for d in docs]
    ver_ids = (
        list(db.scalars(select(DocumentVersion.id).where(DocumentVersion.document_id.in_(doc_ids))).all())
        if doc_ids
        else []
    )
    edges = (
        db.scalars(
            select(LineageEdge).where(
                _or(
                    LineageEdge.from_version_id.in_(ver_ids),
                    LineageEdge.to_version_id.in_(ver_ids),
                )
            )
        ).all()
        if ver_ids
        else []
    )
    ev = db.scalar(
        select(QualityEvaluation).where(QualityEvaluation.run_id == run.id).order_by(desc(QualityEvaluation.evaluated_at)).limit(1)
    )
    gates = (
        db.scalars(select(QualityGateResult).where(QualityGateResult.evaluation_id == ev.id)).all()
        if ev
        else []
    )
    manifest_sources = []
    for d in docs:
        dvs = db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == d.id)).all()
        for dv in dvs:
            manifest_sources.append(
                {
                    "external_id": d.external_id,
                    "version": dv.version_label,
                    "content_hash": dv.content_hash,
                    "authority_class": dv.authority_class,
                    "extraction_status": dv.extraction_status,
                }
            )
    manifest_digest = "sha256:" + hashlib.sha256(
        json.dumps(manifest_sources, sort_keys=True).encode("utf-8")
    ).hexdigest()

    dossier = Dossier(
        run_id=run.id,
        product_id=product.id,
        version_number=next_ver,
        title=f"{product.code} Technical Architecture Dossier v{next_ver}",
        status="draft",
        is_mock_data=run.is_mock_data,
        evidence_manifest={
            "run_code": run.run_code,
            "source_mode": "mock" if run.is_mock_data else "live",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "manifest_hash": manifest_digest,
            "weighted_score": float(ev.weighted_score) if ev else None,
            "gates_passed": ev.gates_passed if ev else False,
            "sources_count": len(manifest_sources),
            "sources": manifest_sources,
        },
    )
    db.add(dossier)
    db.flush()

    for sec in tpl["sections"]:
        md, cited = _build_section_content(
            sec["number"],
            sec["title"],
            product=product,
            run=run,
            findings=findings,
            conflicts=conflicts,
            gaps=gaps,
            proposals_by_gap=proposals_by_gap,
            entities=entities,
            rels=rels,
            edges=edges,
            ev=ev,
            gates=gates,
        )
        db.add(
            DossierSection(
                dossier_id=dossier.id,
                section_number=sec["number"],
                title=sec["title"],
                content_markdown=md,
                cited_finding_codes=cited,
                regeneration_count=0,
            )
        )

    for diag in _generate_diagrams(product, entities, rels, edges, conflicts=conflicts):
        db.add(
            Diagram(
                dossier_id=dossier.id,
                diagram_key=diag["key"],
                title=diag["title"],
                diagram_type=diag["type"],
                engine="mermaid",
                source_code=diag["code"],
                source_finding_codes=diag["findings"],
                validation_status=diag["validation_status"],
            )
        )

    db.commit()
    db.refresh(dossier)
    return dossier


def regenerate_single_section(db: Session, dossier: Dossier, section_number: int) -> DossierSection:
    sec = db.scalar(
        select(DossierSection).where(
            DossierSection.dossier_id == dossier.id,
            DossierSection.section_number == section_number,
        )
    )
    if sec is None:
        raise ValueError(f"Section {section_number} not found.")
    run = db.get(ResearchRun, dossier.run_id)
    product = db.get(Product, dossier.product_id)
    findings = db.scalars(select(Finding).where(Finding.run_id == dossier.run_id)).all()
    conflicts = db.scalars(select(Conflict).where(Conflict.run_id == dossier.run_id)).all()
    gaps = db.scalars(select(Gap).where(Gap.run_id == dossier.run_id)).all()
    proposals_by_gap = {
        g.id: db.scalars(select(ResolutionProposal).where(ResolutionProposal.gap_id == g.id)).all()
        for g in gaps
    }
    entities = db.scalars(select(Entity).where(Entity.product_id == dossier.product_id)).all()
    rels = db.scalars(select(EntityRelationship).where(EntityRelationship.product_id == dossier.product_id)).all()
    edges = db.scalars(select(LineageEdge)).all()
    ev = db.scalar(
        select(QualityEvaluation).where(QualityEvaluation.run_id == dossier.run_id).order_by(desc(QualityEvaluation.evaluated_at)).limit(1)
    )
    gates = (
        db.scalars(select(QualityGateResult).where(QualityGateResult.evaluation_id == ev.id)).all()
        if ev
        else []
    )
    md, cited = _build_section_content(
        sec.section_number,
        sec.title,
        product=product,
        run=run,
        findings=findings,
        conflicts=conflicts,
        gaps=gaps,
        proposals_by_gap=proposals_by_gap,
        entities=entities,
        rels=rels,
        edges=edges,
        ev=ev,
        gates=gates,
    )
    sec.content_markdown = md + f"\n\n*(Regenerated at {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')})*"
    sec.cited_finding_codes = cited
    sec.regeneration_count += 1
    db.commit()
    db.refresh(sec)
    return sec


def render_export_artifact(db: Session, dossier: Dossier, fmt: str) -> ExportArtifact:
    sections = db.scalars(
        select(DossierSection)
        .where(DossierSection.dossier_id == dossier.id)
        .order_by(DossierSection.section_number)
    ).all()
    diagrams = db.scalars(select(Diagram).where(Diagram.dossier_id == dossier.id)).all()
    manifest = dossier.evidence_manifest or {}

    if fmt == "markdown":
        parts = [
            f"# {dossier.title}",
            "",
            f"- **Platform:** APILA — Autonomous Product Intelligence & Living Architecture",
            f"- **Run ID:** `{manifest.get('run_code')}` | **Source Mode:** `{manifest.get('source_mode', 'mock').upper()}`",
            f"- **Manifest Hash:** `{manifest.get('manifest_hash')}`",
            f"- **Quality Score:** {manifest.get('weighted_score')} | **Gates Passed:** {manifest.get('gates_passed')}",
            "",
        ]
        for s in sections:
            parts.extend([f"## {s.section_number:02d}. {s.title}", "", s.content_markdown, ""])
        if diagrams:
            parts.append("## Diagrams (Mermaid Source)")
            for d in diagrams:
                parts.extend([f"### {d.title}", "", "```mermaid", d.source_code, "```", ""])
        raw = "\n".join(parts).encode("utf-8")
        ext = "md"

    elif fmt == "diagram_bundle":
        bundle = {
            "dossier_id": str(dossier.id),
            "title": dossier.title,
            "manifest_hash": manifest.get("manifest_hash"),
            "diagrams": [
                {
                    "key": d.diagram_key,
                    "title": d.title,
                    "type": d.diagram_type,
                    "engine": d.engine,
                    "validation_status": d.validation_status,
                    "source_finding_codes": d.source_finding_codes,
                    "source_code": d.source_code,
                }
                for d in diagrams
            ],
        }
        raw = json.dumps(bundle, indent=2).encode("utf-8")
        ext = "json"

    elif fmt == "html":
        sec_html = "\n".join(
            f"<section><h2>{s.section_number:02d}. {html.escape(s.title)}</h2>"
            f"<pre style='white-space:pre-wrap;font-family:Inter,sans-serif;line-height:1.6'>{html.escape(s.content_markdown)}</pre></section>"
            for s in sections
        )
        diag_html = "\n".join(
            f"<section><h3>{html.escape(d.title)} ({html.escape(d.validation_status)})</h3>"
            f"<pre style='background:#0d1322;padding:12px;border-radius:8px;overflow:auto'>{html.escape(d.source_code)}</pre></section>"
            for d in diagrams
        )
        doc_html = (
            "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            f"<title>{html.escape(dossier.title)}</title>"
            "<style>body{background:#070b14;color:#f1f5f9;font-family:Inter,sans-serif;max-width:960px;margin:0 auto;padding:32px}"
            "h1,h2,h3{color:#93c5fd}section{border-bottom:1px solid #1e2942;padding:16px 0}</style></head><body>"
            f"<h1>{html.escape(dossier.title)}</h1>"
            f"<p>APILA · Run {html.escape(str(manifest.get('run_code')))} · Mode: {html.escape(str(manifest.get('source_mode')))} · Manifest: <code>{html.escape(str(manifest.get('manifest_hash')))}</code></p>"
            f"{sec_html}<h2>Mermaid Diagrams</h2>{diag_html}</body></html>"
        )
        raw = doc_html.encode("utf-8")
        ext = "html"

    elif fmt == "docx":
        docx = DocxDocument()
        docx.add_heading(dossier.title, level=0)
        docx.add_paragraph(
            f"APILA — Autonomous Product Intelligence & Living Architecture\n"
            f"Run: {manifest.get('run_code')} | Mode: {manifest.get('source_mode')} | "
            f"Quality Score: {manifest.get('weighted_score')} | Gates Passed: {manifest.get('gates_passed')}\n"
            f"Manifest: {manifest.get('manifest_hash')}"
        )
        for s in sections:
            docx.add_heading(f"{s.section_number:02d}. {s.title}", level=1)
            docx.add_paragraph(s.content_markdown)
        docx.add_heading("Mermaid Diagram Sources", level=1)
        for d in diagrams:
            docx.add_heading(d.title, level=2)
            docx.add_paragraph(d.source_code)
        buf = BytesIO()
        docx.save(buf)
        raw = buf.getvalue()
        ext = "docx"

    elif fmt == "pdf":
        buf = BytesIO()
        pdf = SimpleDocTemplate(buf, pagesize=letter, title=dossier.title)
        styles = getSampleStyleSheet()
        story = [
            Paragraph(html.escape(dossier.title), styles["Title"]),
            Paragraph(
                html.escape(
                    f"APILA — Run {manifest.get('run_code')} | Mode: {manifest.get('source_mode')} | "
                    f"Score: {manifest.get('weighted_score')} | Gates Passed: {manifest.get('gates_passed')}"
                ),
                styles["Normal"],
            ),
            Spacer(1, 14),
        ]
        for s in sections:
            story.append(Paragraph(html.escape(f"{s.section_number:02d}. {s.title}"), styles["Heading2"]))
            safe_txt = html.escape(s.content_markdown).replace("\n", "<br/>")
            story.append(Paragraph(safe_txt, styles["Normal"]))
            story.append(Spacer(1, 8))
        pdf.build(story)
        raw = buf.getvalue()
        ext = "pdf"
    else:
        raise ValueError(f"Unsupported export format: {fmt}")

    _ctypes = {
        "md": "text/markdown; charset=utf-8",
        "html": "text/html; charset=utf-8",
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
    store = get_artifact_store()
    obj_key = f"exports/{dossier.id}/dossier-v{dossier.version_number}.{ext}"
    obj_key, digest = store.put_bytes(obj_key, raw, content_type=_ctypes.get(fmt, "application/octet-stream"))

    artifact = ExportArtifact(
        dossier_id=dossier.id,
        format=fmt,
        object_key=obj_key,
        content_hash=digest,
        byte_size=len(raw),
    )
    db.add(artifact)
    db.commit()
    db.refresh(artifact)
    return artifact
