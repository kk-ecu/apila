from __future__ import annotations

import hashlib
import math
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

import httpx

from app.core.cache import cache_get_json, cache_invalidate_namespace, cache_set_json, make_cache_key
from app.core.config import get_settings
from app.core.secrets import resolve_secret
from app.models import Document, DocumentChunk, DocumentVersion, Product
from app.modules.connectors.adapters.storage import get_artifact_store

_TOKEN_RE = re.compile(r"[a-z0-9_./-]{2,}")
_SECTION_RE = re.compile(r"(\d+\.\d+\s+[A-Z][A-Za-z0-9\s-]{2,36}:)")


def _hash_embed(text: str, size: int) -> list[float]:
    vec = [0.0] * size
    tokens = _TOKEN_RE.findall(text.lower())
    if not tokens:
        return vec
    features = list(tokens) + [f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)]
    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        val = int.from_bytes(digest, "big")
        idx = val % size
        sign = 1.0 if ((val >> 32) & 1) == 0 else -1.0
        vec[idx] += sign
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def _align_embedding_dim(vec: list[float], size: int, model: str, strategy: str) -> list[float]:
    if len(vec) == size:
        return vec
    if strategy == "pad_normalize" and len(vec) < size:
        padded = list(vec) + [0.0] * (size - len(vec))
        norm = math.sqrt(sum(v * v for v in padded)) or 1.0
        return [v / norm for v in padded]
    raise ValueError(
        f"Embedding dimension mismatch: expected {size}, received {len(vec)} from model '{model}'. "
        "Set EMBEDDING_DIM_STRATEGY=pad_normalize for smaller Ollama models (e.g., nomic-embed-text 768d, bge-m3 1024d)."
    )


def _gateway_embed(
    text: str,
    size: int,
    *,
    base_url: str,
    model: str,
    api_key: str | None = None,
    dim_strategy: str = "strict",
    transport: httpx.BaseTransport | None = None,
) -> list[float]:
    if not base_url:
        raise ValueError("EMBEDDING_BASE_URL must be configured when EMBEDDING_PROVIDER=openai_compatible.")
    url = f"{base_url.rstrip('/')}/embeddings"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    with httpx.Client(transport=transport, timeout=20.0) as client:
        resp = client.post(url, headers=headers, json={"model": model, "input": text})
    if resp.status_code != 200:
        raise RuntimeError(f"Embedding gateway returned HTTP {resp.status_code}.")
    data = resp.json().get("data", [])
    if not data or not isinstance(data[0].get("embedding"), list):
        raise RuntimeError("Embedding gateway response missing data[0].embedding.")
    vec = [float(x) for x in data[0]["embedding"]]
    return _align_embedding_dim(vec, size, model, dim_strategy)


def embed_text(
    text: str,
    dim: int | None = None,
    *,
    use_cache: bool = True,
    transport: httpx.BaseTransport | None = None,
) -> list[float]:
    """Compute vector embedding via configured provider (hash or openai_compatible) with Redis cache."""
    settings = get_settings()
    size = dim or settings.embedding_dim
    provider = settings.embedding_provider
    cache_key = ""
    if use_cache and settings.embedding_cache_ttl_seconds > 0 and len(text) <= 2048:
        cache_key = make_cache_key("embed", provider, settings.embedding_model, size, text)
        cached = cache_get_json("embed", cache_key)
        if isinstance(cached, list) and len(cached) == size:
            return cached

    if provider == "openai_compatible":
        api_key = (
            resolve_secret(settings.embedding_api_key_ref)
            if settings.embedding_api_key_ref
            else (settings.llm_api_key or None)
        )
        vec = _gateway_embed(
            text,
            size,
            base_url=settings.embedding_base_url or settings.llm_base_url,
            model=settings.embedding_model,
            api_key=api_key,
            dim_strategy=settings.embedding_dim_strategy,
            transport=transport,
        )
    else:
        vec = _hash_embed(text, size)

    if cache_key:
        cache_set_json("embed", cache_key, vec, settings.embedding_cache_ttl_seconds)
    return vec


def chunk_document_text(
    text: str,
    default_section: str = "Document Body",
    max_chars: int | None = None,
    overlap_chars: int | None = None,
) -> list[dict[str, Any]]:
    """Split normalised text into section-anchored overlapping chunks (configurable size)."""
    settings = get_settings()
    limit = max_chars if max_chars is not None else settings.index_chunk_max_chars
    overlap = overlap_chars if overlap_chars is not None else settings.index_chunk_overlap_chars

    clean = " ".join(text.split())
    if not clean:
        return []

    parts = _SECTION_RE.split(clean)
    segments: list[tuple[str, str]] = []
    cur_section = default_section
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if _SECTION_RE.fullmatch(p):
            cur_section = p.rstrip(":")
        else:
            segments.append((cur_section, p))

    if not segments:
        segments = [(default_section, clean)]

    chunks: list[dict[str, Any]] = []
    idx = 0
    for sec, body in segments:
        words = body.split()
        buf: list[str] = []
        buf_len = 0
        for w in words:
            if buf and buf_len + len(w) + 1 > limit:
                content = " ".join(buf)
                chunks.append(
                    {
                        "chunk_index": idx,
                        "section_path": sec,
                        "anchor_ref": f"sec-{re.sub(r'[^a-z0-9]+', '-', sec.lower()).strip('-')}-{idx}",
                        "content": content,
                        "token_count": len(buf),
                    }
                )
                idx += 1
                # Carry trailing overlap words so cross-boundary facts stay intact
                if overlap > 0:
                    tail: list[str] = []
                    tail_len = 0
                    for prev_w in reversed(buf):
                        if tail_len + len(prev_w) + 1 > overlap:
                            break
                        tail.insert(0, prev_w)
                        tail_len += len(prev_w) + 1
                    buf = tail + [w]
                    buf_len = sum(len(x) + 1 for x in buf)
                else:
                    buf = [w]
                    buf_len = len(w)
            else:
                buf.append(w)
                buf_len += len(w) + 1
        if buf:
            content = " ".join(buf)
            chunks.append(
                {
                    "chunk_index": idx,
                    "section_path": sec,
                    "anchor_ref": f"sec-{re.sub(r'[^a-z0-9]+', '-', sec.lower()).strip('-')}-{idx}",
                    "content": content,
                    "token_count": len(buf),
                }
            )
            idx += 1
    return chunks


def index_product_versions(
    db: Session,
    product_code: str = "PAY-CORE",
    *,
    batch_docs: int | None = None,
) -> dict[str, int]:
    """Read extracted raw snapshots, chunk with overlap, embed, and store in batched commits."""
    settings = get_settings()
    batch_size = max(1, batch_docs or settings.index_batch_docs)
    product = db.scalar(select(Product).where(Product.code == product_code.upper()))
    if product is None:
        return {"versions_scanned": 0, "chunks_created": 0, "skipped_failed": 0, "batches_committed": 0}

    store = get_artifact_store()
    from app.models import DocumentProductLink
    from sqlalchemy import or_
    linked_sub = select(DocumentProductLink.document_id).where(DocumentProductLink.product_id == product.id)
    docs = db.scalars(
        select(Document).where(or_(Document.product_id == product.id, Document.id.in_(linked_sub)))
    ).all()

    versions_scanned = 0
    chunks_created = 0
    skipped_failed = 0
    batches_committed = 0
    docs_in_batch = 0

    for doc in docs:
        versions = db.scalars(
            select(DocumentVersion).where(DocumentVersion.document_id == doc.id)
        ).all()
        doc_dirty = False
        for ver in versions:
            versions_scanned += 1
            if ver.extraction_status != "extracted" or not ver.raw_object_key:
                skipped_failed += 1
                continue
            existing = db.scalar(
                select(DocumentChunk.id).where(DocumentChunk.document_version_id == ver.id).limit(1)
            )
            if existing is not None:
                continue
            if not store.exists(ver.raw_object_key):
                skipped_failed += 1
                continue
            raw_text = store.get_text(ver.raw_object_key)
            chunks = chunk_document_text(
                raw_text,
                default_section=f"{doc.external_id} ({ver.version_label})",
            )
            for ch in chunks:
                db.add(
                    DocumentChunk(
                        document_version_id=ver.id,
                        chunk_index=ch["chunk_index"],
                        section_path=ch["section_path"],
                        anchor_ref=ch["anchor_ref"],
                        content=ch["content"],
                        token_count=ch["token_count"],
                        embedding=embed_text(
                            f"{doc.canonical_title} {ch['section_path']} {ch['content']}",
                            use_cache=False,
                        ),
                    )
                )
                chunks_created += 1
                doc_dirty = True

        if doc_dirty:
            docs_in_batch += 1
            if docs_in_batch >= batch_size:
                db.commit()
                batches_committed += 1
                docs_in_batch = 0

    if docs_in_batch > 0 or batches_committed == 0:
        db.commit()
        if docs_in_batch > 0:
            batches_committed += 1

    if chunks_created > 0:
        cache_invalidate_namespace("search")
        cache_invalidate_namespace("dashboard")

    return {
        "versions_scanned": versions_scanned,
        "chunks_created": chunks_created,
        "skipped_failed": skipped_failed,
        "batches_committed": batches_committed,
    }
