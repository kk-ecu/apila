# APILA — UI Design Specification (Enterprise Command Centre)

**Platform:** **APILA** (*Autonomous Product Intelligence & Living Architecture*)  
**Phase:** 1 — Architecture & Foundation  
**Design Direction:** Premium enterprise SaaS — sophisticated dark navy/charcoal palette, restrained blue and violet accents, razor-sharp typography, zero generic-chatbot layout.

---

## 1. Visual Design Tokens

### Colour Palette (Dark Mode Default)
| Token | Hex | Usage |
| :--- | :---: | :--- |
| `--bg-canvas` | `#070B14` | Primary app background (deep navy-obsidian) |
| `--bg-surface` | `#0D1322` | Cards, panels, sidebar, top bar |
| `--bg-elevated` | `#141C30` | Popovers, active cards, selected rows, code/diff panes |
| `--border-subtle` | `#1E2942` | Hairline dividers (1px) |
| `--border-focus` | `#3B82F6` | Focused inputs & active workflow node rings |
| `--text-primary` | `#F1F5F9` | Headings, key metrics, primary copy |
| `--text-secondary` | `#94A3B8` | Labels, metadata, table sub-copy |
| `--text-muted` | `#64748B` | Disabled/timestamps |
| `--accent-primary` | `#3B82F6` | Primary CTAs, active nav, live running indicators (restrained electric blue) |
| `--accent-secondary` | `#7C3AED` | Intelligence/lineage highlights, `APILA Trace` accents (restrained violet) |
| `--status-verified` | `#10B981` | Verified claims, passed gates, healthy connectors |
| `--status-warning` | `#F59E0B` | Partial verification, `ILLUSTRATIVE / MOCK` badge, drift alerts |
| `--status-critical` | `#EF4444` | Critical conflicts, failed gates, unsupported critical claims |
| `--status-historical` | `#6366F1` | Superseded/archived historical lineage tags |

### Typography
- **UI Sans:** `Inter` (clean tabular numerals `font-variant-numeric: tabular-nums` on every KPI, cost, score, and timestamp).
- **Mono:** `JetBrains Mono` (finding IDs `F-001`, hashes, API paths, SQL/Mermaid source, diffs).
- **Brand Wordmark:** Tracked uppercase **`APILA`** (`letter-spacing: 0.16em`, semibold) paired with subtle muted subtitle `Living Architecture` in the sidebar header.

### Persistent Integrity Signifiers
- **`MOCK DATA` / `ILLUSTRATIVE` Badge:** Whenever `source_mode !== "live"`, a restrained amber pill appears in the top bar and inside cards/dossier headers so demo data is never mistaken for live enterprise data.
- **No Fake Confidence Theatre:** Confidence numbers are always accompanied by verification status (`Verified`, `Partially verified`, `Inferred`, `Historical`, `Conflicting`, `Unsupported`, `Needs human validation`) and clickable evidence count.

---

## 2. Application Shell (3-Zone Layout)

```text
┌───────────────┬─────────────────────────────────────────┬────────────────────────┐
│  APILA        │  Top Bar: Breadcrumb · Active Run Pill  │  Contextual Intel      │
│  Living Arch  │  Source Mode Badge · Search (⌘K) · User │  Panel (Collapsible)   │
├───────────────┤─────────────────────────────────────────┤                        │
│ OVERVIEW      │                                         │  Selected finding,     │
│ • Dashboard   │         Central Canvas                  │  agent execution,      │
│ • Portfolio   │                                         │  source passage,       │
│ RESEARCH      │   (Tables, React Flow Workflow Graph,   │  version rationale,    │
│ • Workspace   │    Split Diff Viewer, Document Studio)  │  or conflict details   │
│ • Live Runs   │                                         │                        │
│ • Workflow    │                                         │                        │
│ INTELLIGENCE  │                                         │                        │
│ • Repositories│                                         │                        │
│ • Evidence    │                                         │                        │
│ • Versions    │                                         │                        │
│ • Conflicts   │                                         │                        │
│ • Gaps        │                                         │                        │
│ • Quality     │                                         │                        │
│ DELIVERABLES  │                                         │                        │
│ • Doc Studio  │                                         │                        │
│ • Publisher   │                                         │                        │
│ PLATFORM      │                                         │                        │
│ • Agents      │                                         │                        │
│ • Connectors  │                                         │                        │
│ • Audit Log   │                                         │                        │
│ • Settings    │                                         │                        │
└───────────────┴─────────────────────────────────────────┴────────────────────────┘
```

- **Left nav:** Collapsible (`240px` → `64px` icon rail on tablet/narrow screens; drawer on mobile).
- **Contextual panel:** `340px–420px` slide-in right drawer — clicking *any* claim, node, conflict, gap, or citation inspects evidence **without losing your place**.

---

## 3. All 17 Screens Specification

| # | Screen | Route | Primary Purpose & Key Components |
| :-: | :--- | :--- | :--- |
| 1 | **Executive Dashboard** | `/` | KPI row (active runs, indexed docs, open gaps, critical conflicts, completed dossiers, connector health, total run cost & avg duration), Recharts run-health & drift timeline, active runs table, continuous monitoring feed. |
| 2 | **Product Portfolio** | `/products` | Card/table view of department products, latest quality score + gate badge, open conflicts/gaps, bound sources (Confluence/Jira/SharePoint icons), last synced timestamp, "New Research Run" CTA. |
| 3 | **Research Workspace** | `/workspace` | Configure & launch runs: product selector, repository checkboxes, historical depth slider, objectives input, operating mode selector (`Assisted`, `Autonomous`, `Governed Autonomous Publishing`), token/cost budget caps, Start/Pause/Resume/Cancel controls. |
| 4 | **Live Agent Command Centre** | `/runs/[runId]` | Real-time table/cards powered by SSE: all 19 roles' live status, current action, docs inspected, findings emitted, tool calls & failures, retries, token/cost burn, blockers, and agent-to-agent handoffs. |
| 5 | **Workflow Visualisation** | `/runs/[runId]/workflow` | Interactive **React Flow** DAG matching Section 2 of `05-workflow-state-machine.md`: live node states (pending/running/succeeded/failed/retrying/paused), parallel fan-out lanes, rework loop counter, checkpoint timeline scrubber, click node → right intel panel. |
| 6 | **Repository Explorer** | `/repositories` | Unified filterable browser across Confluence, Jira, SharePoint, and uploaded files with ACL tags, sync status, extraction health, version counts, and upload dropzone. |
| 7 | **Evidence Explorer** | `/evidence` | Hybrid search bar + filter chips (`Verified`, `Conflicting`, `Historical`, `Unsupported`, `Inferred`). Clickable claim cards opening original source passage, section anchor, external URL, and linked dossier sections. |
| 8 | **Document Version Comparison** | `/versions` | Timeline rail (V1 → V2 → V3 → V4 + Jira changes) + side-by-side semantic & text diff viewer + explicit **Authority Assessment Card** (approval status, effective date, owner, supersession evidence). |
| 9 | **Conflict Management** | `/conflicts` | Queue of detected contradictions sorted by severity (`Critical` pinned). Split comparison card showing Claim A vs. Claim B side by side with provenance, plus `Acknowledge`, `Resolve (rationale required)`, and `Escalate` actions. |
| 10 | **Gap Analysis** | `/gaps` | Filterable register across all 12 gap categories, severity distribution chart (Recharts), affected component, missing evidence, business/technical impact, and `Bridge Gap` proposals clearly split into *Evidence-Backed Conclusion* vs. *Recommendation*. |
| 11 | **Quality Dashboard** | `/quality` | 8-dimension Recharts radar/bar chart, weighted aggregate score, **Mandatory Quality Gates checklist** (clearly highlighting that any critical failure blocks promotion regardless of score), unsupported claim count, and historical evaluation trends. |
| 12 | **Document Studio** | `/studio/[dossierId]` | Interactive 22-section dossier workbench: sticky TOC, live rendered Markdown + inline clickable citation pills (`[F-001]`), interactive Mermaid/PlantUML SVG zoom viewer, **per-section Regenerate button**, evidence manifest drawer, and export menu (HTML, PDF, DOCX, Markdown). |
| 13 | **Confluence Publisher** | `/publisher` | Approval queue split into *Draft Space (auto-eligible)* vs. *Authoritative Space (human approval required)*, gate-status blocker banners, side-by-side Confluence page diff preview, Approve/Reject with feedback, published page version history. |
| 14 | **Agent Registry** | `/agents` | Catalogue of all 19 roles showing execution kind badge (`Deterministic`, `Hybrid`, `LLM`, `Service`), model profile, timeout/retry policy, tool allowlist chips, enable/disable toggle, and cumulative cost/latency stats. |
| 15 | **Connector Management** | `/connectors` | Confluence, Jira, SharePoint, and API connectors with health indicator, `LIVE` / `MOCK` badge, allowlisted scopes, rate limit, `Test Connection`, `Sync Now`, and recent sync job table *(secrets masked as `vault://...` — never exposed)*. |
| 16 | **Audit & Execution History** | `/audit` | Searchable append-only timeline of user/agent/system actions, RBAC denials, approval decisions, run lifecycle events, and JSON metadata inspector with CSV/JSON export. |
| 17 | **System Settings** | `/settings` | Quality profile weight editor (sums to 100% validator), default run budgets, rework loop cap, data retention windows, approval policy toggles, and prompt-injection/allowlist guardrails. |

---

## 4. State, Accessibility & Responsive Rules

- **Mandatory UI states on every screen:** Skeleton loading states, meaningful empty states with next-step CTA, recoverable error banners (showing `request_id` and retry action), and clear `mock` data banners where applicable.
- **Keyboard & accessibility:** `⌘K` global search/command palette, WCAG AA contrast on dark surfaces, keyboard-focus rings (`--border-focus`), ARIA labels on status pills and React Flow controls (status never communicated by colour alone — always pair icon + text label).
- **Responsive breakpoints:** Desktop (`>=1280px` full 3-zone), Tablet (`768–1279px` collapsed icon rail + drawer intel panel), Mobile (`<768px` stacked cards, drawer nav, horizontal-scroll tables).
- **Motion:** Restrained 150–200ms transitions; subtle pulse strictly on genuinely `running` workflow nodes. Respect `prefers-reduced-motion`.
