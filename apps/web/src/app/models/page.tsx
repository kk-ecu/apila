"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  CheckCircle2,
  Cpu,
  FlaskConical,
  KeyRound,
  Layers,
  Lock,
  Plus,
  RefreshCw,
  Save,
  Search,
  Server,
  ShieldCheck,
  Sparkles,
  X,
  XCircle,
} from "lucide-react";
import {
  Button,
  Card,
  MetricCard,
  PageHeader,
  Pill,
} from "@/components/ui/primitives";
import { useIntel } from "@/components/shell/intel-context";
import {
  createModelProvider,
  DataClassification,
  discoverProviderModels,
  fetchModelCatalog,
  fetchModelProviders,
  fetchModelRouting,
  ModelCatalogItem,
  ModelProvider,
  ModelResolveResult,
  ModelRoutingConfig,
  ModelSpec,
  patchModelProvider,
  ProviderTestResult,
  resolveModelTarget,
  testModelProvider,
  updateModelRouting,
} from "@/lib/api-client";

const CLASSIFICATIONS: DataClassification[] = [
  "public",
  "internal",
  "confidential",
  "restricted",
];

const PRESET_TEMPLATES = [
  {
    label: "Ollama (Local, Keyless)",
    id: "ollama-workstation",
    provider_type: "ollama",
    base_url: "http://localhost:11434/v1",
    auth_type: "none",
    secret_ref: "",
    model_id: "qwen2.5:14b",
    classifications: ["public", "internal", "confidential", "restricted"] as DataClassification[],
  },
  {
    label: "OpenRouter (Multi-Model)",
    id: "openrouter-team",
    provider_type: "openrouter",
    base_url: "https://openrouter.ai/api/v1",
    auth_type: "bearer",
    secret_ref: "env://OPENROUTER_API_KEY",
    model_id: "anthropic/claude-sonnet-4",
    classifications: ["public", "internal"] as DataClassification[],
  },
  {
    label: "Azure AI Foundry",
    id: "foundry-prod",
    provider_type: "azure_foundry",
    base_url: "https://YOUR-PROJECT.services.ai.azure.com/models",
    auth_type: "api_key",
    secret_ref: "env://AZURE_FOUNDRY_API_KEY",
    model_id: "gpt-4.1",
    classifications: ["public", "internal", "confidential", "restricted"] as DataClassification[],
  },
  {
    label: "GitHub Copilot SDK",
    id: "copilot-enterprise",
    provider_type: "copilot_sdk",
    base_url: "",
    auth_type: "env_token",
    secret_ref: "env://GITHUB_COPILOT_TOKEN",
    model_id: "gpt-4.1",
    classifications: ["public", "internal", "confidential"] as DataClassification[],
  },
];

export default function ModelsProvidersPage() {
  const { backendState, authReady, pushToast } = useIntel();
  const [providers, setProviders] = useState<ModelProvider[]>([]);
  const [catalog, setCatalog] = useState<ModelCatalogItem[]>([]);
  const [routing, setRouting] = useState<ModelRoutingConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [testingId, setTestingId] = useState<string | null>(null);
  const [testResults, setTestResults] = useState<Record<string, ProviderTestResult>>({});
  const [discoveringId, setDiscoveringId] = useState<string | null>(null);
  const [discoveredMap, setDiscoveredMap] = useState<
    Record<string, { source: string; models: ModelSpec[]; warning?: string }>
  >({});
  const [expandedDiscovered, setExpandedDiscovered] = useState<Record<string, boolean>>({});

  // Routing simulator state
  const [simAgent, setSimAgent] = useState("researcher_agent");
  const [simProfile, setSimProfile] = useState("reasoning_standard");
  const [simClass, setSimClass] = useState<DataClassification>("internal");
  const [simOverride, setSimOverride] = useState("");
  const [simResult, setSimResult] = useState<ModelResolveResult | null>(null);
  const [simError, setSimError] = useState<string | null>(null);
  const [savingRouting, setSavingRouting] = useState(false);

  // Add provider modal
  const [addOpen, setAddOpen] = useState(false);
  const [newId, setNewId] = useState("");
  const [newName, setNewName] = useState("");
  const [newType, setNewType] = useState("ollama");
  const [newBaseUrl, setNewBaseUrl] = useState("http://localhost:11434/v1");
  const [newAuthType, setNewAuthType] = useState("none");
  const [newSecretRef, setNewSecretRef] = useState("");
  const [newModelId, setNewModelId] = useState("llama3.1:8b");
  const [newClasses, setNewClasses] = useState<DataClassification[]>([
    "public",
    "internal",
    "confidential",
    "restricted",
  ]);
  const [creating, setCreating] = useState(false);

  const loadAll = useCallback(async () => {
    if (backendState !== "live" || !authReady) {
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [provs, cat, routeCfg] = await Promise.all([
        fetchModelProviders(false),
        fetchModelCatalog({ enabled_only: false }),
        fetchModelRouting(),
      ]);
      setProviders(provs);
      setCatalog(cat.models);
      setRouting(routeCfg);
    } catch (err) {
      pushToast(`Failed to load model registry: ${(err as Error).message}`, "error");
    } finally {
      setLoading(false);
    }
  }, [backendState, authReady, pushToast]);

  useEffect(() => {
    const id = window.setTimeout(() => { void loadAll(); }, 0);
    return () => window.clearTimeout(id);
  }, [loadAll]);

  const runSimulation = useCallback(async () => {
    if (backendState !== "live" || !authReady) return;
    setSimError(null);
    setSimResult(null);
    try {
      const [ovProv, ovModel] = simOverride ? simOverride.split("::") : [null, null];
      const res = await resolveModelTarget({
        agent_id: simAgent || null,
        model_profile: simProfile || null,
        data_classification: simClass,
        override: ovProv && ovModel ? { provider_id: ovProv, model: ovModel } : null,
      });
      setSimResult(res);
    } catch (err) {
      setSimError((err as Error).message);
    }
  }, [backendState, authReady, simAgent, simProfile, simClass, simOverride]);

  useEffect(() => {
    if (backendState !== "live" || !authReady || providers.length === 0) return;
    const id = window.setTimeout(() => { void runSimulation(); }, 0);
    return () => window.clearTimeout(id);
  }, [backendState, authReady, providers.length, runSimulation]);

  const toggleProvider = async (p: ModelProvider) => {
    try {
      const updated = await patchModelProvider(p.id, { enabled: !p.enabled });
      setProviders((prev) => prev.map((x) => (x.id === p.id ? updated : x)));
      pushToast(
        `${p.id} ${updated.enabled ? "enabled" : "disabled"}`,
        updated.enabled ? "success" : "warning"
      );
      const cat = await fetchModelCatalog({ enabled_only: false });
      setCatalog(cat.models);
    } catch (err) {
      pushToast(`Update failed: ${(err as Error).message}`, "error");
    }
  };

  const handleTest = async (providerId: string) => {
    setTestingId(providerId);
    try {
      const res = await testModelProvider(providerId);
      setTestResults((prev) => ({ ...prev, [providerId]: res }));
      pushToast(
        `${providerId}: ${res.ok ? "reachable" : res.message}`,
        res.ok ? "success" : "warning"
      );
    } catch (err) {
      pushToast(`Test failed: ${(err as Error).message}`, "error");
    } finally {
      setTestingId(null);
    }
  };

  const handleDiscover = async (providerId: string) => {
    setDiscoveringId(providerId);
    try {
      const res = await discoverProviderModels(providerId);
      setDiscoveredMap((prev) => ({
        ...prev,
        [providerId]: {
          source: res.source,
          models: res.models,
          warning: res.warning,
        },
      }));
      pushToast(
        `Discovered ${res.count} models from ${providerId} (${res.source})`,
        "info"
      );
    } catch (err) {
      pushToast(`Discovery failed: ${(err as Error).message}`, "error");
    } finally {
      setDiscoveringId(null);
    }
  };

  const handleSaveRouting = async () => {
    if (!routing) return;
    setSavingRouting(true);
    try {
      const updated = await updateModelRouting(routing);
      setRouting(updated);
      pushToast("Global model routing saved to registry", "success");
      await runSimulation();
    } catch (err) {
      pushToast(`Routing save failed: ${(err as Error).message}`, "error");
    } finally {
      setSavingRouting(false);
    }
  };

  const handleSelectDiscoveredModel = async (providerId: string, modelId: string) => {
    if (!routing) return;
    const nextRouting: ModelRoutingConfig = {
      ...routing,
      default_provider: providerId,
      default_model: modelId,
    };
    setSimOverride(`${providerId}::${modelId}`);
    setSavingRouting(true);
    try {
      const updated = await updateModelRouting(nextRouting);
      setRouting(updated);
      pushToast(`Default set to ${providerId} / ${modelId}`, "success");
      await runSimulation();
    } catch (err) {
      pushToast(`Failed to set default: ${(err as Error).message}`, "error");
    } finally {
      setSavingRouting(false);
    }
  };

  const handleCreateProvider = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newId.trim() || !newModelId.trim()) return;
    setCreating(true);
    try {
      await createModelProvider({
        id: newId.trim().toLowerCase(),
        name: newName.trim() || newId.trim(),
        provider_type: newType,
        base_url: newBaseUrl.trim(),
        auth_type: newAuthType,
        secret_ref: newSecretRef.trim() || null,
        enabled: true,
        allowed_classifications: newClasses,
        models: [
          {
            id: newModelId.trim(),
            display_name: newModelId.trim(),
            context_window: 128000,
            input_cost_per_1k: 0,
            output_cost_per_1k: 0,
            supports_json_mode: true,
            supports_tools: true,
            tags: ["custom"],
          },
        ],
      });
      pushToast(`Added provider '${newId.trim()}'`, "success");
      setAddOpen(false);
      setNewId("");
      setNewName("");
      await loadAll();
    } catch (err) {
      pushToast(`Create failed: ${(err as Error).message}`, "error");
    } finally {
      setCreating(false);
    }
  };

  const enabledCount = providers.filter((p) => p.enabled).length;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Multi-Provider LLM Registry · config/models.yaml"
        title="Models & AI Providers"
        description="Connect local Ollama, OpenRouter, Azure AI Foundry, Azure OpenAI, GitHub Copilot SDK, LiteLLM, or OpenAI-compatible gateways. Raw secrets are forbidden — use env:// or vault:// references only."
        actions={
          <>
            <Button variant="secondary" onClick={() => void loadAll()} disabled={loading}>
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} /> Refresh
            </Button>
            <Button
              disabled={backendState !== "live"}
              onClick={() => setAddOpen(true)}
            >
              <Plus className="h-3.5 w-3.5" /> Add Provider
            </Button>
          </>
        }
      />

      {backendState !== "live" && (
        <Card className="border-[#f59e0b]/40 bg-[#f59e0b]/10 p-4 text-xs text-[#fde68a]">
          Start the APILA FastAPI backend on <span className="font-mono">localhost:8000</span> to manage live providers, test connectivity, and simulate 4-level model routing.
        </Card>
      )}

      {routing && (
        <Card className="p-3.5 border-[#10b981]/35 bg-gradient-to-r from-[#0c1f1a] via-[#0d1626] to-[#11172b] flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-[#10b981]/15 border border-[#10b981]/30">
              <Cpu className="h-4 w-4 text-[#34d399]" />
            </div>
            <div className="min-w-0">
              <div className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[#6ee7b7]">
                Active Global Default Model
              </div>
              <div className="font-mono text-sm font-semibold text-[#f1f5f9] truncate">
                {routing.default_provider} / {routing.default_model}
              </div>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Pill tone={providers.find((p) => p.id === routing.default_provider)?.provider_type === "ollama" ? "emerald" : "blue"}>
              {providers.find((p) => p.id === routing.default_provider)?.provider_type === "ollama"
                ? "Local · $0.00 cost"
                : providers.find((p) => p.id === routing.default_provider)?.provider_type ?? "active"}
            </Pill>
            <Pill tone={routing.enforce_classification_policy ? "violet" : "amber"}>
              <Lock className="h-3 w-3" />
              {routing.enforce_classification_policy ? "Data Policy Enforced" : "Policy Advisory"}
            </Pill>
          </div>
        </Card>
      )}

      {/* KPI Strip */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <MetricCard
          label="Configured Providers"
          value={providers.length || 8}
          sublabel="Ollama, Foundry, OpenRouter, Copilot…"
          icon={<Server className="h-4 w-4" />}
        />
        <MetricCard
          label="Enabled Providers"
          value={enabledCount}
          sublabel="Eligible for live routing"
          tone="emerald"
          icon={<CheckCircle2 className="h-4 w-4" />}
        />
        <MetricCard
          label="Catalog Models"
          value={catalog.length}
          sublabel="Across enabled + staged providers"
          tone="blue"
          icon={<Cpu className="h-4 w-4" />}
        />
        <MetricCard
          label="Classification Gate"
          value={routing?.enforce_classification_policy ? "Enforced" : "Advisory"}
          sublabel="Blocks restricted data egress"
          tone={routing?.enforce_classification_policy ? "violet" : "amber"}
          icon={<Lock className="h-4 w-4" />}
        />
      </div>

      {/* Routing Simulator + Default Config */}
      {routing && (
        <Card className="space-y-5 border-[#25324f]">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <Layers className="h-4 w-4 text-[#a78bfa]" />
              <div>
                <h2 className="text-sm font-semibold text-[#f1f5f9]">
                  4-Level Routing Control & Live Policy Simulator
                </h2>
                <p className="text-xs text-[#64748b]">
                  Precedence: User Override → Agent Override → Profile Route → Global Default
                </p>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Link href="/workspace">
                <Button variant="outline" size="sm">
                  Use in Workspace
                </Button>
              </Link>
              <Button size="sm" onClick={() => void handleSaveRouting()} disabled={savingRouting}>
                <Save className="h-3.5 w-3.5" /> {savingRouting ? "Saving…" : "Save Default Routing"}
              </Button>
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {/* Global Default Settings */}
            <div className="rounded-xl border border-[#1e2942] bg-[#090f1d] p-4 space-y-3 text-xs">
              <div className="font-semibold text-[#cbd5e1] flex items-center gap-1.5">
                <Sparkles className="h-3.5 w-3.5 text-[#60a5fa]" /> Global Default Target
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <label className="space-y-1">
                  <span className="text-[#94a3b8]">Default Provider</span>
                  <select
                    value={routing.default_provider}
                    onChange={(e) => {
                      const pid = e.target.value;
                      const firstModel =
                        providers.find((p) => p.id === pid)?.models[0]?.id ?? routing.default_model;
                      setRouting({ ...routing, default_provider: pid, default_model: firstModel });
                    }}
                    className="w-full rounded-lg border border-[#2c3b5e] bg-[#0d1322] px-2.5 py-2 text-[#f1f5f9]"
                  >
                    {providers.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.id} ({p.enabled ? "enabled" : "disabled"})
                      </option>
                    ))}
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-[#94a3b8]">Default Model</span>
                  <input
                    value={routing.default_model}
                    onChange={(e) => setRouting({ ...routing, default_model: e.target.value })}
                    className="w-full rounded-lg border border-[#2c3b5e] bg-[#0d1322] px-2.5 py-2 font-mono text-[#f1f5f9]"
                  />
                </label>
              </div>
              <label className="flex items-center justify-between gap-3 rounded-lg border border-[#1a243b] bg-[#0d1322] p-2.5 cursor-pointer">
                <div>
                  <div className="font-medium text-[#f1f5f9]">Enforce Data-Classification Policy</div>
                  <div className="text-[11px] text-[#64748b]">
                    Rejects routing confidential/restricted data to non-approved providers (HTTP 403).
                  </div>
                </div>
                <input
                  type="checkbox"
                  checked={routing.enforce_classification_policy}
                  onChange={(e) =>
                    setRouting({ ...routing, enforce_classification_policy: e.target.checked })
                  }
                  className="h-4 w-4 accent-[#7c3aed]"
                />
              </label>
            </div>

            {/* Simulator */}
            <div className="rounded-xl border border-[#1e2942] bg-[#090f1d] p-4 space-y-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-[#cbd5e1] flex items-center gap-1.5">
                  <FlaskConical className="h-3.5 w-3.5 text-[#34d399]" /> Test Resolution Decision
                </span>
                <Button size="sm" variant="ghost" onClick={() => void runSimulation()}>
                  Re-run
                </Button>
              </div>
              <div className="grid grid-cols-2 gap-2.5">
                <label className="space-y-1">
                  <span className="text-[#94a3b8]">Agent Role</span>
                  <select
                    value={simAgent}
                    onChange={(e) => setSimAgent(e.target.value)}
                    className="w-full rounded-lg border border-[#2c3b5e] bg-[#0d1322] px-2 py-1.5 text-[#f1f5f9]"
                  >
                    <option value="researcher_agent">researcher_agent</option>
                    <option value="architecture_agent">architecture_agent</option>
                    <option value="requirements_agent">requirements_agent</option>
                    <option value="reviewer_agent">reviewer_agent</option>
                    <option value="fact_checker_agent">fact_checker_agent</option>
                    <option value="technical_writer_agent">technical_writer_agent</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-[#94a3b8]">Data Classification</span>
                  <select
                    value={simClass}
                    onChange={(e) => setSimClass(e.target.value as DataClassification)}
                    className="w-full rounded-lg border border-[#2c3b5e] bg-[#0d1322] px-2 py-1.5 text-[#f1f5f9]"
                  >
                    {CLASSIFICATIONS.map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-[#94a3b8]">Profile Tier</span>
                  <select
                    value={simProfile}
                    onChange={(e) => setSimProfile(e.target.value)}
                    className="w-full rounded-lg border border-[#2c3b5e] bg-[#0d1322] px-2 py-1.5 text-[#f1f5f9]"
                  >
                    <option value="extraction_fast">extraction_fast</option>
                    <option value="reasoning_standard">reasoning_standard</option>
                    <option value="reasoning_high">reasoning_high</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-[#94a3b8]">User Override (optional)</span>
                  <select
                    value={simOverride}
                    onChange={(e) => setSimOverride(e.target.value)}
                    className="w-full rounded-lg border border-[#2c3b5e] bg-[#0d1322] px-2 py-1.5 text-[#f1f5f9]"
                  >
                    <option value="">(Use policy routing)</option>
                    {catalog.map((m) => (
                      <option
                        key={`${m.provider_id}::${m.model_id}`}
                        value={`${m.provider_id}::${m.model_id}`}
                      >
                        {m.provider_id} / {m.model_id}
                      </option>
                    ))}
                    {Object.entries(discoveredMap).flatMap(([pid, info]) =>
                      info.models
                        .filter(
                          (m) =>
                            !catalog.some(
                              (c) => c.provider_id === pid && c.model_id === m.id
                            )
                        )
                        .map((m) => (
                          <option key={`${pid}::${m.id}`} value={`${pid}::${m.id}`}>
                            {pid} / {m.id} (discovered)
                          </option>
                        ))
                    )}
                  </select>
                </label>
              </div>

              {simResult && (
                <div className="rounded-lg border border-[#10b981]/35 bg-[#10b981]/10 p-2.5 flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="font-mono text-[#a7f3d0] font-semibold">
                      {simResult.provider_id} → {simResult.model}
                    </div>
                    <div className="text-[11px] text-[#6ee7b7]/80">
                      Won via <span className="font-mono">{simResult.resolution_source}</span> ({simResult.provider_type})
                    </div>
                  </div>
                  <Pill tone="emerald">Allowed</Pill>
                </div>
              )}
              {simError && (
                <div className="rounded-lg border border-[#ef4444]/40 bg-[#ef4444]/10 p-2.5 flex items-center gap-2 text-[#fecaca]">
                  <XCircle className="h-4 w-4 shrink-0" />
                  <span className="text-[11px]">{simError}</span>
                </div>
              )}
            </div>
          </div>
        </Card>
      )}

      {/* Provider Cards Grid */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
        {providers.map((p) => {
          const testRes = testResults[p.id];
          const disc = discoveredMap[p.id];
          return (
            <Card key={p.id} className="flex flex-col justify-between gap-4 p-4">
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-semibold text-[#f1f5f9] truncate">
                        {p.name || p.id}
                      </span>
                    </div>
                    <p className="font-mono text-[10px] text-[#60a5fa] mt-0.5">
                      {p.id} · {p.provider_type}
                    </p>
                  </div>
                  <button
                    onClick={() => void toggleProvider(p)}
                    aria-label={`Toggle ${p.id}`}
                    className={`h-5 w-9 rounded-full p-0.5 transition-colors cursor-pointer shrink-0 ${
                      p.enabled ? "bg-[#2563eb]" : "bg-[#23314f]"
                    }`}
                  >
                    <span
                      className={`block h-4 w-4 rounded-full bg-white transition-transform ${
                        p.enabled ? "translate-x-4" : "translate-x-0"
                      }`}
                    />
                  </button>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  <Pill tone={p.auth_type === "none" ? "emerald" : "slate"}>
                    <KeyRound className="h-3 w-3" />
                    {p.auth_type === "none" ? "Keyless" : p.auth_type}
                  </Pill>
                  <Pill tone="blue">{p.models.length} models</Pill>
                  {p.has_secret_ref && p.secret_ref && (
                    <Pill tone="slate">{p.secret_ref}</Pill>
                  )}
                </div>

                {p.base_url && (
                  <p className="font-mono text-[10px] text-[#64748b] truncate">
                    {p.base_url}
                  </p>
                )}

                <div className="space-y-1">
                  <p className="text-[10px] uppercase tracking-wider text-[#475569]">
                    Allowed Classifications
                  </p>
                  <div className="flex flex-wrap gap-1">
                    {p.allowed_classifications.map((c) => (
                      <span
                        key={c}
                        className={`rounded px-1.5 py-0.5 text-[10px] font-medium border ${
                          c === "restricted"
                            ? "border-[#7c3aed]/35 bg-[#7c3aed]/12 text-[#c4b5fd]"
                            : c === "confidential"
                            ? "border-[#3b82f6]/30 bg-[#3b82f6]/10 text-[#93c5fd]"
                            : "border-[#1e2942] bg-[#0a0f1c] text-[#94a3b8]"
                        }`}
                      >
                        {c}
                      </span>
                    ))}
                  </div>
                </div>

                {testRes && (
                  <div
                    className={`rounded-lg border px-2.5 py-2 text-[11px] ${
                      testRes.ok
                        ? "border-[#10b981]/35 bg-[#10b981]/10 text-[#a7f3d0]"
                        : "border-[#f59e0b]/35 bg-[#f59e0b]/10 text-[#fde68a]"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 font-medium">
                      <span>{testRes.ok ? "Connection Ready" : "Not Reachable / Unconfigured"}</span>
                      {testRes.latency_ms != null && (
                        <span className="font-mono">{testRes.latency_ms}ms</span>
                      )}
                    </div>
                    <p className="mt-0.5 opacity-90">{testRes.message}</p>
                  </div>
                )}

                {disc && (
                  <div className="rounded-lg border border-[#1e2942] bg-[#0a0f1c] p-2.5 space-y-1.5">
                    <div className="flex items-center justify-between text-[10px] text-[#94a3b8]">
                      <span>Models ({disc.models.length}) · click to set default</span>
                      <span className="font-mono text-[#60a5fa]">{disc.source}</span>
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {(expandedDiscovered[p.id] ? disc.models : disc.models.slice(0, 8)).map((m) => {
                        const isActiveDefault =
                          routing?.default_provider === p.id && routing?.default_model === m.id;
                        return (
                          <button
                            key={m.id}
                            type="button"
                            disabled={savingRouting || !routing}
                            onClick={() => void handleSelectDiscoveredModel(p.id, m.id)}
                            title={`Click to set ${p.id} / ${m.id} as global default & simulate`}
                            className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 font-mono text-[10px] border transition cursor-pointer disabled:opacity-50 ${
                              isActiveDefault
                                ? "border-[#10b981]/60 bg-[#10b981]/15 text-[#a7f3d0]"
                                : "border-[#25324f] bg-[#141c30] text-[#cbd5e1] hover:border-[#3b82f6] hover:text-white"
                            }`}
                          >
                            {isActiveDefault && <CheckCircle2 className="h-2.5 w-2.5 text-[#34d399]" />}
                            {m.id}
                          </button>
                        );
                      })}
                      {disc.models.length > 8 && (
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedDiscovered((prev) => ({ ...prev, [p.id]: !prev[p.id] }))
                          }
                          className="text-[10px] text-[#60a5fa] hover:underline cursor-pointer px-1"
                        >
                          {expandedDiscovered[p.id]
                            ? "Show less"
                            : `+${disc.models.length - 8} more`}
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </div>

              <div className="flex items-center gap-2 border-t border-[#1a243b] pt-3">
                <Button
                  size="sm"
                  variant="secondary"
                  className="flex-1"
                  disabled={testingId === p.id}
                  onClick={() => void handleTest(p.id)}
                >
                  <ShieldCheck className="h-3 w-3" />
                  {testingId === p.id ? "Testing…" : "Test"}
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  className="flex-1"
                  disabled={discoveringId === p.id}
                  onClick={() => void handleDiscover(p.id)}
                >
                  <Search className="h-3 w-3" />
                  {discoveringId === p.id ? "Scanning…" : "Discover"}
                </Button>
              </div>
            </Card>
          );
        })}
      </div>

      {/* Add Provider Modal */}
      {addOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-sm"
            onClick={() => setAddOpen(false)}
          />
          <form
            onSubmit={handleCreateProvider}
            className="relative z-10 w-full max-w-lg rounded-2xl border border-[#2c3b5e] bg-[#0d1322] p-5 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-[#f1f5f9]">
                  Add AI Model Provider
                </h3>
                <p className="text-xs text-[#64748b]">
                  Start from a preset or configure any OpenAI-compatible gateway.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setAddOpen(false)}
                className="rounded-lg p-1 text-[#94a3b8] hover:bg-[#141c30]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="flex flex-wrap gap-1.5">
              {PRESET_TEMPLATES.map((tpl) => (
                <button
                  key={tpl.id}
                  type="button"
                  onClick={() => {
                    setNewId(tpl.id);
                    setNewName(tpl.label);
                    setNewType(tpl.provider_type);
                    setNewBaseUrl(tpl.base_url);
                    setNewAuthType(tpl.auth_type);
                    setNewSecretRef(tpl.secret_ref);
                    setNewModelId(tpl.model_id);
                    setNewClasses(tpl.classifications);
                  }}
                  className="rounded-md border border-[#25324f] bg-[#10182b] px-2 py-1 text-[11px] text-[#93c5fd] hover:border-[#3b82f6] cursor-pointer"
                >
                  {tpl.label}
                </button>
              ))}
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 text-xs">
              <label className="space-y-1">
                <span className="text-[#94a3b8]">Provider ID</span>
                <input
                  required
                  placeholder="ollama-workstation"
                  value={newId}
                  onChange={(e) => setNewId(e.target.value)}
                  className="w-full rounded-lg border border-[#2c3b5e] bg-[#090f1d] px-2.5 py-2 font-mono text-[#f1f5f9]"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[#94a3b8]">Display Name</span>
                <input
                  placeholder="Local Ollama"
                  value={newName}
                  onChange={(e) => setNewName(e.target.value)}
                  className="w-full rounded-lg border border-[#2c3b5e] bg-[#090f1d] px-2.5 py-2 text-[#f1f5f9]"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[#94a3b8]">Provider Type</span>
                <select
                  value={newType}
                  onChange={(e) => setNewType(e.target.value)}
                  className="w-full rounded-lg border border-[#2c3b5e] bg-[#090f1d] px-2.5 py-2 text-[#f1f5f9]"
                >
                  <option value="ollama">ollama</option>
                  <option value="openrouter">openrouter</option>
                  <option value="azure_foundry">azure_foundry</option>
                  <option value="azure_openai">azure_openai</option>
                  <option value="copilot_sdk">copilot_sdk</option>
                  <option value="litellm">litellm</option>
                  <option value="openai_compatible">openai_compatible</option>
                </select>
              </label>
              <label className="space-y-1">
                <span className="text-[#94a3b8]">Auth Type</span>
                <select
                  value={newAuthType}
                  onChange={(e) => setNewAuthType(e.target.value)}
                  className="w-full rounded-lg border border-[#2c3b5e] bg-[#090f1d] px-2.5 py-2 text-[#f1f5f9]"
                >
                  <option value="none">none (keyless)</option>
                  <option value="bearer">bearer</option>
                  <option value="api_key">api_key</option>
                  <option value="env_token">env_token</option>
                  <option value="managed_identity">managed_identity</option>
                </select>
              </label>
              <label className="space-y-1 sm:col-span-2">
                <span className="text-[#94a3b8]">Base URL</span>
                <input
                  placeholder="http://localhost:11434/v1"
                  value={newBaseUrl}
                  onChange={(e) => setNewBaseUrl(e.target.value)}
                  className="w-full rounded-lg border border-[#2c3b5e] bg-[#090f1d] px-2.5 py-2 font-mono text-[#f1f5f9]"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[#94a3b8]">Secret Reference (never raw keys)</span>
                <input
                  placeholder="env://MY_PROVIDER_KEY"
                  value={newSecretRef}
                  onChange={(e) => setNewSecretRef(e.target.value)}
                  className="w-full rounded-lg border border-[#2c3b5e] bg-[#090f1d] px-2.5 py-2 font-mono text-[#f1f5f9]"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[#94a3b8]">Initial Model ID</span>
                <input
                  required
                  placeholder="qwen2.5:14b"
                  value={newModelId}
                  onChange={(e) => setNewModelId(e.target.value)}
                  className="w-full rounded-lg border border-[#2c3b5e] bg-[#090f1d] px-2.5 py-2 font-mono text-[#f1f5f9]"
                />
              </label>
            </div>

            <div className="space-y-1.5 text-xs">
              <span className="text-[#94a3b8]">Allowed Data Classifications</span>
              <div className="flex flex-wrap gap-2">
                {CLASSIFICATIONS.map((c) => {
                  const active = newClasses.includes(c);
                  return (
                    <button
                      key={c}
                      type="button"
                      onClick={() =>
                        setNewClasses((prev) =>
                          prev.includes(c) ? prev.filter((x) => x !== c) : [...prev, c]
                        )
                      }
                      className={`rounded-md border px-2.5 py-1 text-[11px] cursor-pointer ${
                        active
                          ? "border-[#3b82f6] bg-[#172544] text-[#93c5fd]"
                          : "border-[#1e2942] bg-[#090f1d] text-[#64748b]"
                      }`}
                    >
                      {c}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2 border-t border-[#1e2942]">
              <Button type="button" variant="secondary" onClick={() => setAddOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={creating}>
                {creating ? "Adding…" : "Add Provider"}
              </Button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
