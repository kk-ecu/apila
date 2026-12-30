from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Document,
    DocumentChunk,
    DocumentVersion,
    Entity,
    EntityRelationship,
    Product,
)

# Canonical pattern catalog for deterministic baseline graph extraction
_ENTITY_PATTERNS: list[tuple[str, str, str, str]] = [
    ("component", "clearing-gateway", "Clearing Gateway", r"clearing gateway|clearing api"),
    ("component", "settlement-engine", "Settlement Engine", r"settlement engine|settlement"),
    ("component", "iso-relay", "ISO-Relay (fka SwiftBridge)", r"iso-relay|swiftbridge"),
    ("component", "signing-hsm", "Signing HSM Adapter", r"hsm"),
    ("database", "idempotency-ledger", "Idempotency Ledger", r"idempotency"),
    ("database", "kafka-clearing-tx", "Kafka clearing.tx.v1", r"clearing\.tx\.v1"),
    ("database", "kafka-clearing-dlq", "Kafka clearing.tx.dlq", r"clearing\.tx\.dlq"),
    ("database", "legacy-rabbitmq", "RabbitMQ clearing.inbound (Retired)", r"rabbitmq|clearing\.inbound"),
    ("api", "post-v2-instructions", "POST /v2/instructions", r"/v2/instructions"),
    ("api", "post-v2-settle-sync", "POST /v2/settle/sync", r"/v2/settle/sync"),
    ("api", "get-v2-settlements", "GET /v2/settlements/{tracking_id}", r"/v2/settlements"),
    ("requirement", "nfr-04", "NFR-04 Reconciliation SLA", r"nfr-04"),
    ("adr", "adr-014", "ADR-014 Kafka Migration", r"adr-014"),
    ("jira_epic", "pay-482", "PAY-482 (72h DLQ Hotfix)", r"pay-482"),
    ("jira_epic", "pay-519", "PAY-519 (Sync Deprecation Proposal)", r"pay-519"),
]

_DEFAULT_EDGES: list[tuple[str, str, str, str, str, str]] = [
    ("component", "clearing-gateway", "api", "post-v2-instructions", "exposes", "PAYARCH-4120"),
    ("component", "clearing-gateway", "api", "post-v2-settle-sync", "exposes", "OAS-PAY-2.4"),
    ("component", "clearing-gateway", "database", "kafka-clearing-tx", "publishes_to", "PAYARCH-4120"),
    ("component", "settlement-engine", "database", "kafka-clearing-tx", "consumes_from", "PAYARCH-4120"),
    ("component", "settlement-engine", "database", "idempotency-ledger", "depends_on", "PAYARCH-4120"),
    ("component", "settlement-engine", "database", "kafka-clearing-dlq", "routes_retries_to", "PAY-482"),
    ("adr", "adr-014", "database", "kafka-clearing-tx", "approves", "PAYARCH-4120"),
    ("adr", "adr-014", "database", "legacy-rabbitmq", "supersedes", "PAYARCH-4120"),
    ("jira_epic", "pay-482", "database", "idempotency-ledger", "modifies_undocumented", "PAY-482"),
    ("jira_epic", "pay-519", "api", "post-v2-settle-sync", "proposes_deprecation", "PAY-519"),
    ("requirement", "nfr-04", "component", "settlement-engine", "governs", "PAYARCH-4120"),
]


def _upsert_entity(
    db: Session,
    product_id,
    etype: str,
    key: str,
    name: str,
    source_ext_id: str,
) -> tuple[Entity, bool]:
    existing = db.scalar(
        select(Entity).where(
            Entity.product_id == product_id,
            Entity.entity_type == etype,
            Entity.canonical_key == key,
        )
    )
    if existing:
        sources = set((existing.attributes or {}).get("sources", []))
        sources.add(source_ext_id)
        existing.attributes = {**(existing.attributes or {}), "sources": sorted(sources)}
        return existing, False
    ent = Entity(
        product_id=product_id,
        entity_type=etype,
        canonical_key=key,
        name=name,
        attributes={"sources": [source_ext_id]},
    )
    db.add(ent)
    db.flush()
    return ent, True


def build_knowledge_graph(db: Session, product_code: str = "PAY-CORE") -> dict[str, int]:
    product = db.scalar(select(Product).where(Product.code == product_code.upper()))
    if product is None:
        return {"entities_created": 0, "relationships_created": 0}

    from app.models import DocumentProductLink
    from sqlalchemy import or_
    linked_sub = select(DocumentProductLink.document_id).where(DocumentProductLink.product_id == product.id)
    docs = db.scalars(
        select(Document).where(or_(Document.product_id == product.id, Document.id.in_(linked_sub)))
    ).all()
    entities_map: dict[tuple[str, str], Entity] = {}
    ext_to_ver_id: dict[str, object] = {}
    entities_created = 0
    rels_created = 0

    for doc in docs:
        # Ensure restricted metadata-only doc creates its component placeholder without reading restricted text
        if doc.external_id == "SP-SEC-HSM-09":
            ent, created = _upsert_entity(
                db, product.id, "component", "signing-hsm", "Signing HSM Adapter (Restricted Doc)", doc.external_id
            )
            entities_map[("component", "signing-hsm")] = ent
            if created:
                entities_created += 1
            continue

        vers = db.scalars(
            select(DocumentVersion)
            .where(DocumentVersion.document_id == doc.id, DocumentVersion.extraction_status == "extracted")
            .order_by(DocumentVersion.revision_number.desc().nulls_last())
        ).all()
        if not vers:
            continue
        ext_to_ver_id[doc.external_id] = vers[0].id

        chunks = db.scalars(
            select(DocumentChunk).where(DocumentChunk.document_version_id == vers[0].id)
        ).all()
        combined = f"{doc.canonical_title} {doc.external_id} " + " ".join(
            f"{c.section_path or ''} {c.content}" for c in chunks
        )
        low = combined.lower()
        doc_entities: list[Entity] = []
        if product.code == "PAY-CORE":
            for etype, key, name, pattern in _ENTITY_PATTERNS:
                if re.search(pattern, low):
                    ent, created = _upsert_entity(db, product.id, etype, key, name, doc.external_id)
                    entities_map[(etype, key)] = ent
                    doc_entities.append(ent)
                    if created:
                        entities_created += 1

        # Generic product-agnostic entity extraction (works for ANY pilot or 30-year legacy product)
        from app.models import Component as _Component
        for comp in db.scalars(select(_Component).where(_Component.product_id == product.id)).all():
            if comp.name and comp.name.lower() in low:
                ckey = re.sub(r"[^a-z0-9]+", "-", comp.name.lower()).strip("-")[:48] or str(comp.id)[:8]
                ent, created = _upsert_entity(db, product.id, "component", ckey, comp.name, doc.external_id)
                entities_map[("component", ckey)] = ent
                doc_entities.append(ent)
                if created:
                    entities_created += 1

        for m in re.finditer(r"\b(GET|POST|PUT|PATCH|DELETE)\s+(/[A-Za-z0-9_./{}-]{2,60})", combined):
            api_name = f"{m.group(1)} {m.group(2)}"
            key = re.sub(r"[^a-z0-9]+", "-", api_name.lower()).strip("-")[:48]
            ent, created = _upsert_entity(db, product.id, "api", key, api_name, doc.external_id)
            entities_map[("api", key)] = ent
            doc_entities.append(ent)
            if created:
                entities_created += 1

        for m in re.finditer(r"\b(ADR-\d{1,5})\b", combined, re.IGNORECASE):
            adr_id = m.group(1).upper()
            key = adr_id.lower()
            ent, created = _upsert_entity(db, product.id, "adr", key, adr_id, doc.external_id)
            entities_map[("adr", key)] = ent
            doc_entities.append(ent)
            if created:
                entities_created += 1

        for m in re.finditer(r"\b((?:NFR|FR|REQ)-\d{1,5})\b", combined, re.IGNORECASE):
            req_id = m.group(1).upper()
            key = req_id.lower()
            ent, created = _upsert_entity(db, product.id, "requirement", key, req_id, doc.external_id)
            entities_map[("requirement", key)] = ent
            doc_entities.append(ent)
            if created:
                entities_created += 1

        for m in re.finditer(r"\b([A-Z]{2,8}-\d{1,6})\b", combined):
            tkey = m.group(1)
            if tkey.startswith(("ADR-", "NFR-", "FR-", "REQ-", "SHA-", "ISO-", "UTF-", "TLS-", "RFC-", "HTTP-", "PAYARCH-", "SP-")):
                continue
            key = tkey.lower()
            ent, created = _upsert_entity(db, product.id, "jira_epic", key, tkey, doc.external_id)
            entities_map[("jira_epic", key)] = ent
            doc_entities.append(ent)
            if created:
                entities_created += 1

        for m in re.finditer(r"\b([a-z][a-z0-9_-]*\.[a-z][a-z0-9_-]*\.v\d+)\b", low):
            topic = m.group(1)
            key = re.sub(r"[^a-z0-9]+", "-", topic)[:48]
            ent, created = _upsert_entity(db, product.id, "database", key, f"Topic {topic}", doc.external_id)
            entities_map[("database", key)] = ent
            doc_entities.append(ent)
            if created:
                entities_created += 1

        # Build co-occurrence relationships within each document for non-PAY-CORE products
        if product.code != "PAY-CORE" and len(doc_entities) >= 2:
            seen_ids = {}
            for e in doc_entities:
                seen_ids[e.id] = e
            unique_doc_ents = list(seen_ids.values())[:10]
            anchor = next((e for e in unique_doc_ents if e.entity_type == "component"), unique_doc_ents[0])
            for other in unique_doc_ents:
                if other.id == anchor.id:
                    continue
                rel = (
                    "exposes" if other.entity_type == "api"
                    else "governed_by" if other.entity_type in ("adr", "requirement")
                    else "references" if other.entity_type == "jira_epic"
                    else "uses_stream" if other.entity_type == "database"
                    else "related_to"
                )
                exists = db.scalar(
                    select(EntityRelationship.id).where(
                        EntityRelationship.from_entity_id == anchor.id,
                        EntityRelationship.to_entity_id == other.id,
                        EntityRelationship.relation_type == rel,
                    )
                )
                if exists is None:
                    db.add(
                        EntityRelationship(
                            product_id=product.id,
                            from_entity_id=anchor.id,
                            to_entity_id=other.id,
                            relation_type=rel,
                            source_version_id=vers[0].id,
                            confidence=0.82,
                        )
                    )
                    rels_created += 1

    if product.code == "PAY-CORE":
        for ft, fk, tt, tk, rel, src_ext in _DEFAULT_EDGES:
            from_ent = entities_map.get((ft, fk))
            to_ent = entities_map.get((tt, tk))
            if not from_ent or not to_ent:
                continue
            exists = db.scalar(
                select(EntityRelationship.id).where(
                    EntityRelationship.from_entity_id == from_ent.id,
                    EntityRelationship.to_entity_id == to_ent.id,
                    EntityRelationship.relation_type == rel,
                )
            )
            if exists is None:
                db.add(
                    EntityRelationship(
                        product_id=product.id,
                        from_entity_id=from_ent.id,
                        to_entity_id=to_ent.id,
                        relation_type=rel,
                        source_version_id=ext_to_ver_id.get(src_ext),
                        confidence=0.92,
                    )
                )
                rels_created += 1

    db.commit()
    return {"entities_created": entities_created, "relationships_created": rels_created}
