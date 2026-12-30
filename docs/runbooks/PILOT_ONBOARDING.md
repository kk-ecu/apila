# APILA — Release 1 Pilot Product Onboarding Guide

**Objective:** Move **one real department product** (per Blueprint Section 15) from `mock` adapters to live Confluence, Jira, and SharePoint integrations under governed publishing.

---

## Step 1 — Pre-Onboarding Confirmations

1. **Pilot Product:** Confirm product code, owner, and authoritative Confluence space (e.g., `PAYARCH`) plus isolated draft space (`APILA-DRAFTS`).
2. **Identity & ACL Mapping:** Confirm IdP group claim names map cleanly to Atlassian and SharePoint `acl_principals`.
3. **LLM Gateway & Embeddings:** Confirm enterprise zero-data-retention endpoint and embedding model dimension (default `1536` in `document_chunks`).
4. **Secret References:** Store credentials in Vault / Cloud Secret Manager; pass **URIs only** (`vault://...`, `arn:...`, `secret://...`) into `POST /api/v1/connectors`.

---

## Step 2 — Register Scoped Official Connectors

| Repository | API | Recommended Least-Privilege Scope |
| :--- | :--- | :--- |
| **Confluence Cloud** | REST API v2 | Read pilot space + attachments; Write strictly to draft space (`APILA-DRAFTS`) until Phase 9 approver sign-off |
| **Jira Cloud** | REST API v3 | Read-only access to pilot project (`jql: project = <KEY>`) incl. comments & changelog |
| **SharePoint** | Microsoft Graph | `Sites.Selected` granted solely to the pilot product's SharePoint site |

Set `SOURCE_MODE=live` and `is_mock=false` on verified connectors. Never mix unlabelled mock data into authoritative publications.

---

## Step 3 — Pilot Acceptance Criteria

1. Sync populates `documents` & immutable `document_versions` with accurate `acl_principals`.
2. `APILA Trace` reconstructs historical evolution (V1 → current approved spec) without newer Jira tickets overriding approved ADRs.
3. `APILA Plumbline` surfaces real cross-repository contradictions and documentation gaps without silently resolving them.
4. Senior architects independently review the 22-section dossier and validate citations resolve to accessible originals.
5. `authoritative_space` promotion stays locked while critical gates fail, and publishes cleanly once gates pass and a `PUBLICATION_APPROVER` approves.

---

## Multi-Source & 30-Year Legacy Product Onboarding

- **GitHub / GitHub Enterprise:** Add a `github` connector on `/connectors` (uses `vault://`, `env://`, or `file://` secret URIs; official REST API v3 in `adapters/github.py`).
- **1-to-Many Sources & Eras:** Open `/products/{PRODUCT_CODE}/sources`, paste 1–200 Confluence spaces, Jira projects, SharePoint libraries, or GitHub repos, label each era (`1998-2007 Mainframe`, `2008-2016 SOA / ESB`, `2022-Present Cloud`), and mark only current truth as **Authoritative**.
- **Wave Sync:** Run **Sync Active Truth Only** first for fast Day-1 value, then **Sync All + Resume Cursors** for historical backfill. Try the pre-seeded showcase: `.venv/bin/python scripts/seed_legacy_showcase.py` (`CORE-LEDGER`).
