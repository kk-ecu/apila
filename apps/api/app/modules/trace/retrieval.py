from __future__ import annotations

import re
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import AuthUser
from app.modules.trace.indexing import embed_text

_AUTHORITY_WEIGHT = {
    "current_approved": 1.35,
    "implemented_undocumented": 1.10,
    "unresolved_contradiction": 1.15,
    "proposed_change": 0.90,
    "historical": 0.55,
    "unresolved": 0.80,
}

_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "not", "but", "what", "when", "where", "who", "how",
    "why", "can", "will", "should", "into", "about", "over", "under", "does",
})


def _build_or_tsquery(query: str) -> str:
    """Safely convert free text into a Postgres OR tsquery (alphanumeric tokens only)."""
    tokens = [
        t for t in re.findall(r"[A-Za-z0-9]{2,}", query.lower())
        if t not in _STOPWORDS
    ]
    # Deduplicate preserving order; cap at 12 tokens to bound tsquery cost
    seen: list[str] = []
    for tok in tokens:
        if tok not in seen:
            seen.append(tok)
        if len(seen) >= 12:
            break
    return " | ".join(seen)


def hybrid_search(
    db: Session,
    *,
    query: str,
    user: AuthUser,
    product_code: str | None = None,
    include_historical: bool = True,
    include_drafts: bool = True,
    era_label: str | None = None,
    from_year: int | None = None,
    to_year: int | None = None,
    limit: int = 8,
) -> list[dict[str, Any]]:
    """5-step ACL-aware, shared-doc-aware & era/version-aware hybrid retrieval using pgvector + FTS + RRF."""
    is_admin = "PLATFORM_ADMIN" in user.roles
    user_acls = list(user.acl_groups or [])

    q_vec = embed_text(query)
    vec_literal = "[" + ",".join(f"{x:.6f}" for x in q_vec) + "]"
    q_or = _build_or_tsquery(query)

    filters = ["dv.extraction_status = 'extracted'"]
    params: dict[str, Any] = {
        "q": query,
        "q_or": q_or,
        "vec": vec_literal,
        "k": max(limit * 3, 20),
        "user_acls": user_acls,
    }

    if not is_admin:
        # Strict SQL-level ACL filter executed BEFORE vector/FTS scoring
        filters.append("(cardinality(d.acl_principals) = 0 OR d.acl_principals && CAST(:user_acls AS text[]))")

    if product_code:
        # Include both primary-owned docs AND cross-product shared docs via document_product_links
        filters.append(
            """(p.code = :pcode OR EXISTS (
                SELECT 1 FROM document_product_links dpl
                JOIN products lp ON lp.id = dpl.product_id
                WHERE dpl.document_id = d.id AND lp.code = :pcode
            ))"""
        )
        params["pcode"] = product_code.upper()

    if not include_historical:
        filters.append("dv.authority_class <> 'historical'")

    if not include_drafts:
        filters.append("dv.approval_status <> 'draft'")

    if era_label:
        filters.append("(dv.era_label = :era_label OR dv.metadata->>'era_label' = :era_label)")
        params["era_label"] = era_label

    if from_year is not None:
        filters.append("COALESCE(NULLIF(dv.metadata->>'year', '')::int, 9999) >= :from_year")
        params["from_year"] = int(from_year)

    if to_year is not None:
        filters.append("COALESCE(NULLIF(dv.metadata->>'year', '')::int, 0) <= :to_year")
        params["to_year"] = int(to_year)

    where_sql = " AND ".join(filters)

    # 1. Full-text search candidates (AND-match boosted + safe OR-match recall)
    fts_expr = (
        "(ts_rank_cd(c.search_tsv, plainto_tsquery('english', :q)) * 2.0"
        " + ts_rank_cd(c.search_tsv, to_tsquery('english', :q_or)))"
        if q_or
        else "ts_rank_cd(c.search_tsv, plainto_tsquery('english', :q))"
    )
    fts_sql = text(
        f"""
        SELECT c.id AS chunk_id, d.id AS doc_id, d.external_id, d.source_type,
               d.canonical_title, d.canonical_url, d.is_mock, d.acl_principals,
               dv.id AS version_id, dv.version_label, dv.approval_status,
               dv.authority_class, dv.authority_rationale, dv.content_hash,
               COALESCE(dv.era_label, dv.metadata->>'era_label') AS era_label,
               c.section_path, c.anchor_ref, c.content,
               {fts_expr} AS fts_score
        FROM document_chunks c
        JOIN document_versions dv ON dv.id = c.document_version_id
        JOIN documents d ON d.id = dv.document_id
        LEFT JOIN products p ON p.id = d.product_id
        WHERE {where_sql}
        ORDER BY fts_score DESC, dv.extracted_at DESC
        LIMIT :k
        """
    )

    # 2. pgvector cosine search candidates
    vec_sql = text(
        f"""
        SELECT c.id AS chunk_id, d.id AS doc_id, d.external_id, d.source_type,
               d.canonical_title, d.canonical_url, d.is_mock, d.acl_principals,
               dv.id AS version_id, dv.version_label, dv.approval_status,
               dv.authority_class, dv.authority_rationale, dv.content_hash,
               COALESCE(dv.era_label, dv.metadata->>'era_label') AS era_label,
               c.section_path, c.anchor_ref, c.content,
               (1 - (c.embedding <=> CAST(:vec AS vector))) AS vec_score
        FROM document_chunks c
        JOIN document_versions dv ON dv.id = c.document_version_id
        JOIN documents d ON d.id = dv.document_id
        LEFT JOIN products p ON p.id = d.product_id
        WHERE {where_sql} AND c.embedding IS NOT NULL
        ORDER BY c.embedding <=> CAST(:vec AS vector) ASC
        LIMIT :k
        """
    )

    fts_rows = db.execute(fts_sql, params).mappings().all()
    vec_rows = db.execute(vec_sql, params).mappings().all()

    rrf_k = 60.0
    combined: dict[str, dict[str, Any]] = {}

    for rank, row in enumerate(fts_rows):
        cid = str(row["chunk_id"])
        rec = combined.setdefault(cid, {**dict(row), "rrf_score": 0.0, "fts_score": 0.0, "vec_score": 0.0})
        rec["fts_score"] = float(row["fts_score"] or 0.0)
        if rec["fts_score"] > 0:
            # Boost genuine lexical matches so relevant historical/draft docs aren't buried by unrelated approved docs
            rec["rrf_score"] += (1.5 / (rrf_k + rank + 1))

    for rank, row in enumerate(vec_rows):
        cid = str(row["chunk_id"])
        rec = combined.setdefault(cid, {**dict(row), "rrf_score": 0.0, "fts_score": 0.0, "vec_score": 0.0})
        rec["vec_score"] = float(row["vec_score"] or 0.0)
        rec["rrf_score"] += 1.0 / (rrf_k + rank + 1)

    results = []
    for rec in combined.values():
        auth_w = _AUTHORITY_WEIGHT.get(rec["authority_class"], 0.8)
        # Keep authority ranking strong on ties while preventing irrelevant approved docs from drowning lexical matches
        auth_factor = auth_w if rec["fts_score"] > 0 else min(auth_w, 1.0)
        final_score = (rec["rrf_score"] + max(rec["vec_score"], 0.0) * 0.015) * auth_factor
        results.append(
            {
                "chunk_id": str(rec["chunk_id"]),
                "document_id": str(rec["doc_id"]),
                "external_id": rec["external_id"],
                "source_type": rec["source_type"],
                "title": rec["canonical_title"],
                "url": rec["canonical_url"],
                "is_mock": bool(rec["is_mock"]),
                "version_id": str(rec["version_id"]),
                "version_label": rec["version_label"],
                "approval_status": rec["approval_status"],
                "authority_class": rec["authority_class"],
                "authority_rationale": rec["authority_rationale"],
                "era_label": rec.get("era_label"),
                "content_hash": rec["content_hash"],
                "section_path": rec["section_path"],
                "anchor_ref": rec["anchor_ref"],
                "content": rec["content"],
                "fts_score": round(rec["fts_score"], 4),
                "vec_score": round(rec["vec_score"], 4),
                "score": round(final_score, 5),
            }
        )

    results.sort(key=lambda r: r["score"], reverse=True)
    return results[:limit]
