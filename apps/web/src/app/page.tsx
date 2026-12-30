"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  Cpu,
  DollarSign,
  FileCheck2,
  FolderGit2,
  Play,
  Plug,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import {
  Button,
  Card,
  EmptyState,
  LoadingSkeleton,
  MetricCard,
  PageHeader,
  Pill,
  RunStatusPill,
  SourceBadge,
} from "@/components/ui/primitives";
import {
  CONNECTORS,
  DRIFT_CHART_DATA,
  DRIFT_EVENTS,
  PRODUCTS,
  RESEARCH_RUNS,
} from "@/lib/mock-data/apila-data";
import { formatCurrency, formatDuration } from "@/lib/utils";
import { useIntel } from "@/components/shell/intel-context";
import { ALLOW_DEMO_FALLBACK } from "@/lib/runtime-flags";
import {
  ApiConnector,
  ApiRun,
  DashboardOverview,
  fetchConnectors,
  fetchDashboardOverview,
  fetchRuns,
} from "@/lib/api-client";
import { RunStatus } from "@/types/apila";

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

export default function ExecutiveDashboardPage() {
  const {
    backendState,
    authReady,
    latestDossierId,
    selectedProductCode,
    activeProduct,
    apiProducts,
    openConflictsCount,
    openGapsCount,
  } = useIntel();
  const [liveOverview, setLiveOverview] = useState<DashboardOverview | null>(null);
  const [liveRuns, setLiveRuns] = useState<ApiRun[] | null>(null);
  const [liveConnectors, setLiveConnectors] = useState<ApiConnector[] | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (backendState !== "live" || !authReady) return;
    let cancelled = false;
    const timer = window.setTimeout(() => {
      if (cancelled) return;
      setLoading(true);
      Promise.all([
        fetchDashboardOverview(),
        fetchRuns(),
        fetchConnectors().catch(() => [] as ApiConnector[]),
      ])
      .then(([ov, runs, conns]) => {
        if (!cancelled) {
          setLiveOverview(ov);
          setLiveRuns(runs);
          setLiveConnectors(conns);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setLiveOverview(null);
          setLiveRuns(null);
          setLiveConnectors(null);
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    }, 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [backendState, authReady]);

  const isLive = Boolean(liveOverview);
  const totalDocs =
    typeof activeProduct?.indexed_docs === "number"
      ? activeProduct.indexed_docs
      : liveOverview
      ? liveOverview.indexed_documents
      : ALLOW_DEMO_FALLBACK
      ? PRODUCTS.reduce((acc, p) => acc + p.indexedDocs, 0)
      : 0;
  const totalGaps =
    openGapsCount !== null
      ? openGapsCount
      : isLive
      ? apiProducts.reduce((acc, p) => acc + (p.open_gaps ?? 0), 0)
      : ALLOW_DEMO_FALLBACK
      ? PRODUCTS.reduce((acc, p) => acc + p.openGaps, 0)
      : 0;
  const criticalConflicts =
    openConflictsCount !== null
      ? openConflictsCount
      : isLive
      ? apiProducts.reduce((acc, p) => acc + (p.open_conflicts ?? 0), 0)
      : ALLOW_DEMO_FALLBACK
      ? PRODUCTS.reduce((acc, p) => acc + p.criticalConflicts, 0)
      : 0;
  const totalCost = liveOverview
    ? liveOverview.total_run_cost_usd
    : ALLOW_DEMO_FALLBACK
    ? RESEARCH_RUNS.reduce((acc, r) => acc + r.costUsd, 0)
    : 0;
  const avgDuration = liveRuns && liveRuns.length > 0
    ? Math.round(
        liveRuns.reduce((acc, r) => {
          const s = (r as unknown as { duration_sec?: number }).duration_sec ?? 0;
          return acc + s;
        }, 0) / Math.max(1, liveRuns.length)
      )
    : ALLOW_DEMO_FALLBACK
    ? Math.round(RESEARCH_RUNS.reduce((acc, r) => acc + r.durationSec, 0) / RESEARCH_RUNS.length)
    : 0;
  const healthyConnectors = liveOverview
    ? liveOverview.connectors_healthy
    : ALLOW_DEMO_FALLBACK
    ? CONNECTORS.filter((c) => c.status === "healthy").length
    : 0;
  const totalConnectors = liveOverview
    ? liveOverview.connectors_total
    : ALLOW_DEMO_FALLBACK
    ? CONNECTORS.length
    : 0;
  const activeRunsCount = liveOverview
    ? liveOverview.active_research_runs
    : ALLOW_DEMO_FALLBACK
    ? RESEARCH_RUNS.filter((r) => r.status === "running" || r.status === "awaiting_approval").length
    : 0;
  const agentsEnabledCount = liveOverview ? liveOverview.agents_enabled : 19;

  const scopedLiveRuns = liveRuns
    ? liveRuns.filter((r) => r.product_code === selectedProductCode)
    : null;
  const displayRuns =
    scopedLiveRuns && scopedLiveRuns.length > 0
      ? scopedLiveRuns.slice(0, 6)
      : liveRuns && liveRuns.length > 0
      ? liveRuns.slice(0, 6)
      : null;

  const studioHref = latestDossierId ? `/studio/${latestDossierId}` : "/studio/latest";

  const journeySteps = [
    {
      step: "01",
      title: "Connect Sources",
      desc: "Bind 1 or many Confluence spaces, Jira projects, SharePoint libraries & GitHub repos.",
      href: `/products/${encodeURIComponent(selectedProductCode)}/sources`,
      cta: "Manage Sources",
      icon: <FolderGit2 className="h-4 w-4 text-[#a78bfa]" aria-hidden="true" />,
      status: selectedProductCode,
    },
    {
      step: "02",
      title: "Run Research",
      desc: "Scan sources, reconstruct history, cross-check claims & draft the architecture.",
      href: "/workspace",
      cta: "Start Run",
      icon: <Play className="h-4 w-4 text-[#60a5fa]" aria-hidden="true" />,
      status: `${agentsEnabledCount} agents`,
    },
    {
      step: "03",
      title: "Resolve Issues",
      desc: "Review version contradictions, missing specs & flagged claims with citations.",
      href: "/conflicts",
      cta: "Review Queue",
      icon: <AlertTriangle className="h-4 w-4 text-[#fbbf24]" aria-hidden="true" />,
      status: `${criticalConflicts} ${criticalConflicts === 1 ? "conflict" : "conflicts"}`,
    },
    {
      step: "04",
      title: "Edit & Publish",
      desc: "Inspect the 22-section dossier, verify diagrams & approve Confluence drafts.",
      href: studioHref,
      cta: "Open Studio",
      icon: <FileCheck2 className="h-4 w-4 text-[#34d399]" aria-hidden="true" />,
      status: latestDossierId ? "Ready" : "No dossier yet",
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={activeProduct ? `${activeProduct.code} · ${activeProduct.name}` : selectedProductCode}
        title="Overview"
        description={
          isLive
            ? "Track research runs, open conflicts, documentation gaps, and dossier readiness for your active product."
            : "Preview workspace showing how APILA turns scattered product docs into a living, verified architecture dossier."
        }
        actions={
          <Link href="/workspace">
            <Button>
              <Play className="h-3.5 w-3.5" aria-hidden="true" /> New Research
            </Button>
          </Link>
        }
      />

      {/* Guided 4-Step User Journey */}
      <Card className="p-4 border-[#25324f] bg-gradient-to-r from-[#0e172a] via-[#0d1425] to-[#11172b]">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-[#60a5fa]" aria-hidden="true" />
            <span className="text-xs font-semibold uppercase tracking-[0.12em] text-[#e2e8f0]">
              How It Works · 4 Steps
            </span>
          </div>
          <Pill tone={isLive ? "emerald" : "slate"}>
            <CheckCircle2 className="h-3 w-3" aria-hidden="true" />
            {isLive ? "Live Data" : "Preview"}
          </Pill>
        </div>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-4">
          {journeySteps.map((s) => (
            <Link
              key={s.step}
              href={s.href}
              className="group rounded-xl border border-[#1e2942] bg-[#090f1d]/80 p-3.5 transition-all hover:border-[#3b82f6]/60 hover:bg-[#101a31]"
            >
              <div className="flex items-center justify-between gap-2 mb-2">
                <div className="flex items-center gap-2">
                  <span className="font-mono text-[10px] font-semibold text-[#64748b]">
                    {s.step}
                  </span>
                  {s.icon}
                </div>
                <span className="rounded bg-[#141c30] px-1.5 py-0.5 font-mono text-[10px] text-[#94a3b8]">
                  {s.status}
                </span>
              </div>
              <div className="text-xs font-semibold text-[#f1f5f9] group-hover:text-[#93c5fd] transition-colors">
                {s.title}
              </div>
              <p className="mt-1 text-[11px] leading-snug text-[#94a3b8]">{s.desc}</p>
              <div className="mt-2.5 inline-flex items-center gap-1 text-[11px] font-medium text-[#60a5fa]">
                {s.cta} <ArrowRight className="h-3 w-3 transition-transform group-hover:translate-x-0.5" aria-hidden="true" />
              </div>
            </Link>
          ))}
        </div>
      </Card>

      {/* KPI Grid */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Active Runs"
          value={activeRunsCount}
          sublabel={isLive ? "Across portfolio" : "Preview count"}
          tone="blue"
          icon={<Activity className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          label={`Indexed Docs (${selectedProductCode})`}
          value={totalDocs}
          sublabel={activeProduct ? `Active product scope` : "Across connected sources"}
          icon={<FolderGit2 className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          label={`Open Conflicts (${selectedProductCode})`}
          value={criticalConflicts}
          sublabel="Preserved until resolved"
          tone={criticalConflicts > 0 ? "red" : "emerald"}
          icon={<ShieldAlert className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          label={`Open Gaps (${selectedProductCode})`}
          value={totalGaps}
          sublabel="Missing docs or specs"
          tone={totalGaps > 0 ? "amber" : "emerald"}
          icon={<AlertTriangle className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          label="Connectors Healthy"
          value={`${healthyConnectors}/${totalConnectors}`}
          sublabel="Configured integrations"
          tone={healthyConnectors === totalConnectors ? "emerald" : "amber"}
          icon={<Plug className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          label="Agents Ready"
          value={`${agentsEnabledCount}/19`}
          sublabel="Automated review roles"
          tone="emerald"
          icon={<Cpu className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          label="Total Research Spend"
          value={formatCurrency(totalCost)}
          sublabel="Metered per run"
          tone="violet"
          icon={<DollarSign className="h-4 w-4" aria-hidden="true" />}
        />
        <MetricCard
          label="Avg Run Duration"
          value={avgDuration > 0 ? formatDuration(avgDuration) : "—"}
          sublabel={isLive ? `${liveRuns?.length ?? 0} total runs` : "Sample benchmark"}
          icon={<Clock className="h-4 w-4" aria-hidden="true" />}
        />
      </div>

      {/* Charts + Continuous Intelligence */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2 flex flex-col justify-between gap-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-[#f1f5f9]">
                7-Day Discovery, Conflict & Gap Trend
              </h2>
              <p className="text-xs text-[#64748b]">
                Illustrative drift trend — live run ledger appears below
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Pill tone="blue">Gaps</Pill>
              <Pill tone="red">Conflicts</Pill>
            </div>
          </div>
          <div className="h-[310px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={DRIFT_CHART_DATA} margin={{ top: 8, right: 8, left: -18, bottom: 0 }}>
                <defs>
                  <linearGradient id="gapGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#3b82f6" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#3b82f6" stopOpacity={0} />
                  </linearGradient>
                  <linearGradient id="confGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#ef4444" stopOpacity={0.32} />
                    <stop offset="95%" stopColor="#ef4444" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid stroke="#1a243b" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="day" stroke="#64748b" fontSize={11} tickLine={false} axisLine={false} />
                <YAxis stroke="#64748b" fontSize={11} tickLine={false} axisLine={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0d1322",
                    border: "1px solid #2c3b5e",
                    borderRadius: 10,
                    fontSize: 12,
                    color: "#f1f5f9",
                  }}
                />
                <Area type="monotone" dataKey="gaps" name="Open Gaps" stroke="#3b82f6" strokeWidth={2} fill="url(#gapGrad)" />
                <Area type="monotone" dataKey="conflicts" name="Conflicts" stroke="#ef4444" strokeWidth={2} fill="url(#confGrad)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
          <div className="grid grid-cols-3 gap-3 border-t border-[#1a243b] pt-3 text-xs">
            <div>
              <span className="text-[#64748b]">7-Day Spend</span>
              <p className="font-mono text-sm font-semibold tabular-nums text-[#c4b5fd]">$27.40</p>
            </div>
            <div>
              <span className="text-[#64748b]">Tracked Runs</span>
              <p className="font-mono text-sm font-semibold tabular-nums text-[#f1f5f9]">
                {activeRunsCount} runs
              </p>
            </div>
            <div>
              <span className="text-[#64748b]">Drift Detection Rate</span>
              <p className="font-mono text-sm font-semibold tabular-nums text-[#34d399]">3 material flagged</p>
            </div>
          </div>
        </Card>

        {/* Continuous Intelligence Feed */}
        <Card>
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-[#f1f5f9]">
                Continuous Intelligence Loop
              </h2>
              <p className="text-xs text-[#64748b]">Mon → Fri living drift watch</p>
            </div>
            <Pill tone="violet">Active</Pill>
          </div>
          <div className="space-y-3">
            {DRIFT_EVENTS.map((ev) => (
              <div
                key={ev.id}
                className="flex gap-3 rounded-lg border border-[#1a243b] bg-[#0a101f] p-3"
              >
                <span className="font-mono text-[11px] font-semibold text-[#60a5fa] w-8 shrink-0 pt-0.5">
                  {ev.day}
                </span>
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-xs font-medium text-[#e2e8f0] truncate">
                      {ev.title}
                    </span>
                  </div>
                  <p className="text-[11px] text-[#94a3b8] leading-snug">{ev.summary}</p>
                  <div className="flex items-center gap-1.5 pt-0.5">
                    <SourceBadge type={ev.source} />
                    <Pill tone={ev.impact === "material" ? "red" : ev.impact === "pending" ? "violet" : "emerald"}>
                      {ev.impact === "material" ? "Material Impact" : ev.impact === "pending" ? "Pending Approval" : "No Action"}
                    </Pill>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>

      {/* Active Runs + Connector Health */}
      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2 overflow-hidden">
          <div className="mb-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <h2 className="text-sm font-semibold text-[#f1f5f9]">Recent Runs</h2>
              {scopedLiveRuns && scopedLiveRuns.length > 0 && (
                <Pill tone="blue">{selectedProductCode}</Pill>
              )}
            </div>
            <Link href="/workspace" className="inline-flex items-center gap-1 text-xs text-[#60a5fa] hover:underline">
              New run <ArrowRight className="h-3 w-3" aria-hidden="true" />
            </Link>
          </div>
          {loading && !displayRuns ? (
            <LoadingSkeleton rows={3} label="Loading recent runs" />
          ) : !displayRuns && !ALLOW_DEMO_FALLBACK ? (
            <EmptyState
              title="No runs yet"
              description={`Start a research run for ${selectedProductCode} to track progress and costs here.`}
              action={
                <Link href="/workspace">
                  <Button size="sm">Start Research</Button>
                </Link>
              }
            />
          ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#1e2942] text-[11px] uppercase tracking-wider text-[#64748b]">
                <tr>
                  <th className="pb-2.5 pr-4 whitespace-nowrap">Run</th>
                  <th className="pb-2.5 pr-4">Product</th>
                  <th className="pb-2.5 pr-4">Status</th>
                  <th className="pb-2.5 pr-4">Stage</th>
                  <th className="pb-2.5 pr-4 text-right">Cost</th>
                  <th className="pb-2.5 text-right">Progress</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#172036]">
                {displayRuns
                  ? displayRuns.map((r) => (
                      <tr key={r.id} className="hover:bg-[#10182b]/80">
                        <td className="py-3 pr-4 font-mono text-[#93c5fd] whitespace-nowrap">
                          <Link href={`/runs/${r.run_code}`} className="hover:underline">
                            {r.run_code}
                          </Link>
                        </td>
                        <td className="py-3 pr-4">
                          <div className="font-medium text-[#f1f5f9]">{r.product_code}</div>
                          <div className="text-[11px] text-[#64748b] truncate max-w-[180px]">
                            {r.product_name}
                          </div>
                        </td>
                        <td className="py-3 pr-4">
                          <RunStatusPill status={asRunStatus(r.status)} />
                        </td>
                        <td className="py-3 pr-4 font-mono text-[11px] text-[#94a3b8]">
                          {r.current_stage}
                        </td>
                        <td className="py-3 pr-4 text-right font-mono tabular-nums text-[#cbd5e1]">
                          {formatCurrency(r.cost_usd_actual)}
                        </td>
                        <td className="py-3 text-right">
                          <div className="inline-flex items-center gap-2">
                            <div className="h-1.5 w-16 overflow-hidden rounded-full bg-[#1e2942]">
                              <div
                                className="h-full rounded-full bg-[#3b82f6]"
                                style={{ width: `${r.progress_pct}%` }}
                              />
                            </div>
                            <span className="font-mono text-[11px] tabular-nums text-[#cbd5e1]">
                              {r.progress_pct}%
                            </span>
                          </div>
                        </td>
                      </tr>
                    ))
                  : RESEARCH_RUNS.map((r) => (
                      <tr key={r.id} className="hover:bg-[#10182b]/80">
                        <td className="py-3 pr-4 font-mono text-[#93c5fd] whitespace-nowrap">
                          <Link href={`/runs/${r.id}`} className="hover:underline">
                            {r.id}
                          </Link>
                        </td>
                        <td className="py-3 pr-4">
                          <div className="font-medium text-[#f1f5f9]">{r.productCode}</div>
                          <div className="text-[11px] text-[#64748b]">{r.productName}</div>
                        </td>
                        <td className="py-3 pr-4">
                          <RunStatusPill status={r.status} />
                        </td>
                        <td className="py-3 pr-4 font-mono text-[11px] text-[#94a3b8]">
                          {r.currentStage}
                        </td>
                        <td className="py-3 pr-4 text-right font-mono tabular-nums text-[#cbd5e1]">
                          {formatCurrency(r.costUsd)}
                        </td>
                        <td className="py-3 text-right">
                          <div className="inline-flex items-center gap-2">
                            <div className="h-1.5 w-16 overflow-hidden rounded-full bg-[#1e2942]">
                              <div
                                className="h-full rounded-full bg-[#3b82f6]"
                                style={{ width: `${r.progressPct}%` }}
                              />
                            </div>
                            <span className="font-mono text-[11px] tabular-nums text-[#cbd5e1]">
                              {r.progressPct}%
                            </span>
                          </div>
                        </td>
                      </tr>
                    ))}
              </tbody>
            </table>
          </div>
          )}
        </Card>

        <Card>
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[#f1f5f9]">Connector Health</h2>
            <Link href="/connectors" className="text-xs text-[#60a5fa] hover:underline">
              Manage
            </Link>
          </div>
          {loading && !liveConnectors ? (
            <LoadingSkeleton rows={3} label="Loading connectors" />
          ) : liveConnectors && liveConnectors.length > 0 ? (
            <div className="space-y-3">
              {liveConnectors.slice(0, 5).map((c) => (
                <div key={c.id} className="rounded-lg border border-[#1a243b] bg-[#0a101f] p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-[#f1f5f9] truncate">{c.name}</span>
                    <Pill tone={c.status === "healthy" ? "emerald" : "amber"}>
                      {c.status}
                    </Pill>
                  </div>
                  <div className="mt-2 flex items-center justify-between text-[11px] text-[#64748b]">
                    <span className="capitalize">{c.connector_type}</span>
                    {c.is_mock && <Pill tone="slate">Sample</Pill>}
                  </div>
                  {c.last_error && (
                    <p className="mt-2 text-[11px] text-[#fcd34d] leading-snug">{c.last_error}</p>
                  )}
                </div>
              ))}
            </div>
          ) : ALLOW_DEMO_FALLBACK ? (
            <div className="space-y-3">
              {CONNECTORS.map((c) => (
                <div key={c.id} className="rounded-lg border border-[#1a243b] bg-[#0a101f] p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-[#f1f5f9] truncate">{c.name}</span>
                    <Pill tone={c.status === "healthy" ? "emerald" : "amber"}>
                      {c.status}
                    </Pill>
                  </div>
                  <div className="mt-2 flex items-center justify-between text-[11px] text-[#64748b]">
                    <span className="tabular-nums">{c.itemsIndexed} indexed items</span>
                    <Pill tone="slate">Sample</Pill>
                  </div>
                  {c.lastError && (
                    <p className="mt-2 text-[11px] text-[#fcd34d] leading-snug">{c.lastError}</p>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <EmptyState
              title="No connectors configured"
              description="Add a Confluence, Jira, SharePoint, or GitHub connector to begin syncing."
              action={
                <Link href="/connectors">
                  <Button size="sm">Add Connector</Button>
                </Link>
              }
            />
          )}
        </Card>
      </div>
    </div>
  );
}
