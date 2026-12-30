export type SourceType = "confluence" | "jira" | "sharepoint" | "github" | "upload" | "api";
export type SourceMode = "mock" | "live";

export type EvidenceStatus =
  | "verified"
  | "partially_verified"
  | "inferred"
  | "historical"
  | "conflicting"
  | "unsupported"
  | "needs_human_validation";

export type AuthorityClass =
  | "current_approved"
  | "implemented_undocumented"
  | "proposed_change"
  | "historical"
  | "unresolved_contradiction"
  | "unresolved";

export type Severity = "critical" | "high" | "medium" | "low";

export type RunStatus =
  | "pending"
  | "running"
  | "paused"
  | "awaiting_approval"
  | "completed"
  | "completed_with_warnings"
  | "failed"
  | "cancelled";

export type OperatingMode =
  | "assisted"
  | "autonomous_research"
  | "governed_autonomous_publishing";

export type ExecutionKind = "deterministic" | "llm" | "hybrid" | "service";

export interface Product {
  id: string;
  code: string;
  name: string;
  businessUnit: string;
  owner: string;
  status: "active" | "pilot" | "archived";
  description: string;
  sources: SourceType[];
  indexedDocs: number;
  componentsCount: number;
  latestQualityScore: number;
  gatesPassed: boolean;
  openConflicts: number;
  criticalConflicts: number;
  openGaps: number;
  lastRunId: string;
  lastSyncedAt: string;
  latestDossierId: string;
  isMock: boolean;
}

export interface Connector {
  id: string;
  name: string;
  type: SourceType;
  baseUrl: string;
  secretRef: string;
  isMock: boolean;
  status: "healthy" | "degraded" | "error" | "disabled";
  rateLimitRpm: number;
  allowlistedScopes: string[];
  itemsIndexed: number;
  lastHealthAt: string;
  lastError?: string;
}

export interface RepositoryDocument {
  id: string;
  productCode: string;
  sourceType: SourceType;
  externalId: string;
  title: string;
  latestVersion: string;
  versionCount: number;
  approvalStatus: "draft" | "approved" | "archived" | "superseded" | "unknown";
  authorityClass: AuthorityClass;
  owner: string;
  modifiedAt: string;
  aclPrincipals: string[];
  extractionStatus: "extracted" | "partial" | "failed";
  extractionError?: string;
  url: string;
  contentHash: string;
  isMock: boolean;
}

export interface VersionRecord {
  id: string;
  documentGroup: string;
  sourceType: SourceType;
  versionLabel: string;
  date: string;
  author: string;
  approvalStatus: "draft" | "approved" | "archived" | "superseded" | "unknown";
  authorityClass: AuthorityClass;
  authorityRationale: string;
  summary: string;
  excerpt: string;
  url: string;
  contentHash: string;
}

export interface EvidenceRef {
  source: SourceType;
  documentId: string;
  title: string;
  version: string;
  section: string;
  excerpt: string;
  url: string;
  stance: "supports" | "contradicts" | "contextualises";
}

export interface Finding {
  id: string;
  code: string;
  productCode: string;
  component: string;
  category: "architecture" | "requirement" | "integration" | "api" | "security" | "ops";
  claim: string;
  isMaterial: boolean;
  evidenceStatus: EvidenceStatus;
  validity: "current" | "historical" | "proposed" | "undocumented_impl" | "unknown";
  confidence: number;
  confidenceMethod: string;
  reviewStatus: "pending" | "approved" | "challenged" | "rejected";
  reviewerNotes?: string;
  createdByAgent: string;
  verifiedByAgent: string;
  dossierSections: number[];
  evidence: EvidenceRef[];
}

export interface ConflictRecord {
  id: string;
  code: string;
  productCode: string;
  component: string;
  severity: Severity;
  summary: string;
  findingACode: string;
  findingAClaim: string;
  findingASource: string;
  findingBCode: string;
  findingBClaim: string;
  findingBSource: string;
  status: "open" | "acknowledged" | "resolved" | "escalated";
  resolutionNote?: string;
  detectedAt: string;
}

export interface GapRecord {
  id: string;
  code: string;
  productCode: string;
  component: string;
  category: string;
  severity: Severity;
  description: string;
  missingEvidence: string;
  businessImpact: string;
  technicalImpact: string;
  proposalKind: "evidence_backed_conclusion" | "recommendation";
  suggestedResolution: string;
  confidence: number;
  status: "open" | "proposed" | "accepted" | "closed" | "wont_fix";
}

export interface AgentRole {
  id: string;
  roleNumber: number;
  name: string;
  executionKind: ExecutionKind;
  modelProfile: string | null;
  status: "idle" | "running" | "succeeded" | "retrying" | "failed" | "queued";
  currentAction: string;
  docsExamined: number;
  findingsGenerated: number;
  toolCalls: number;
  toolFailures: number;
  retries: number;
  tokensUsed: number;
  costUsd: number;
  latencyMs: number;
  timeoutSec: number;
  maxRetries: number;
  allowedTools: string[];
  handoffTo: string[];
  enabled: boolean;
  description: string;
}

export interface ResearchRun {
  id: string;
  productCode: string;
  productName: string;
  triggerType: "manual" | "scheduled" | "change_event";
  operatingMode: OperatingMode;
  status: RunStatus;
  currentStage: string;
  progressPct: number;
  reworkCount: number;
  maxReworkLoops: number;
  tokensUsed: number;
  tokenBudget: number;
  costUsd: number;
  costBudget: number;
  durationSec: number;
  warningsCount: number;
  startedAt: string;
  isMock: boolean;
}

export interface WorkflowNodeMeta {
  id: string;
  label: string;
  stage: string;
  agents: string;
  status: "pending" | "running" | "succeeded" | "failed" | "retrying" | "awaiting";
  duration: string;
  summary: string;
  findingsCount: number;
  position: { x: number; y: number };
}

export interface QualityDimension {
  key: string;
  label: string;
  score: number;
  weight: number;
  threshold: number;
}

export interface QualityGate {
  key: string;
  label: string;
  isCritical: boolean;
  passed: boolean;
  detail: string;
  affectedRefs: string[];
}

export interface DossierSection {
  number: number;
  title: string;
  summary: string;
  markdown: string;
  citedFindingCodes: string[];
  status: "verified" | "warning" | "needs_review";
  regenerationCount: number;
}

export interface DossierDiagram {
  key: string;
  title: string;
  type: string;
  engine: "mermaid" | "plantuml";
  validationStatus: "valid" | "warning";
  sourceFindingCodes: string[];
  code: string;
}

export interface PublicationRequest {
  id: string;
  dossierId: string;
  productCode: string;
  dossierTitle: string;
  targetSpaceKey: string;
  targetTier: "draft_space" | "authoritative_space";
  targetPageTitle: string;
  status: "pending_approval" | "approved" | "rejected" | "published" | "blocked_by_gate";
  requestedBy: string;
  requestedAt: string;
  gatesPassed: boolean;
  criticalDefects: number;
  diffSummary: string;
  oldExcerpt: string;
  newExcerpt: string;
  confluenceUrl?: string;
}

export interface AuditEntry {
  id: string;
  timestamp: string;
  actorType: "user" | "agent" | "system";
  actorId: string;
  action: string;
  resource: string;
  runId?: string;
  severity: "info" | "warning" | "critical";
  detail: string;
}

export interface DriftEvent {
  id: string;
  day: string;
  source: SourceType;
  productCode: string;
  title: string;
  impact: "material" | "none" | "pending";
  summary: string;
}

export type IntelPayload =
  | { kind: "finding"; data: Finding }
  | { kind: "agent"; data: AgentRole }
  | { kind: "conflict"; data: ConflictRecord }
  | { kind: "gap"; data: GapRecord }
  | { kind: "node"; data: WorkflowNodeMeta }
  | { kind: "doc"; data: RepositoryDocument }
  | null;
