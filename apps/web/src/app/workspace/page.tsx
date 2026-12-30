"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Cpu,
  Layers,
  Loader2,
  Network,
  Pause,
  Play,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Square,
} from "lucide-react";
import {
  Button,
  Card,
  PageHeader,
  Pill,
  RunStatusPill,
  SourceBadge,
} from "@/components/ui/primitives";
import { PRODUCTS } from "@/lib/mock-data/apila-data";
import { OperatingMode, RunStatus, SourceType } from "@/types/apila";
import { useIntel } from "@/components/shell/intel-context";
import {
  ApiProduct,
  ApiRun,
  ApiWorkflow,
  cancelRun,
  createRun,
  DataClassification,
  executeRun,
  fetchModelCatalog,
  fetchProducts,
  fetchRuns,
  fetchWorkflows,
  InvestigationMode,
  ModelCatalogItem,
  ModelResolveResult,
  pauseRun,
  resolveModelTarget,
  resumeRun,
} from "@/lib/api-client";

const MODES: { id: OperatingMode; title: string; desc: string }[] = [
  {
    id: "assisted",
    title: "Assisted",
    desc: "Ask before moving between major stages.",
  },
  {
    id: "autonomous_research",
    title: "Autonomous Research",
    desc: "Research, cross-check, and draft automatically.",
  },
  {
    id: "governed_autonomous_publishing",
    title: "Safe Publishing (Recommended)",
    desc: "Drafts are automatic; official Confluence publishing still requires human sign-off.",
  },
];

const INVESTIGATION_TIERS: {
  id: InvestigationMode;
  title: string;
  badge: string;
  desc: string;
}[] = [
  {
    id: "auto",
    title: "Auto (Smart)",
    badge: "Recommended",
    desc: "Starts fast and digs deeper automatically when conflicts or gaps appear.",
  },
  {
    id: "single_pass",
    title: "Quick Scan",
    badge: "Fastest",
    desc: "Single pass for routine checks and small products.",
  },
  {
    id: "iterative",
    title: "Multi-Hop",
    badge: "Native SDK",
    desc: "Follows cross-doc references across multiple steps safely.",
  },
  {
    id: "deep",
    title: "Deep Investigation",
    badge: "Thorough",
    desc: "Maximum depth with automatic fallback if optional deepagents isn't installed.",
  },
];

function asRunStatus(status: string): RunStatus {
  const allowed: RunStatus[] = [
    "pending",
    "running",
    "paused",
    "awaiting_approval",
    "completed",
    "completed_with_warnings",
    "failed",
    "cancelled",
  ];
  return allowed.includes(status as RunStatus) ? (status as RunStatus) : "pending";
}

function WorkspaceInner() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const initialWorkflow = searchParams.get("workflow") ?? "full_dossier";

  const {
    setActiveRunStatus,
    setLatestRunCode,
    selectedProductCode,
    setSelectedProductCode,
    pushToast,
    backendState,
    authReady,
  } = useIntel();

  const [apiProducts, setApiProducts] = useState<ApiProduct[]>([]);
  const [showTestFixtures] = useState(false);
  const [workflows, setWorkflows] = useState<ApiWorkflow[]>([]);
  const [recentRuns, setRecentRuns] = useState<ApiRun[]>([]);
  const [catalog, setCatalog] = useState<ModelCatalogItem[]>([]);

  const productCode = selectedProductCode;
  const setProductCode = setSelectedProductCode;
  const [selectedSources, setSelectedSources] = useState<SourceType[]>([
    "confluence",
    "jira",
    "sharepoint",
    "github",
    "api",
  ]);
  const [advancedOpen, setAdvancedOpen] = useState(initialWorkflow === "deep_research");
  const [workflowId, setWorkflowId] = useState(initialWorkflow);
  const [investigationMode, setInvestigationMode] = useState<InvestigationMode>(
    initialWorkflow === "deep_research" ? "deep" : "auto"
  );
  const [classification, setClassification] = useState<DataClassification>("internal");
  const [modelOverride, setModelOverride] = useState("");
  const [resolvedPreview, setResolvedPreview] = useState<ModelResolveResult | null>(null);
  const [resolveError, setResolveError] = useState<string | null>(null);

  const [depthYears, setDepthYears] = useState(5);
  const [mode, setMode] = useState<OperatingMode>("governed_autonomous_publishing");
  const [costBudget, setCostBudget] = useState(6);
  const [objectives, setObjectives] = useState(
    "Reconstruct historical architecture, flag contradictions and undocumented changes, and list missing evidence."
  );

  const [launching, setLaunching] = useState(false);
  const [activeLiveRun, setActiveLiveRun] = useState<ApiRun | null>(null);

  const loadWorkspaceData = useCallback(async () => {
    if (backendState !== "live" || !authReady) return;
    try {
      const [prods, wfs, runs] = await Promise.all([
        fetchProducts(),
        fetchWorkflows(),
        fetchRuns(),
      ]);
      setApiProducts(prods);
      setWorkflows(wfs);
      setRecentRuns(runs.slice(0, 6));
      if (runs.length > 0) {
        setLatestRunCode(runs[0].run_code);
        setActiveLiveRun((prev) => prev ?? runs[0]);
      }
      if (prods.length > 0 && !prods.some((p) => p.code === productCode)) {
        const preferred = prods.find((p) => !p.code.startsWith("TST-")) ?? prods[0];
        setProductCode(preferred.code);
      }
    } catch {
      // gracefully keep defaults
    }
  }, [backendState, authReady, productCode, setLatestRunCode, setProductCode]);

  useEffect(() => {
    const id = window.setTimeout(() => {
      void loadWorkspaceData();
    }, 0);
    return () => window.clearTimeout(id);
  }, [loadWorkspaceData]);

  useEffect(() => {
    if (backendState !== "live" || !authReady) return;
    let cancelled = false;
    fetchModelCatalog({ classification, enabled_only: true })
      .then((res) => {
        if (!cancelled) setCatalog(res.models);
      })
      .catch(() => {});

    const [ovProv, ovModel] = modelOverride ? modelOverride.split("::") : [null, null];
    resolveModelTarget({
      agent_id: "researcher_agent",
      model_profile: "reasoning_high",
      data_classification: classification,
      override: ovProv && ovModel ? { provider_id: ovProv, model: ovModel } : null,
    })
      .then((r) => {
        if (!cancelled) {
          setResolvedPreview(r);
          setResolveError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setResolvedPreview(null);
          setResolveError((err as Error).message);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [backendState, authReady, classification, modelOverride]);

  const toggleSource = (s: SourceType) => {
    setSelectedSources((prev) =>
      prev.includes(s)
        ? prev.length > 1
          ? prev.filter((x) => x !== s)
          : prev
        : [...prev, s]
    );
  };

  const visibleProducts = apiProducts.length
    ? apiProducts.filter((p) => showTestFixtures || !p.code.startsWith("TST-"))
    : PRODUCTS.map((p) => ({
        id: p.id,
        code: p.code,
        name: p.name,
        indexed_docs: p.indexedDocs,
      }));

  const handleLaunchRun = async () => {
    if (backendState !== "live") {
      setActiveRunStatus("running");
      pushToast("Simulated research run started (demo mode)", "info");
      return;
    }
    setLaunching(true);
    try {
      const created = await createRun({
        product_code: productCode,
        operating_mode: mode,
        trigger_type: "manual",
        cost_usd_budget: costBudget,
        scope_config: {
          sources: selectedSources,
          historical_depth_years: depthYears,
          objectives,
          workflow_id: workflowId,
          investigation_mode: investigationMode,
          data_classification: classification,
          model_override: modelOverride || null,
        },
      });
      setActiveLiveRun(created);
      setLatestRunCode(created.run_code);
      setActiveRunStatus("running");
      pushToast(`Started ${created.run_code} for ${productCode} — opening live tracker…`, "success");

      // Fire execution non-blocking and immediately show live progress (consistent with Quick Setup Wizard)
      void executeRun(created.run_code, {
        workflow_id: workflowId,
        investigation_mode: investigationMode,
        deep_mode: investigationMode === "deep",
      }).catch(() => {
        // Live run page polls & surfaces status or failure directly
      });
      router.push(`/runs/${created.run_code}`);
    } catch (err) {
      pushToast(`Run failed: ${(err as Error).message}`, "error");
    } finally {
      setLaunching(false);
    }
  };

  const handleControl = async (action: "pause" | "resume" | "cancel") => {
    if (!activeLiveRun || backendState !== "live") {
      setActiveRunStatus(
        action === "pause" ? "paused" : action === "cancel" ? "cancelled" : "running"
      );
      pushToast(`Run ${action} simulated (demo mode)`, "info");
      return;
    }
    try {
      const updated =
        action === "pause"
          ? await pauseRun(activeLiveRun.run_code)
          : action === "resume"
          ? await resumeRun(activeLiveRun.run_code)
          : await cancelRun(activeLiveRun.run_code);
      setActiveLiveRun(updated);
      setActiveRunStatus(asRunStatus(updated.status));
      pushToast(`${updated.run_code} → ${updated.status}`, "info");
    } catch (err) {
      pushToast(`${action} failed: ${(err as Error).message}`, "error");
    }
  };

  const selectedWorkflow = workflows.find((w) => w.workflow_id === workflowId);
  const canControlActive =
    activeLiveRun &&
    !["completed", "completed_with_warnings", "cancelled"].includes(
      activeLiveRun.status
    );

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Research Launcher"
        title="Start Product Research"
        description="Choose which sources to read for your active product and start a run. Extra options stay tucked under Advanced Settings."
        actions={
          <>
            <Link href={`/products/${encodeURIComponent(productCode)}/sources`}>
              <Button variant="secondary">
                <Layers className="h-3.5 w-3.5" aria-hidden="true" /> Manage Sources
              </Button>
            </Link>
            {activeLiveRun && (
              <Link href={`/runs/${activeLiveRun.run_code}`}>
                <Button variant="outline">
                  <Network className="h-3.5 w-3.5" aria-hidden="true" /> Latest Run
                </Button>
              </Link>
            )}
          </>
        }
      />

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        {/* Clean 2-Step Launcher Card (uses top-bar product switcher — no duplicated select!) */}
        <Card className="xl:col-span-2 space-y-5">
          {/* Active Product Banner */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#25324f] bg-[#0a0f1c] px-4 py-3">
            <div className="min-w-0">
              <p className="text-[10px] font-semibold uppercase tracking-[0.12em] text-[#64748b]">
                Active Product (switch anytime in top bar)
              </p>
              <p className="mt-0.5 text-sm font-semibold text-[#f1f5f9] truncate">
                <span className="font-mono text-[#60a5fa] mr-2">{productCode}</span>
                {visibleProducts.find((p) => p.code === productCode)?.name ?? ""}
              </p>
            </div>
            <Link
              href={`/products/${encodeURIComponent(productCode)}/sources`}
              className="text-xs font-medium text-[#60a5fa] hover:underline whitespace-nowrap"
            >
              Configure spaces &amp; repos →
            </Link>
          </div>

          {/* Step 2: Sources (now strictly enforced in SQL discovery!) */}
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <label className="text-sm font-semibold text-[#f1f5f9]">
                2. Which sources should APILA read?
              </label>
              <span className="text-[11px] text-[#6ee7b7]">
                Enforced during discovery ({selectedSources.length} selected)
              </span>
            </div>
            <div className="flex flex-wrap gap-2">
              {(["confluence", "jira", "sharepoint", "github", "api", "upload"] as SourceType[]).map(
                (s) => {
                  const active = selectedSources.includes(s);
                  return (
                    <button
                      key={s}
                      type="button"
                      onClick={() => toggleSource(s)}
                      className={`rounded-lg border px-2.5 py-2 transition cursor-pointer ${
                        active
                          ? "border-[#3b82f6] bg-[#172544] shadow-sm"
                          : "border-[#1e2942] bg-[#0a0f1c] opacity-50 hover:opacity-85"
                      }`}
                    >
                      <SourceBadge type={s} />
                    </button>
                  );
                }
              )}
            </div>
            <p className="text-[11px] text-[#64748b]">
              Tip: Select only <span className="text-[#93c5fd]">Confluence</span> today — or manage{" "}
              <Link
                href={`/products/${encodeURIComponent(productCode)}/sources`}
                className="text-[#60a5fa] underline-offset-2 hover:underline"
              >
                many spaces, Jira projects, SharePoint libraries &amp; GitHub repos by era →
              </Link>
            </p>
          </div>

          {/* Step 3: Primary CTA Bar + Resolved AI Summary */}
          <div className="rounded-xl border border-[#25324f] bg-[#090f1d] p-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-1 text-xs min-w-0">
              <div className="font-semibold text-[#e2e8f0]">
                3. Ready to run{" "}
                <span className="text-[#60a5fa]">
                  {workflowId === "deep_research"
                    ? "Deep Investigation"
                    : workflowId === "drift_check"
                    ? "Quick Drift Check"
                    : "Full Dossier"}
                </span>
              </div>
              {resolvedPreview ? (
                <div className="text-[11px] text-[#6ee7b7] truncate">
                  <CheckCircle2 className="inline h-3 w-3 mr-1" />
                  AI: <span className="font-mono">{resolvedPreview.provider_id} / {resolvedPreview.model}</span> · Policy approved
                </div>
              ) : resolveError ? (
                <div className="text-[11px] text-[#fca5a5]">
                  Policy blocked: {resolveError}
                </div>
              ) : (
                <div className="text-[11px] text-[#64748b]">
                  Uses your default configured AI model and safety guardrails.
                </div>
              )}
            </div>
            <Button
              className="py-2.5 px-5 text-sm font-semibold shrink-0"
              disabled={launching || Boolean(resolveError)}
              onClick={() => void handleLaunchRun()}
            >
              {launching ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" /> Researching…
                </>
              ) : (
                <>
                  <Play className="h-4 w-4" /> Research Product
                </>
              )}
            </Button>
          </div>

          {/* Progressive Disclosure Accordion */}
          <div className="border-t border-[#1e2942] pt-4">
            <button
              type="button"
              onClick={() => setAdvancedOpen((v) => !v)}
              className="flex w-full items-center justify-between rounded-lg border border-[#1e2942] bg-[#0a0f1c] px-3.5 py-2.5 text-xs font-medium text-[#cbd5e1] hover:border-[#2c3b5e] hover:text-white cursor-pointer"
            >
              <span className="inline-flex items-center gap-2">
                <SlidersHorizontal className="h-3.5 w-3.5 text-[#a78bfa]" />
                Advanced Settings (Depth, AI Model, Budget, Privacy &amp; Mode)
              </span>
              {advancedOpen ? (
                <ChevronUp className="h-4 w-4 text-[#64748b]" />
              ) : (
                <ChevronDown className="h-4 w-4 text-[#64748b]" />
              )}
            </button>

            {advancedOpen && (
              <div className="mt-4 space-y-5">
                {/* Workflow Preset */}
                <div className="space-y-2">
                  <label className="text-xs font-semibold text-[#e2e8f0] block">
                    Workflow Type
                  </label>
                  <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3">
                    {[
                      {
                        id: "full_dossier",
                        label: "Full Dossier",
                        meta: "19 agents · 10 stages",
                        desc: "Complete evidence-backed architecture dossier.",
                      },
                      {
                        id: "deep_research",
                        label: "Deep Investigation",
                        meta: "19 agents · Thorough",
                        desc: "Multi-hop investigation with MCP & native fallback.",
                      },
                      {
                        id: "drift_check",
                        label: "Quick Drift Check",
                        meta: "Fast delta scan",
                        desc: "Check recent changes, conflicts & missing docs.",
                      },
                    ].map((wf) => (
                      <button
                        key={wf.id}
                        type="button"
                        onClick={() => {
                          setWorkflowId(wf.id);
                          if (wf.id === "deep_research") setInvestigationMode("deep");
                        }}
                        className={`rounded-xl border p-3 text-left transition cursor-pointer ${
                          workflowId === wf.id
                            ? "border-[#3b82f6] bg-[#13213f]"
                            : "border-[#1e2942] bg-[#0a0f1c] hover:border-[#2c3b5e]"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-xs font-semibold text-[#f1f5f9]">
                            {wf.label}
                          </span>
                          {wf.id === "deep_research" && (
                            <Sparkles className="h-3.5 w-3.5 text-[#a78bfa]" />
                          )}
                        </div>
                        <p className="mt-0.5 font-mono text-[10px] text-[#60a5fa]">
                          {wf.meta}
                        </p>
                        <p className="mt-1 text-[11px] leading-snug text-[#94a3b8]">
                          {wf.desc}
                        </p>
                      </button>
                    ))}
                  </div>
                  {selectedWorkflow && (
                    <p className="text-[11px] text-[#64748b]">
                      Blueprint: <span className="font-mono text-[#94a3b8]">{selectedWorkflow.workflow_id}@{selectedWorkflow.version}</span> · {selectedWorkflow.stages.length} stages
                    </p>
                  )}
                </div>

                {/* Investigation Tier */}
                <div className="space-y-2">
                  <div className="flex items-center gap-2">
                    <Layers className="h-3.5 w-3.5 text-[#a78bfa]" />
                    <label className="text-xs font-semibold text-[#e2e8f0]">
                      Research Depth
                    </label>
                  </div>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                    {INVESTIGATION_TIERS.map((t) => (
                      <button
                        key={t.id}
                        type="button"
                        onClick={() => setInvestigationMode(t.id)}
                        className={`rounded-lg border p-2.5 text-left transition cursor-pointer ${
                          investigationMode === t.id
                            ? "border-[#7c3aed] bg-[#1c1636]"
                            : "border-[#1e2942] bg-[#0a0f1c] hover:border-[#2c3b5e]"
                        }`}
                      >
                        <div className="text-[11px] font-semibold text-[#f1f5f9]">
                          {t.title}
                        </div>
                        <div className="font-mono text-[10px] text-[#a78bfa] mt-0.5">
                          {t.badge}
                        </div>
                        <p className="mt-1 text-[10px] leading-snug text-[#94a3b8]">
                          {t.desc}
                        </p>
                      </button>
                    ))}
                  </div>
                </div>

                {/* Data Privacy + Model Override */}
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 rounded-xl border border-[#1e2942] bg-[#090f1d] p-4">
                  <label className="space-y-1.5 text-xs">
                    <span className="font-medium text-[#cbd5e1] flex items-center gap-1.5">
                      <ShieldCheck className="h-3.5 w-3.5 text-[#34d399]" /> Data Sensitivity
                    </span>
                    <select
                      value={classification}
                      onChange={(e) => {
                        setClassification(e.target.value as DataClassification);
                        setModelOverride("");
                      }}
                      className="w-full rounded-lg border border-[#2c3b5e] bg-[#0d1322] px-2.5 py-2 text-[#f1f5f9]"
                    >
                      <option value="public">public</option>
                      <option value="internal">internal (default)</option>
                      <option value="confidential">confidential</option>
                      <option value="restricted">restricted (local/approved only)</option>
                    </select>
                  </label>

                  <div className="space-y-1.5 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-medium text-[#cbd5e1] flex items-center gap-1.5">
                        <Cpu className="h-3.5 w-3.5 text-[#60a5fa]" /> Model Override
                      </span>
                      <Link href="/models" className="text-[10px] text-[#60a5fa] hover:underline">
                        Discover tags →
                      </Link>
                    </div>
                    <select
                      value={
                        catalog.some((m) => `${m.provider_id}::${m.model_id}` === modelOverride)
                          ? modelOverride
                          : ""
                      }
                      onChange={(e) => setModelOverride(e.target.value)}
                      className="w-full rounded-lg border border-[#2c3b5e] bg-[#0d1322] px-2.5 py-2 text-[#f1f5f9]"
                    >
                      <option value="">(Use default policy)</option>
                      {catalog.map((m) => (
                        <option
                          key={`${m.provider_id}::${m.model_id}`}
                          value={`${m.provider_id}::${m.model_id}`}
                        >
                          {m.provider_id} / {m.display_name || m.model_id}
                        </option>
                      ))}
                    </select>
                    <input
                      value={modelOverride}
                      onChange={(e) => setModelOverride(e.target.value)}
                      placeholder="Or provider::model (e.g. ollama-local::qwen3:8b)"
                      className="w-full rounded-lg border border-[#1e2942] bg-[#0a0f1c] px-2.5 py-1.5 font-mono text-[11px] text-[#cbd5e1] placeholder:text-[#475569] focus:border-[#3b82f6] focus:outline-none"
                    />
                  </div>
                </div>

                {/* Sliders */}
                <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                  <div>
                    <div className="flex justify-between text-xs mb-1">
                      <span className="font-medium text-[#cbd5e1]">History Lookback</span>
                      <span className="font-mono text-[#60a5fa] tabular-nums">
                        {depthYears} years
                      </span>
                    </div>
                    <input
                      type="range"
                      min={1}
                      max={8}
                      value={depthYears}
                      onChange={(e) => setDepthYears(Number(e.target.value))}
                      className="w-full accent-[#3b82f6]"
                    />
                  </div>
                  <div>
                    <div className="flex justify-between text-xs mb-1">
                      <span className="font-medium text-[#cbd5e1]">Cost Budget Cap</span>
                      <span className="font-mono text-[#c4b5fd] tabular-nums">
                        ${costBudget.toFixed(2)} USD
                      </span>
                    </div>
                    <input
                      type="range"
                      min={2}
                      max={20}
                      value={costBudget}
                      onChange={(e) => setCostBudget(Number(e.target.value))}
                      className="w-full accent-[#7c3aed]"
                    />
                  </div>
                </div>

                {/* Operating Mode */}
                <div className="grid grid-cols-1 gap-2.5 md:grid-cols-3">
                  {MODES.map((m) => (
                    <button
                      key={m.id}
                      type="button"
                      onClick={() => setMode(m.id)}
                      className={`rounded-lg border p-3 text-left transition cursor-pointer ${
                        mode === m.id
                          ? "border-[#3b82f6] bg-[#13213f]"
                          : "border-[#1e2942] bg-[#0a0f1c] hover:border-[#2c3b5e]"
                      }`}
                    >
                      <div className="text-xs font-semibold text-[#f1f5f9]">{m.title}</div>
                      <p className="mt-1 text-[10px] leading-snug text-[#94a3b8]">{m.desc}</p>
                    </button>
                  ))}
                </div>

                <div>
                  <label className="text-xs font-medium text-[#cbd5e1] block mb-1.5">
                    Custom Research Notes (Optional)
                  </label>
                  <textarea
                    rows={2}
                    value={objectives}
                    onChange={(e) => setObjectives(e.target.value)}
                    className="w-full rounded-lg border border-[#2c3b5e] bg-[#0a0f1c] p-2.5 text-xs leading-relaxed text-[#e2e8f0] focus:border-[#3b82f6] focus:outline-none"
                  />
                </div>
              </div>
            )}
          </div>
        </Card>

        {/* Side Column: Recent Runs & Safe Controls */}
        <div className="space-y-4">
          <Card className="space-y-4 border-[#1e2942]">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-[#f1f5f9]">Active / Latest Run</h2>
              <Pill tone={backendState === "live" ? "emerald" : "amber"}>
                {backendState === "live" ? "Live API" : "Demo"}
              </Pill>
            </div>

            {activeLiveRun && (
              <div className="rounded-lg border border-[#1a243b] bg-[#0a0f1c] p-3 space-y-2 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <Link
                    href={`/runs/${activeLiveRun.run_code}`}
                    className="font-mono text-[#93c5fd] hover:underline truncate"
                  >
                    {activeLiveRun.run_code}
                  </Link>
                  <RunStatusPill status={asRunStatus(activeLiveRun.status)} />
                </div>
                <div className="flex justify-between text-[11px] text-[#64748b]">
                  <span>{activeLiveRun.product_code}</span>
                  <span>
                    {activeLiveRun.current_stage} ({activeLiveRun.progress_pct}%)
                  </span>
                </div>
              </div>
            )}

            {canControlActive && (
              <div className="grid grid-cols-3 gap-2">
                <Button variant="secondary" size="sm" onClick={() => void handleControl("pause")}>
                  <Pause className="h-3 w-3" /> Pause
                </Button>
                <Button variant="outline" size="sm" onClick={() => void handleControl("resume")}>
                  <RotateCcw className="h-3 w-3" /> Resume
                </Button>
                <Button variant="danger" size="sm" onClick={() => void handleControl("cancel")}>
                  <Square className="h-3 w-3" /> Cancel
                </Button>
              </div>
            )}

            <div className="rounded-lg border border-[#7c3aed]/30 bg-[#7c3aed]/10 p-3 text-[11px] text-[#ddd6fe]">
              <strong>Human Sign-Off Always Protected:</strong> Official Confluence pages are never overwritten without explicit human approval.
            </div>
          </Card>

          {recentRuns.length > 0 && (
            <Card className="space-y-3 p-4">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-[#94a3b8]">
                  Recent Runs
                </h3>
                <span className="font-mono text-[10px] text-[#64748b]">Live DB</span>
              </div>
              <div className="space-y-2">
                {recentRuns.map((r) => (
                  <Link
                    key={r.id}
                    href={`/runs/${r.run_code}`}
                    className="flex items-center justify-between gap-2 rounded-lg border border-[#1a243b] bg-[#0a0f1c] px-3 py-2 text-xs hover:border-[#3b82f6]/50 transition"
                  >
                    <div className="min-w-0">
                      <div className="font-mono text-[#93c5fd] truncate">{r.run_code}</div>
                      <div className="text-[10px] text-[#64748b]">
                        {r.product_code} · {r.progress_pct}%
                      </div>
                    </div>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <RunStatusPill status={asRunStatus(r.status)} />
                      <ArrowRight className="h-3 w-3 text-[#64748b]" />
                    </div>
                  </Link>
                ))}
              </div>
            </Card>
          )}
        </div>
      </div>
    </div>
  );
}

export default function ResearchWorkspacePage() {
  return (
    <Suspense
      fallback={
        <div className="p-8 text-xs text-[#94a3b8]">Loading research launcher…</div>
      }
    >
      <WorkspaceInner />
    </Suspense>
  );
}
