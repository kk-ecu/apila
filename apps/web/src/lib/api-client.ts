/**
 * Typed REST client for APILA FastAPI v1.0 backend.
 * Transparently supports live API mode (with dev JWT in dev_jwt mode)
 * and graceful fallback when the backend is unreachable.
 */

const API_BASE =
  process.env.NEXT_PUBLIC_APILA_API_URL ?? "/apila-api/api/v1";

export type DataClassification =
  | "public"
  | "internal"
  | "confidential"
  | "restricted";

export type InvestigationMode = "auto" | "single_pass" | "iterative" | "deep";

export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  version?: string;
  source_mode: "mock" | "live" | "mixed";
  auth_mode: string;
  dependencies: { postgres: string; redis: string };
}

export interface DashboardOverview {
  source_mode: "mock" | "live" | "mixed";
  active_research_runs: number;
  total_products: number;
  indexed_documents: number;
  connectors_total: number;
  connectors_healthy: number;
  agents_enabled: number;
  total_run_cost_usd: number;
}

export interface ApiProduct {
  id: string;
  code: string;
  name: string;
  description?: string;
  owner?: string;
  owner_name?: string;
  business_unit?: string;
  tier?: string;
  is_mock?: boolean;
  indexed_docs?: number;
  open_conflicts?: number;
  critical_conflicts?: number;
  open_gaps?: number;
  latest_quality_score?: number;
  gates_passed?: boolean;
  latest_run_code?: string | null;
}

export interface ApiWorkflowStep {
  agent_id: string;
  version: string;
  cacheable: boolean;
  input_overrides: Record<string, unknown>;
}

export interface ApiWorkflowStage {
  name: string;
  progress_pct: number;
  depends_on: string[];
  steps: ApiWorkflowStep[];
}

export interface ApiWorkflow {
  workflow_id: string;
  version: string;
  name: string;
  description: string;
  default_cache_enabled: boolean;
  investigation_mode?: string;
  stages: ApiWorkflowStage[];
}

export interface ApiRun {
  id: string;
  run_code: string;
  product_id: string;
  product_code: string;
  product_name: string;
  trigger_type: string;
  operating_mode: string;
  status: string;
  current_stage: string;
  progress_pct: number;
  rework_count: number;
  max_rework_loops: number;
  tokens_used: number;
  token_budget: number | null;
  cost_usd_actual: number;
  cost_usd_budget: number | null;
  pause_requested: boolean;
  cancel_requested: boolean;
  is_mock_data: boolean;
  started_at: string | null;
  paused_at: string | null;
  finished_at: string | null;
  created_at: string | null;
}

export interface ApiRunAgentExecution {
  id: string;
  agent_id: string;
  stage_name: string;
  status: string;
  attempt_number: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  latency_ms: number;
  error_code: string | null;
  error_message: string | null;
  output_payload: Record<string, unknown> | null;
}

export interface ApiRunCheckpoint {
  id: string;
  stage_name: string;
  checkpoint_seq: number;
  state_snapshot: Record<string, unknown>;
  created_at: string;
}

export interface ApiRunWorkflowNode {
  id: string;
  stage: string;
  agents: string[];
  progress_pct: number;
  status: string;
}

export interface ApiAgent {
  id: string;
  role_number: number;
  name: string;
  execution_kind: "deterministic" | "llm" | "hybrid" | "service" | string;
  version: string;
  description: string;
  input_schema_ref: string;
  output_schema_ref: string;
  allowed_tools: string[];
  permission_scope: string[];
  timeout_seconds: number;
  max_retries: number;
  model_profile: string | null;
  is_enabled: boolean;
  agent_ref?: string;
  sdk_version?: string;
  reuse_tier?: string;
  input_schema_id?: string;
  output_schema_id?: string;
}

export interface ModelSpec {
  id: string;
  display_name?: string;
  context_window?: number;
  input_cost_per_1k?: number;
  output_cost_per_1k?: number;
  supports_json_mode?: boolean;
  supports_tools?: boolean;
  tags?: string[];
}

export interface ModelProvider {
  id: string;
  name?: string;
  provider_type: string;
  base_url?: string;
  auth_type: string;
  secret_ref?: string | null;
  has_secret_ref?: boolean;
  api_version?: string | null;
  enabled: boolean;
  allowed_classifications: DataClassification[];
  models: ModelSpec[];
  extra_headers?: Record<string, string>;
  notes?: string | null;
  timeout_seconds?: number;
}

export interface ModelCatalogItem {
  provider_id: string;
  provider_name: string;
  provider_type: string;
  model_id: string;
  display_name: string;
  context_window: number;
  input_cost_per_1k: number;
  output_cost_per_1k: number;
  supports_json_mode: boolean;
  supports_tools: boolean;
  allowed_classifications: DataClassification[];
  tags: string[];
}

export interface RouteEntry {
  provider_id: string;
  model: string;
  temperature: number;
  max_tokens: number;
  fallback_chain: { provider_id: string; model: string }[];
}

export interface ModelRoutingConfig {
  default_provider: string;
  default_model: string;
  enforce_classification_policy: boolean;
  fallback_chain: { provider_id: string; model: string }[];
  profile_routes: Record<string, RouteEntry>;
  agent_overrides: Record<string, RouteEntry>;
}

export interface ModelResolveResult {
  provider_id: string;
  provider_type: string;
  model: string;
  resolution_source: string;
  temperature?: number;
  max_tokens?: number;
  fallback_chain?: { provider_id: string; model: string }[];
  data_classification?: string;
}

export interface ProviderTestResult {
  provider_id: string;
  ok: boolean;
  reachable?: boolean;
  auth_configured?: boolean;
  latency_ms?: number | null;
  message: string;
  discovered_models?: string[];
}

export interface QualityProfileDimension {
  label: string;
  weight: number;
  threshold: number;
}

export interface QualityProfile {
  name: string;
  description: string;
  dimensions: Record<string, QualityProfileDimension>;
  mandatory_gates: { key: string; label: string; is_critical: boolean }[];
  updated_at: string | null;
}

const globalAuth = globalThis as typeof globalThis & {
  __apilaDevToken?: string | null;
  __apilaDevTokenPromise?: Promise<string> | null;
};

let cachedToken: string | null = globalAuth.__apilaDevToken ?? null;

export function getApiBase(): string {
  return API_BASE;
}

export function clearCachedToken(): void {
  cachedToken = null;
  globalAuth.__apilaDevToken = null;
  globalAuth.__apilaDevTokenPromise = null;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(options.headers as Record<string, string> | undefined),
  };
  const authToken = token !== undefined ? token : cachedToken ?? globalAuth.__apilaDevToken ?? null;
  if (authToken) {
    headers.Authorization = `Bearer ${authToken}`;
  }
  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
    cache: "no-store",
  });
  if (!res.ok) {
    const body = await res.text();
    let detail = body;
    try {
      const parsed = JSON.parse(body) as { detail?: string };
      if (parsed?.detail) detail = parsed.detail;
    } catch {
      // keep raw body
    }
    throw new Error(`${res.status}: ${detail}`);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export async function fetchHealth(): Promise<HealthResponse> {
  const root = API_BASE.replace(/\/api\/v1$/, "");
  const res = await fetch(`${root}/health`, { cache: "no-store" });
  if (!res.ok) throw new Error(`Health check failed: ${res.status}`);
  return (await res.json()) as HealthResponse;
}

export async function getDevToken(): Promise<string> {
  const existing = cachedToken ?? globalAuth.__apilaDevToken;
  if (existing) return existing;
  if (globalAuth.__apilaDevTokenPromise) return globalAuth.__apilaDevTokenPromise;
  globalAuth.__apilaDevTokenPromise = apiFetch<{ access_token: string }>(
    "/auth/dev-token",
    {
      method: "POST",
      body: JSON.stringify({}),
    },
    null
  )
    .then((data) => {
      cachedToken = data.access_token;
      globalAuth.__apilaDevToken = data.access_token;
      return data.access_token;
    })
    .finally(() => {
      globalAuth.__apilaDevTokenPromise = null;
    });
  return globalAuth.__apilaDevTokenPromise;
}

export interface ApiMe {
  user_id: string;
  email: string;
  display_name: string;
  roles: string[];
  acl_groups: string[];
  tenant_id: string;
  auth_source: string;
}

export async function fetchMe(): Promise<ApiMe> {
  return apiFetch<ApiMe>("/me");
}

export async function fetchDashboardOverview(): Promise<DashboardOverview> {
  return apiFetch<DashboardOverview>("/dashboard/overview");
}

export async function fetchProducts(): Promise<ApiProduct[]> {
  return apiFetch<ApiProduct[]>("/products");
}

export async function fetchWorkflows(): Promise<ApiWorkflow[]> {
  return apiFetch<ApiWorkflow[]>("/workflows");
}

export async function fetchRuns(): Promise<ApiRun[]> {
  return apiFetch<ApiRun[]>("/runs");
}

export async function fetchRun(runRef: string): Promise<ApiRun> {
  return apiFetch<ApiRun>(`/runs/${encodeURIComponent(runRef)}`);
}

export async function createRun(payload: {
  product_code: string;
  operating_mode: string;
  trigger_type?: string;
  scope_config?: Record<string, unknown>;
  token_budget?: number;
  cost_usd_budget?: number;
}): Promise<ApiRun> {
  return apiFetch<ApiRun>("/runs", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function executeRun(
  runRef: string,
  params: {
    workflow_id?: string;
    investigation_mode?: string;
    deep_mode?: boolean;
    use_idempotency_cache?: boolean;
  } = {}
): Promise<Record<string, unknown>> {
  const qs = new URLSearchParams();
  if (params.workflow_id) qs.set("workflow_id", params.workflow_id);
  if (params.investigation_mode && params.investigation_mode !== "auto") {
    qs.set("investigation_mode", params.investigation_mode);
  }
  if (params.deep_mode) qs.set("deep_mode", "true");
  if (params.use_idempotency_cache !== undefined) {
    qs.set("use_idempotency_cache", String(params.use_idempotency_cache));
  }
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<Record<string, unknown>>(
    `/runs/${encodeURIComponent(runRef)}/execute${suffix}`,
    { method: "POST" }
  );
}

export async function pauseRun(runRef: string): Promise<ApiRun> {
  return apiFetch<ApiRun>(`/runs/${encodeURIComponent(runRef)}/pause`, {
    method: "POST",
  });
}

export async function resumeRun(runRef: string): Promise<ApiRun> {
  return apiFetch<ApiRun>(`/runs/${encodeURIComponent(runRef)}/resume`, {
    method: "POST",
  });
}

export async function cancelRun(runRef: string): Promise<ApiRun> {
  return apiFetch<ApiRun>(`/runs/${encodeURIComponent(runRef)}/cancel`, {
    method: "POST",
  });
}

export async function fetchRunAgents(
  runRef: string
): Promise<ApiRunAgentExecution[]> {
  return apiFetch<ApiRunAgentExecution[]>(
    `/runs/${encodeURIComponent(runRef)}/agents`
  );
}

export async function fetchRunCheckpoints(
  runRef: string
): Promise<ApiRunCheckpoint[]> {
  return apiFetch<ApiRunCheckpoint[]>(
    `/runs/${encodeURIComponent(runRef)}/checkpoints`
  );
}

export async function fetchRunWorkflow(
  runRef: string
): Promise<{ run_code: string; status: string; nodes: ApiRunWorkflowNode[] }> {
  return apiFetch(`/runs/${encodeURIComponent(runRef)}/workflow`);
}

export async function fetchAgents(): Promise<ApiAgent[]> {
  return apiFetch<ApiAgent[]>("/agents");
}

export async function patchAgent(
  agentId: string,
  payload: {
    is_enabled?: boolean;
    timeout_seconds?: number;
    max_retries?: number;
    model_profile?: string | null;
  }
): Promise<ApiAgent> {
  return apiFetch<ApiAgent>(`/agents/${encodeURIComponent(agentId)}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function fetchAgentCard(
  agentId: string
): Promise<Record<string, unknown>> {
  return apiFetch<Record<string, unknown>>(
    `/agents/${encodeURIComponent(agentId)}/card`
  );
}

export async function invokeAgent(
  agentId: string,
  body: {
    product_code: string;
    data_classification?: DataClassification;
    investigation_mode?: string;
    model_override?: { provider_id: string; model: string } | null;
    payload: Record<string, unknown>;
  }
): Promise<Record<string, unknown>> {
  return apiFetch<Record<string, unknown>>(
    `/agents/${encodeURIComponent(agentId)}/invoke`,
    {
      method: "POST",
      body: JSON.stringify(body),
    }
  );
}

export async function fetchModelProviders(
  enabledOnly = false
): Promise<ModelProvider[]> {
  return apiFetch<ModelProvider[]>(
    `/models/providers?enabled_only=${String(enabledOnly)}`
  );
}

export async function createModelProvider(
  payload: Omit<ModelProvider, "has_secret_ref">
): Promise<ModelProvider> {
  return apiFetch<ModelProvider>("/models/providers", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function patchModelProvider(
  providerId: string,
  payload: Partial<ModelProvider>
): Promise<ModelProvider> {
  return apiFetch<ModelProvider>(
    `/models/providers/${encodeURIComponent(providerId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    }
  );
}

export async function deleteModelProvider(providerId: string): Promise<void> {
  return apiFetch<void>(`/models/providers/${encodeURIComponent(providerId)}`, {
    method: "DELETE",
  });
}

export async function testModelProvider(
  providerId: string
): Promise<ProviderTestResult> {
  return apiFetch<ProviderTestResult>(
    `/models/providers/${encodeURIComponent(providerId)}/test`,
    { method: "POST" }
  );
}

export async function discoverProviderModels(providerId: string): Promise<{
  provider_id: string;
  source: string;
  count: number;
  warning?: string;
  models: ModelSpec[];
}> {
  return apiFetch(`/models/providers/${encodeURIComponent(providerId)}/discover`);
}

export async function fetchModelCatalog(params?: {
  classification?: DataClassification;
  provider_type?: string;
  enabled_only?: boolean;
}): Promise<{ count: number; models: ModelCatalogItem[] }> {
  const qs = new URLSearchParams();
  if (params?.classification) qs.set("classification", params.classification);
  if (params?.provider_type) qs.set("provider_type", params.provider_type);
  if (params?.enabled_only !== undefined) {
    qs.set("enabled_only", String(params.enabled_only));
  }
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch(`/models/catalog${suffix}`);
}

export async function fetchModelRouting(): Promise<ModelRoutingConfig> {
  return apiFetch<ModelRoutingConfig>("/models/routing");
}

export async function updateModelRouting(
  payload: ModelRoutingConfig
): Promise<ModelRoutingConfig> {
  return apiFetch<ModelRoutingConfig>("/models/routing", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function resolveModelTarget(payload: {
  agent_id?: string | null;
  model_profile?: string | null;
  data_classification: DataClassification;
  override?: { provider_id: string; model: string } | null;
}): Promise<ModelResolveResult> {
  return apiFetch<ModelResolveResult>("/models/resolve", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchQualityProfiles(): Promise<QualityProfile[]> {
  return apiFetch<QualityProfile[]>("/quality/profiles");
}

export async function updateQualityProfile(
  name: string,
  payload: {
    description?: string;
    dimensions: Record<string, QualityProfileDimension>;
    mandatory_gates?: { key: string; label: string; is_critical: boolean }[];
  }
): Promise<QualityProfile> {
  return apiFetch<QualityProfile>(
    `/quality/profiles/${encodeURIComponent(name)}`,
    {
      method: "PUT",
      body: JSON.stringify(payload),
    }
  );
}

export interface McpToolDef {
  name: string;
  description: string;
  inputSchema: Record<string, unknown>;
}

export async function fetchMcpTools(): Promise<{
  protocol_version: string;
  server: { name: string; version: string };
  tools: McpToolDef[];
}> {
  return apiFetch("/mcp/tools");
}

export async function callMcpRpc(
  method: string,
  params: Record<string, unknown> = {},
  id = 1
): Promise<Record<string, unknown>> {
  return apiFetch<Record<string, unknown>>("/mcp", {
    method: "POST",
    body: JSON.stringify({
      jsonrpc: "2.0",
      id,
      method,
      params,
    }),
  });
}

export interface GovernancePolicies {
  retention_days: number;
  max_rework_loops: number;
  fail_closed_acl: boolean;
  isolate_untrusted_data: boolean;
  escalate_on_conflicts: number;
  escalate_on_gaps: number;
  escalate_below_coverage_pct: number;
  parallel_stage_steps: boolean;
  updated_by?: string | null;
  updated_at?: string | null;
}

export async function fetchGovernancePolicies(): Promise<GovernancePolicies> {
  return apiFetch<GovernancePolicies>("/settings/governance");
}

export async function updateGovernancePolicies(
  payload: Omit<GovernancePolicies, "updated_by" | "updated_at">
): Promise<GovernancePolicies> {
  return apiFetch<GovernancePolicies>("/settings/governance", {
    method: "PUT",
    body: JSON.stringify(payload),
  });
}

export async function verifyAuditChain(): Promise<{
  valid: boolean;
  checked: number;
  broken_at: string | null;
  head_hash?: string;
}> {
  return apiFetch("/audit/verify");
}

/* ── Live-wired analytical, studio, publishing & catalog APIs ────────────── */

export interface ApiFindingEvidence {
  id: string;
  document_version_id: string;
  source_section: string | null;
  excerpt: string;
  stance: string;
  source_url: string | null;
}

export interface ApiFinding {
  id: string;
  finding_code: string;
  run_id: string;
  product_code: string;
  component: string;
  category: string;
  claim: string;
  is_material: boolean;
  evidence_status: string;
  validity: string;
  confidence: number | null;
  confidence_method: string | null;
  review_status: string;
  reviewer_notes: string | null;
  created_by_agent: string | null;
  verified_by_agent: string | null;
  evidence: ApiFindingEvidence[];
}

export interface ApiConflict {
  id: string;
  conflict_code: string;
  component: string;
  severity: "critical" | "high" | "medium" | "low" | string;
  summary: string;
  claim_a: string;
  source_a: string;
  claim_b: string;
  source_b: string;
  status: "open" | "acknowledged" | "resolved" | "escalated" | string;
  resolution_note: string | null;
  resolved_by: string | null;
}

export interface ApiGap {
  id: string;
  gap_code: string;
  component: string;
  category: string;
  severity: "critical" | "high" | "medium" | "low" | string;
  description: string;
  missing_evidence: string;
  business_impact: string | null;
  technical_impact: string | null;
  status: "open" | "proposed" | "accepted" | "closed" | "wont_fix" | string;
  proposals: { kind: string; text: string; confidence: number | null }[];
}

export interface ApiQualityGate {
  gate_key: string;
  label: string;
  is_critical: boolean;
  passed: boolean;
  detail: string;
  affected_refs: string[];
}

export interface ApiQualityEvaluation {
  id: string;
  run_id: string;
  profile_name: string;
  weights_snapshot: Record<string, number>;
  dimension_scores: Record<string, number>;
  weighted_score: number;
  gates_passed: boolean;
  critical_defects: number;
  limitations_note: string | null;
  evaluated_at: string | null;
  gates: ApiQualityGate[];
}

export interface ApiDossierSummary {
  id: string;
  run_id: string;
  run_code?: string | null;
  product_code?: string | null;
  version_number: number;
  title: string;
  status: string;
  is_mock_data: boolean;
  manifest_hash?: string | null;
  generated_at: string;
}

export interface ApiDossierDetail {
  id: string;
  title: string;
  product_code?: string | null;
  run_code?: string | null;
  version_number: number;
  status: string;
  is_mock_data: boolean;
  evidence_manifest?: Record<string, unknown> | null;
  sections: {
    section_number: number;
    title: string;
    cited_finding_codes: string[];
    regeneration_count: number;
    content_markdown: string;
  }[];
}

export interface ApiDiagram {
  key: string;
  title: string;
  diagram_type: string;
  engine: string;
  validation_status: string;
  source_finding_codes: string[];
  source_code: string;
}

export interface ApiPublication {
  id: string;
  dossier_id: string;
  dossier_title?: string | null;
  product_code?: string | null;
  target_space_key: string;
  target_tier: string;
  target_page_title: string;
  status: string;
  requested_by: string;
  requested_at?: string | null;
  gates_passed: boolean;
  critical_defects: number;
  published_url: string | null;
  confluence_version: number | null;
}

export interface ApiAuditEntry {
  id: string;
  actor_type: string;
  actor_id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  severity: "info" | "warning" | "critical" | string;
  run_id: string | null;
  metadata: Record<string, unknown>;
  prev_hash?: string | null;
  record_hash?: string | null;
  created_at: string | null;
}

export interface ApiDocumentItem {
  id: string;
  external_id: string;
  source_type: string;
  title: string;
  url: string;
  owner?: string | null;
  latest_version?: string | null;
  version_count?: number;
  authority_class?: string | null;
  content_hash?: string | null;
  acl_principals?: string[];
  extraction_status?: string | null;
  extraction_error?: string | null;
  modified_at?: string | null;
}

export interface ApiConnector {
  id: string;
  name: string;
  connector_type: string;
  base_url: string;
  secret_ref_masked: string;
  is_mock: boolean;
  status: string;
  rate_limit_rpm: number;
  config: Record<string, unknown>;
  last_health_at: string | null;
  last_error: string | null;
}

export async function fetchFindings(params?: {
  product_code?: string;
  run_code?: string;
  evidence_status?: string;
  limit?: number;
}): Promise<ApiFinding[]> {
  const qs = new URLSearchParams();
  if (params?.product_code) qs.set("product_code", params.product_code);
  if (params?.run_code) qs.set("run_code", params.run_code);
  if (params?.evidence_status) qs.set("evidence_status", params.evidence_status);
  if (params?.limit) qs.set("limit", String(params.limit));
  const s = qs.toString();
  return apiFetch<ApiFinding[]>(`/findings${s ? `?${s}` : ""}`);
}

export async function searchEvidence(
  q: string,
  productCode?: string
): Promise<{
  query: string;
  count: number;
  items: Record<string, unknown>[];
}> {
  const qs = new URLSearchParams({ q });
  if (productCode) qs.set("product_code", productCode);
  return apiFetch(`/evidence/search?${qs.toString()}`);
}

export async function fetchConflicts(params?: {
  product_code?: string;
  run_code?: string;
  limit?: number;
}): Promise<ApiConflict[]> {
  const qs = new URLSearchParams();
  if (params?.product_code) qs.set("product_code", params.product_code);
  if (params?.run_code) qs.set("run_code", params.run_code);
  if (params?.limit) qs.set("limit", String(params.limit));
  const s = qs.toString();
  return apiFetch<ApiConflict[]>(`/conflicts${s ? `?${s}` : ""}`);
}

export async function decideConflict(
  conflictId: string,
  status: "acknowledged" | "resolved" | "escalated",
  resolutionNote = ""
): Promise<{ id: string; conflict_code: string; status: string }> {
  return apiFetch(`/conflicts/${encodeURIComponent(conflictId)}/decision`, {
    method: "POST",
    body: JSON.stringify({ status, resolution_note: resolutionNote }),
  });
}

export async function fetchGaps(params?: {
  product_code?: string;
  run_code?: string;
  limit?: number;
}): Promise<ApiGap[]> {
  const qs = new URLSearchParams();
  if (params?.product_code) qs.set("product_code", params.product_code);
  if (params?.run_code) qs.set("run_code", params.run_code);
  if (params?.limit) qs.set("limit", String(params.limit));
  const s = qs.toString();
  return apiFetch<ApiGap[]>(`/gaps${s ? `?${s}` : ""}`);
}

export async function updateGapStatus(
  gapId: string,
  status: "open" | "proposed" | "accepted" | "closed" | "wont_fix"
): Promise<{ id: string; gap_code: string; status: string }> {
  return apiFetch(`/gaps/${encodeURIComponent(gapId)}/status`, {
    method: "POST",
    body: JSON.stringify({ status }),
  });
}

export async function fetchQualityEvaluations(params?: {
  product_code?: string;
  run_code?: string;
}): Promise<ApiQualityEvaluation[]> {
  const qs = new URLSearchParams();
  if (params?.product_code) qs.set("product_code", params.product_code);
  if (params?.run_code) qs.set("run_code", params.run_code);
  const s = qs.toString();
  return apiFetch<ApiQualityEvaluation[]>(
    `/quality/evaluations${s ? `?${s}` : ""}`
  );
}

export async function fetchDossiers(
  productCode?: string,
  limit = 30
): Promise<ApiDossierSummary[]> {
  const qs = new URLSearchParams({ limit: String(limit) });
  if (productCode) qs.set("product_code", productCode);
  return apiFetch<ApiDossierSummary[]>(`/dossiers?${qs.toString()}`);
}

export async function fetchDossier(dossierId: string): Promise<ApiDossierDetail> {
  return apiFetch<ApiDossierDetail>(`/dossiers/${encodeURIComponent(dossierId)}`);
}

export async function fetchDossierDiagrams(
  dossierId: string
): Promise<ApiDiagram[]> {
  return apiFetch<ApiDiagram[]>(
    `/dossiers/${encodeURIComponent(dossierId)}/diagrams`
  );
}

export async function regenerateDossierSection(
  dossierId: string,
  sectionNumber: number
): Promise<{
  section_number: number;
  title: string;
  regeneration_count: number;
  content_markdown: string;
}> {
  return apiFetch(
    `/dossiers/${encodeURIComponent(dossierId)}/sections/${sectionNumber}/regenerate`,
    { method: "POST" }
  );
}

export async function exportDossier(
  dossierId: string,
  format: "html" | "pdf" | "docx" | "markdown" | "diagram_bundle"
): Promise<{
  id: string;
  format: string;
  content_hash: string;
  byte_size: number;
  download_url: string;
}> {
  return apiFetch(
    `/dossiers/${encodeURIComponent(dossierId)}/exports?format=${encodeURIComponent(format)}`,
    { method: "POST" }
  );
}

export async function fetchPublications(
  productCode?: string
): Promise<ApiPublication[]> {
  const qs = new URLSearchParams({ limit: "50" });
  if (productCode) qs.set("product_code", productCode);
  return apiFetch<ApiPublication[]>(`/publications?${qs.toString()}`);
}

export async function fetchPublicationDiff(requestId: string): Promise<{
  request_id: string;
  target_space_key: string;
  target_tier: string;
  existing_excerpt: string;
  proposed_excerpt: string;
}> {
  return apiFetch(`/publications/${encodeURIComponent(requestId)}/diff`);
}

export async function approvePublication(
  requestId: string,
  comment = ""
): Promise<Record<string, unknown>> {
  return apiFetch(`/publications/${encodeURIComponent(requestId)}/approve`, {
    method: "POST",
    body: JSON.stringify({ comment }),
  });
}

export async function rejectPublication(
  requestId: string,
  comment = "Rejected during review"
): Promise<Record<string, unknown>> {
  return apiFetch(`/publications/${encodeURIComponent(requestId)}/reject`, {
    method: "POST",
    body: JSON.stringify({ comment }),
  });
}

export async function fetchAuditLogs(params?: {
  severity?: string;
  limit?: number;
}): Promise<ApiAuditEntry[]> {
  const qs = new URLSearchParams({ limit: String(params?.limit ?? 100) });
  if (params?.severity && params.severity !== "all") {
    qs.set("severity", params.severity);
  }
  return apiFetch<ApiAuditEntry[]>(`/audit?${qs.toString()}`);
}

export async function fetchDocuments(params?: {
  source_type?: string;
  product_code?: string;
}): Promise<{
  source_mode: string;
  acl_filtered_count: number;
  items: ApiDocumentItem[];
}> {
  const qs = new URLSearchParams();
  if (params?.source_type && params.source_type !== "all") {
    qs.set("source_type", params.source_type);
  }
  if (params?.product_code) qs.set("product_code", params.product_code);
  const s = qs.toString();
  return apiFetch(`/documents${s ? `?${s}` : ""}`);
}

export async function fetchConnectors(): Promise<ApiConnector[]> {
  return apiFetch<ApiConnector[]>("/connectors");
}

export async function testConnector(
  connectorId: string
): Promise<Record<string, unknown>> {
  return apiFetch(`/connectors/${encodeURIComponent(connectorId)}/test`, {
    method: "POST",
  });
}

export async function syncConnector(
  connectorId: string,
  productCode = "PAY-CORE"
): Promise<Record<string, unknown>> {
  return apiFetch(
    `/connectors/${encodeURIComponent(connectorId)}/sync?product_code=${encodeURIComponent(productCode)}`,
    { method: "POST" }
  );
}

export interface ApiLineageVersion {
  id: string;
  version_label: string;
  approval_status: string;
  authority_class: string;
  authority_rationale: string;
}

export interface ApiLineageEdge {
  from: string;
  to: string;
  relation_type: string;
  confidence: number | null;
  evidence_note: string | null;
  detected_by: string | null;
}

export interface ApiDocumentLineage {
  document_id: string;
  external_id: string;
  versions: ApiLineageVersion[];
  edges: ApiLineageEdge[];
}

export interface ApiVersionCompare {
  left: ApiLineageVersion & { external_id: string };
  right: ApiLineageVersion & { external_id: string };
  unified_diff: string[];
}

export async function fetchDocumentLineage(
  docRef: string
): Promise<ApiDocumentLineage> {
  return apiFetch<ApiDocumentLineage>(
    `/documents/${encodeURIComponent(docRef)}/lineage`
  );
}

export async function compareVersions(
  leftVersionId: string,
  rightVersionId: string
): Promise<ApiVersionCompare> {
  const qs = new URLSearchParams({
    left: leftVersionId,
    right: rightVersionId,
  });
  return apiFetch<ApiVersionCompare>(`/versions/compare?${qs.toString()}`);
}

export interface ApiSourceBinding {
  id: string;
  product_id: string;
  connector_id: string;
  connector_name: string;
  connector_type: string;
  is_mock: boolean;
  scope_type: string;
  scope_value: string;
  is_authoritative: boolean;
  era_label: string | null;
  priority_weight: number;
  since_date: string | null;
  until_date: string | null;
  max_revisions: number | null;
  include_patterns: string[];
  exclude_patterns: string[];
  enabled: boolean;
  cursor_state: Record<string, unknown>;
  last_synced_at: string | null;
  last_sync_status: string | null;
  docs_indexed: number;
  created_at: string;
}

export interface ApiEraBucket {
  era_label: string;
  bindings_count: number;
  authoritative_bindings: number;
  docs_count: number;
  versions_count: number;
  shared_docs_count: number;
  source_types: Record<string, number>;
  sample_titles: string[];
  year_span: string;
  sort_year: number;
}

export interface ApiProductTimeline {
  product_code: string;
  product_name: string;
  total_bindings: number;
  total_documents: number;
  shared_documents: number;
  open_conflicts: number;
  eras: ApiEraBucket[];
}

export interface ApiSharedDoc {
  document_id: string;
  external_id: string;
  title: string;
  source_type: string;
  url: string;
  linked_products: string[];
  link_reason: string;
}

export async function createProduct(payload: {
  code: string;
  name: string;
  description?: string;
  owner_name?: string;
  business_unit?: string;
  status?: string;
  is_mock?: boolean;
  metadata?: Record<string, unknown>;
}): Promise<ApiProduct> {
  return apiFetch<ApiProduct>("/products", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function createConnector(payload: {
  name: string;
  connector_type: string;
  base_url?: string;
  secret_ref?: string;
  is_mock?: boolean;
  rate_limit_rpm?: number;
  config?: Record<string, unknown>;
}): Promise<ApiConnector> {
  return apiFetch<ApiConnector>("/connectors", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchProductBindings(
  productRef: string
): Promise<ApiSourceBinding[]> {
  return apiFetch<ApiSourceBinding[]>(
    `/products/${encodeURIComponent(productRef)}/bindings`
  );
}

export async function createProductBindingsBulk(
  productRef: string,
  payload: {
    connector_id: string;
    scope_type: string;
    scope_values: string[];
    is_authoritative?: boolean;
    era_label?: string | null;
    priority_weight?: number;
    since_date?: string | null;
    until_date?: string | null;
    max_revisions?: number | null;
    include_patterns?: string[];
    exclude_patterns?: string[];
  }
): Promise<{
  product_code: string;
  created_count: number;
  skipped_count: number;
  bindings: ApiSourceBinding[];
}> {
  return apiFetch(`/products/${encodeURIComponent(productRef)}/bindings/bulk`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateProductBinding(
  productRef: string,
  bindingId: string,
  payload: Partial<{
    is_authoritative: boolean;
    era_label: string | null;
    priority_weight: number;
    since_date: string | null;
    until_date: string | null;
    max_revisions: number | null;
    include_patterns: string[];
    exclude_patterns: string[];
    enabled: boolean;
    reset_cursor: boolean;
  }>
): Promise<ApiSourceBinding> {
  return apiFetch<ApiSourceBinding>(
    `/products/${encodeURIComponent(productRef)}/bindings/${encodeURIComponent(bindingId)}`,
    {
      method: "PATCH",
      body: JSON.stringify(payload),
    }
  );
}

export async function deleteProductBinding(
  productRef: string,
  bindingId: string
): Promise<{ deleted: boolean; id: string }> {
  return apiFetch(
    `/products/${encodeURIComponent(productRef)}/bindings/${encodeURIComponent(bindingId)}`,
    { method: "DELETE" }
  );
}

export async function syncProductBindings(
  productRef: string,
  payload: {
    binding_ids?: string[];
    only_authoritative?: boolean;
    era_label?: string;
    connector_types?: string[];
    resume_cursors?: boolean;
    dry_run?: boolean;
  }
): Promise<Record<string, unknown>> {
  return apiFetch(`/products/${encodeURIComponent(productRef)}/bindings/sync`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchProductTimeline(
  productRef: string
): Promise<ApiProductTimeline> {
  return apiFetch<ApiProductTimeline>(
    `/products/${encodeURIComponent(productRef)}/timeline`
  );
}

export async function fetchSharedDocuments(
  productRef: string
): Promise<ApiSharedDoc[]> {
  return apiFetch<ApiSharedDoc[]>(
    `/products/${encodeURIComponent(productRef)}/shared-documents`
  );
}





