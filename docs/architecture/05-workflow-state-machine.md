# APILA — Workflow State Machine & Recovery Model

**Platform:** **APILA** (*Autonomous Product Intelligence & Living Architecture*)  
**Orchestration Engine:** LangGraph (persisted via PostgreSQL checkpoints)  
**Phase:** 1 — Architecture & Foundation

---

## 1. Run Lifecycle States

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> running : start()
    running --> paused : pause() [at next checkpoint]
    paused --> running : resume()
    running --> awaiting_approval : approval_gate_reached
    awaiting_approval --> running : approve() / reject_with_feedback()
    running --> completed : all_gates_passed_and_finished
    running --> completed_with_warnings : finished_with_non_critical_warnings
    running --> failed : unrecoverable_error_or_budget_exceeded
    pending --> cancelled : cancel()
    running --> cancelled : cancel()
    paused --> cancelled : cancel()
    awaiting_approval --> cancelled : cancel()
    failed --> running : retry_from_checkpoint()
    completed --> [*]
    completed_with_warnings --> [*]
    cancelled --> [*]
```

---

## 2. LangGraph Stage Graph (Autonomous Research Flow)

```mermaid
flowchart TD
    S0["init_run"] --> S1["discover_sources\n(Agent 1)"]
    S1 --> S2["ingest_and_extract\n(Agent 3 — parallel IO)"]
    S2 --> S3["version_intelligence\n(Agent 4)"]
    S3 --> S4["build_evidence_graph\n(APILA Trace Indexing)"]
    S4 --> S5["plan_research\n(Agent 5)"]

    S5 --> P1["arch_research (Agent 7)"]
    S5 --> P2["req_research (Agent 6)"]
    S5 --> P3["jira_research (Agent 8)"]
    S5 --> P4["integration_research (Agents 2, 7)"]

    P1 --> S6["merge_findings"]
    P2 --> S6
    P3 --> S6
    P4 --> S6

    S6 --> S7["detect_conflicts\n(Agent 9)"]
    S7 --> S8["analyze_gaps\n(Agent 10)"]
    S8 --> S9["bridge_gaps\n(Agent 11)"]
    S9 --> S10["independent_review\n(Agent 13)"]

    S10 --> G1{"Pre-Draft\nGates OK?"}
    G1 -->|"No & rework < max"| S5
    G1 -->|"Yes (or max reached w/ warnings)"| S11["generate_diagrams\n(Agent 15)"]

    S11 --> S12["draft_dossier\n(Agent 16)"]
    S12 --> S13["editorial_pass\n(Agent 17)"]
    S13 --> S14["fact_check_and_score\n(Agents 14, 12)"]

    S14 --> G2{"Mandatory\nQuality Gates?"}
    G2 -->|"No & rework < max"| S5
    G2 -->|"Yes"| S15["audit_manifest\n(Agent 19)"]
    G2 -->|"No & max reached"| S15

    S15 --> G3{"Operating Mode &\nApproval Policy"}
    G3 -->|"Draft auto-publish"| S16["publish_draft\n(Agent 18)"]
    G3 -->|"Authoritative publish"| S17["await_publication_approval"]
    G3 -->|"Research-only"| S18["complete_run"]
    S17 -->|"Approved"| S19["publish_authoritative\n(Agent 18)"]
    S17 -->|"Rejected"| S5
    S16 --> S18
    S19 --> S18
```

---

## 3. Typed Graph State (`ResearchRunState`)

LangGraph persists a compact, reference-based state snapshot after every node. **Large text payloads never bloat graph state** — nodes store UUID references to PostgreSQL/Object Storage records:

```python
class ResearchRunState(TypedDict):
    run_id: str
    product_id: str
    operating_mode: Literal[
        "assisted",
        "autonomous_research",
        "governed_autonomous_publishing",
    ]
    current_stage: str
    rework_count: int
    max_rework_loops: int
    targeted_rework_instructions: list[dict]   # Passed back on failed gates
    discovered_document_ids: list[str]
    extracted_version_ids: list[str]
    finding_ids: list[str]
    conflict_ids: list[str]
    gap_ids: list[str]
    dossier_id: str | None
    latest_evaluation_id: str | None
    gates_passed: bool
    warnings: list[dict]
    pause_requested: bool
    cancel_requested: bool
    tokens_used: int
    cost_usd_actual: float
    error_info: dict | None
```

---

## 4. Operating Modes Matrix

| Stage / Transition | `assisted` | `autonomous_research` | `governed_autonomous_publishing` |
| :--- | :---: | :---: | :---: |
| Discover → Extract → Lineage | Wait for approval | Auto | Auto |
| Research → Conflicts → Gaps → Review | Wait at major gates | Auto | Auto |
| Draft Dossier → Diagrams → Quality Score | Wait for approval | Auto | Auto |
| Publish to **Draft** Confluence Space | Manual trigger | Manual trigger | **Auto (if gates passed)** |
| Publish to **Authoritative** Confluence Space | **Approval required** | **Approval required** | **Approval required** |

---

## 5. Checkpointing, Pause/Resume & Failure Recovery

1. **Stage-level checkpointing:** Every node commits its DB mutations atomically **before** writing a row to `workflow_checkpoints` and emitting an SSE event via Redis pub/sub.
2. **Cooperative Pause & Cancel:** Control API sets `pause_requested` / `cancel_requested` flags in Redis + `research_runs`. Running nodes finish their atomic write (or honour timeout), checkpoint cleanly, and park — **zero corrupted partial state**.
3. **Partial fan-out resilience:** If `jira_research` times out while `arch_research`, `req_research`, and `integration_research` succeed, only `jira_research` retries (up to `max_retries` with exponential backoff + jitter). Completed tracks are **never** re-run.
4. **Extraction fault isolation:** If a single PDF fails extraction (corrupt file, encrypted PDF, missing SharePoint permission), `document_versions.extraction_status = 'failed'` is recorded, a gap/warning is raised, and remaining documents proceed normally.
5. **Budget guardrails:** Before each LLM agent call, the orchestrator checks `tokens_used` and `cost_usd_actual` against run budgets. Exceeding budget transitions the run cleanly to `paused` with reason `budget_exhausted` so an owner can raise the cap and resume from the exact checkpoint.
6. **Targeted Rework (No Full Restart):** When Quality Gates fail on specific claims or sections (e.g., *Section 10 API Catalogue cites superseded V2 instead of V4*), `targeted_rework_instructions` scopes the next loop strictly to the affected sections/findings rather than regenerating the entire dossier.

---

## 6. Continuous Product Intelligence (Delta Trigger Flow)

When `monitoring` detects a change in Confluence, Jira, or SharePoint:

1. `change_events` records the updated `external_id` and timestamp.
2. `io_worker` fetches and hashes only the changed version (`sync_mode = 'incremental'`).
3. If `content_hash` is unchanged → stop (`no_op`).
4. `impact_assessments` queries `entities`, `entity_relationships`, and `evidence_records` to map affected products/components.
5. If **no material impact** → record `no_action` and return.
6. If **material impact** → spawn a **targeted delta `research_run`** (`trigger_type = 'change_event'`) starting directly at `S3 (version_intelligence)` scoped to the affected component(s), then generate a proposed update dossier and notify the product owner for governed approval.
