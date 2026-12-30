"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  CheckCircle2,
  Clock,
  Network,
  Pause,
  Play,
  RotateCcw,
  Square,
} from "lucide-react";
import {
  Button,
  Card,
  ConfirmDialog,
  ErrorState,
  MetricCard,
  PageHeader,
  Pill,
  RunStatusPill,
  SubTabs,
} from "@/components/ui/primitives";
import { AGENTS, RESEARCH_RUNS } from "@/lib/mock-data/apila-data";
import { useIntel } from "@/components/shell/intel-context";
import { formatCurrency } from "@/lib/utils";
import {
  ApiRun,
  ApiRunAgentExecution,
  ApiRunCheckpoint,
  cancelRun,
  executeRun,
  fetchRun,
  fetchRunAgents,
  fetchRunCheckpoints,
  pauseRun,
  resumeRun,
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

export default function LiveAgentRunPage() {
  const params = useParams<{ runId: string }>();
  const mockRun = RESEARCH_RUNS[0];

  const {
    openIntel,
    activeRunStatus,
    setActiveRunStatus,
    latestRunCode,
    latestDossierId,
    pushToast,
    backendState,
    authReady,
  } = useIntel();

  const rawRunId = params?.runId ?? "";
  const runId = rawRunId && rawRunId !== "latest" ? rawRunId : latestRunCode || "";

  const [filter, setFilter] = useState<"all" | "llm" | "deterministic" | "hybrid" | "service">("all");
  const [liveRun, setLiveRun] = useState<ApiRun | null>(null);
  const [liveExecs, setLiveExecs] = useState<ApiRunAgentExecution[]>([]);
  const [checkpoints, setCheckpoints] = useState<ApiRunCheckpoint[]>([]);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [confirmCancel, setConfirmCancel] = useState(false);

  const loadRun = useCallback(async () => {
    if (backendState !== "live" || !authReady || !runId) return;
    setErrorMsg(null);
    try {
      const [r, ex, cps] = await Promise.all([
        fetchRun(runId),
        fetchRunAgents(runId),
        fetchRunCheckpoints(runId),
      ]);
      setLiveRun(r);
      setLiveExecs(ex);
      setCheckpoints(cps);
      setActiveRunStatus(asRunStatus(r.status));
    } catch (err) {
      setLiveRun(null);
      setLiveExecs([]);
      setCheckpoints([]);
      setErrorMsg(err instanceof Error ? err.message : "Failed to load run telemetry.");
    }
  }, [backendState, authReady, runId, setActiveRunStatus]);

  useEffect(() => {
    const id = window.setTimeout(() => {
      void loadRun();
    }, 0);
    return () => window.clearTimeout(id);
  }, [loadRun]);

  const liveRunStatus = liveRun?.status;
  const activeRunCode = liveRun?.run_code;
  const sseConnected =
    backendState === "live" &&
    authReady &&
    Boolean(activeRunCode && liveRunStatus && ["pending", "running"].includes(liveRunStatus));

  // Live auth-safe auto-refresh while run is active (zero 401 console errors)
  useEffect(() => {
    if (!sseConnected) return;
    const id = window.setInterval(() => {
      void loadRun();
    }, 2500);
    return () => {
      window.clearInterval(id);
    };
  }, [sseConnected, loadRun]);

  const handleAction = async (action: "pause" | "resume" | "cancel" | "execute") => {
    if (!liveRun) {
      const next = action === "pause" ? "paused" : action === "cancel" ? "cancelled" : "running";
      setActiveRunStatus(next);
      pushToast(`Demo run → ${next}`, "info");
      return;
    }
    setBusy(true);
    try {
      if (action === "execute") {
        await executeRun(liveRun.run_code);
        pushToast(`Executed ${liveRun.run_code}`, "success");
      } else if (action === "pause") {
        await pauseRun(liveRun.run_code);
        pushToast(`Paused ${liveRun.run_code}`, "warning");
      } else if (action === "resume") {
        await resumeRun(liveRun.run_code);
        pushToast(`Resumed ${liveRun.run_code}`, "info");
      } else {
        await cancelRun(liveRun.run_code);
        pushToast(`Cancelled ${liveRun.run_code}`, "error");
      }
      await loadRun();
    } catch (err) {
      pushToast(`${action} failed: ${(err as Error).message}`, "error");
    } finally {
      setBusy(false);
    }
  };

  const filteredMock =
    filter === "all" ? AGENTS : AGENTS.filter((a) => a.executionKind === filter);

  const investigationMeta = checkpoints.find(
    (cp) =>
      typeof cp.state_snapshot?.investigation_mode === "string" ||
      typeof cp.state_snapshot?.escalation_reason === "string"
  )?.state_snapshot;

  const activeCode = liveRun?.run_code || runId || "latest";
  const studioHref = latestDossierId ? `/studio/${latestDossierId}` : "/studio/latest";

  return (
    <div className="space-y-6">
      <SubTabs
        label="Run views"
        tabs={[
          { label: "Agents & Telemetry", href: `/runs/${activeCode}`, active: true },
          { label: "Stage Graph", href: `/runs/${activeCode}/workflow`, active: false },
        ]}
      />

      <PageHeader
        eyebrow={
          liveRun
            ? `${liveRun.run_code} · ${liveRun.product_code}`
            : `${runId} · ${mockRun.productCode} · Preview`
        }
        title="Research Run"
        description={
          liveRun
            ? "Live progress, saved checkpoints, agent timings, tokens, and spend for this run."
            : "Preview telemetry across the 19 research and verification roles."
        }
        actions={
          <>
            <RunStatusPill status={liveRun ? asRunStatus(liveRun.status) : activeRunStatus} />
            {liveRun && (liveRun.status === "pending" || liveRun.status === "failed") && (
              <Button size="sm" disabled={busy} onClick={() => void handleAction("execute")}>
                <Play className="h-3.5 w-3.5" aria-hidden="true" /> Execute
              </Button>
            )}
            {liveRun &&
              ["completed", "completed_with_warnings"].includes(liveRun.status) && (
                <Link href={studioHref}>
                  <Button size="sm">Open Dossier</Button>
                </Link>
              )}
            {(!liveRun ||
              !["completed", "completed_with_warnings", "cancelled"].includes(
                liveRun.status
              )) && (
              <Button
                size="sm"
                variant="secondary"
                disabled={busy}
                onClick={() =>
                  void handleAction(
                    (liveRun ? liveRun.status : activeRunStatus) === "running"
                      ? "pause"
                      : "resume"
                  )
                }
              >
                {(liveRun ? liveRun.status : activeRunStatus) === "running" ? (
                  <>
                    <Pause className="h-3.5 w-3.5" /> Pause
                  </>
                ) : (
                  <>
                    <Play className="h-3.5 w-3.5" /> Resume
                  </>
                )}
              </Button>
            )}
            {liveRun &&
              !["completed", "completed_with_warnings", "cancelled"].includes(
                liveRun.status
              ) && (
                <Button
                  size="sm"
                  variant="danger"
                  disabled={busy}
                  onClick={() => setConfirmCancel(true)}
                >
                  <Square className="h-3.5 w-3.5" /> Cancel
                </Button>
              )}
            <Link href={runId ? `/runs/${runId}/workflow` : "/runs/latest/workflow"}>
              <Button size="sm" variant="outline">
                <Network className="h-3.5 w-3.5" /> Workflow DAG
              </Button>
            </Link>
          </>
        }
      />

      {errorMsg && (
        <ErrorState
          title="Could not load live run telemetry"
          message={`${errorMsg} Showing preview layout until backend recovers.`}
          onRetry={() => void loadRun()}
        />
      )}

      <ConfirmDialog
        open={confirmCancel}
        title={`Cancel research run ${liveRun?.run_code ?? runId}?`}
        description="Cancelling stops active stage scheduling and marks the run as cancelled in PostgreSQL. Completed checkpoints remain saved for audit."
        confirmLabel="Cancel Run"
        danger
        busy={busy}
        onCancel={() => setConfirmCancel(false)}
        onConfirm={() => {
          setConfirmCancel(false);
          void handleAction("cancel");
        }}
      />

      {investigationMeta && (
        <Card className="p-3.5 border-[#7c3aed]/35 bg-[#7c3aed]/10 flex flex-wrap items-center justify-between gap-2 text-xs text-[#ddd6fe]">
          <div className="flex items-center gap-2">
            <Pill tone="violet">
              Tier: {String(investigationMeta.investigation_mode ?? "auto")}
            </Pill>
            {typeof investigationMeta.escalation_reason === "string" && (
              <span>{investigationMeta.escalation_reason}</span>
            )}
          </div>
          <span className="font-mono text-[11px] text-[#c4b5fd]">
            Hybrid Escalation Metadata
          </span>
        </Card>
      )}

      {/* Plain-English Progress Stepper */}
      {liveRun && (() => {
        const done = new Set(checkpoints.map((c) => c.stage_name));
        const story = [
          { key: "discover", label: "Find Sources", ok: done.has("discover_sources") },
          { key: "versions", label: "Compare Versions", ok: done.has("version_intelligence") },
          { key: "research", label: "Deep Research", ok: done.has("parallel_research") || done.has("plan_research") },
          { key: "checks", label: "Conflicts & Review", ok: done.has("independent_review") || done.has("detect_and_analyze") },
          { key: "audit", label: "Dossier & Audit", ok: done.has("audit_manifest") },
        ];
        return (
          <Card className="p-3.5">
            <div className="mb-2.5 flex items-center justify-between gap-2 text-[11px]">
              <span className="font-semibold uppercase tracking-wider text-[#94a3b8]">
                Research Progress
              </span>
              {sseConnected ? (
                <Pill tone="emerald">Live updating every 2.5s</Pill>
              ) : (
                <span className="font-mono text-[#64748b]">
                  {checkpoints.length} checkpoints saved
                </span>
              )}
            </div>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
              {story.map((s, idx) => (
                <div
                  key={s.key}
                  className={`flex items-center gap-2 rounded-lg border px-2.5 py-2 text-xs ${
                    s.ok
                      ? "border-[#10b981]/35 bg-[#10b981]/10 text-[#a7f3d0]"
                      : "border-[#1e2942] bg-[#090f1d] text-[#64748b]"
                  }`}
                >
                  <span className="font-mono text-[10px]">
                    {s.ok ? "✓" : `${idx + 1}.`}
                  </span>
                  <span className="truncate font-medium">{s.label}</span>
                </div>
              ))}
            </div>
          </Card>
        );
      })()}

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <MetricCard
          label="Stage Progress"
          value={`${liveRun ? liveRun.progress_pct : mockRun.progressPct}%`}
          sublabel={liveRun ? liveRun.current_stage : mockRun.currentStage}
          tone="blue"
        />
        <MetricCard
          label="Tokens Consumed"
          value={(liveRun ? liveRun.tokens_used : mockRun.tokensUsed).toLocaleString()}
          sublabel={
            liveRun?.token_budget
              ? `Budget: ${liveRun.token_budget.toLocaleString()}`
              : `Budget: ${mockRun.tokenBudget.toLocaleString()}`
          }
          tone="violet"
        />
        <MetricCard
          label="Actual Cost"
          value={formatCurrency(liveRun ? liveRun.cost_usd_actual : mockRun.costUsd)}
          sublabel={`Cap: ${formatCurrency(
            liveRun?.cost_usd_budget ?? mockRun.costBudget
          )}`}
          tone="emerald"
        />
        <MetricCard
          label="Checkpoints / Rework"
          value={
            liveRun
              ? `${checkpoints.length} cps`
              : `${mockRun.reworkCount}/${mockRun.maxReworkLoops}`
          }
          sublabel={liveRun ? `Rework ${liveRun.rework_count}/${liveRun.max_rework_loops}` : "Targeted API verification"}
          tone="amber"
        />
      </div>

      {/* Live Executions Table OR Demo Table */}
      {liveRun && liveExecs.length > 0 ? (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
          <Card className="xl:col-span-2 overflow-hidden">
            <div className="mb-4 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-semibold text-[#f1f5f9]">
                  Agent Executions ({liveExecs.length})
                </h2>
                <Pill tone="emerald">Live DB</Pill>
              </div>
              <Button size="sm" variant="ghost" onClick={() => void loadRun()}>
                <RotateCcw className="h-3 w-3" /> Refresh
              </Button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#1e2942] text-[10px] uppercase tracking-wider text-[#64748b]">
                  <tr>
                    <th className="pb-2.5 pr-3">Agent / Stage</th>
                    <th className="pb-2.5 pr-3">Status</th>
                    <th className="pb-2.5 pr-2 text-right">Try</th>
                    <th className="pb-2.5 pr-2 text-right">Tokens</th>
                    <th className="pb-2.5 pr-2 text-right">Latency</th>
                    <th className="pb-2.5 text-right">Cost</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#172036]">
                  {liveExecs.map((ex) => (
                    <tr key={ex.id} className="hover:bg-[#121c33]">
                      <td className="py-2 pr-3 max-w-[210px]">
                        <div className="font-mono text-[11px] text-[#93c5fd] truncate">
                          {ex.agent_id}
                        </div>
                        <div className="text-[10px] text-[#64748b] truncate">
                          {ex.stage_name}
                        </div>
                      </td>
                      <td className="py-2 pr-3">
                        <Pill
                          tone={
                            ex.status === "succeeded"
                              ? "emerald"
                              : ex.status === "failed"
                              ? "red"
                              : "blue"
                          }
                        >
                          {ex.status}
                        </Pill>
                      </td>
                      <td className="py-2 pr-2 text-right font-mono tabular-nums text-[#94a3b8]">
                        {ex.attempt_number}
                      </td>
                      <td className="py-2 pr-2 text-right font-mono tabular-nums text-[#cbd5e1]">
                        {(ex.input_tokens + ex.output_tokens).toLocaleString()}
                      </td>
                      <td className="py-2 pr-2 text-right font-mono tabular-nums text-[#94a3b8] whitespace-nowrap">
                        {ex.latency_ms}ms
                      </td>
                      <td className="py-2 text-right font-mono tabular-nums text-[#e2e8f0] whitespace-nowrap">
                        {formatCurrency(ex.cost_usd)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          <Card className="space-y-3">
            <h2 className="text-sm font-semibold text-[#f1f5f9]">
              Checkpoint Timeline ({checkpoints.length})
            </h2>
            <div className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
              {checkpoints.map((cp) => (
                <div
                  key={cp.id}
                  className="rounded-lg border border-[#1a243b] bg-[#0a0f1c] p-2.5 text-xs space-y-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 font-medium text-[#e2e8f0]">
                      <CheckCircle2 className="h-3.5 w-3.5 text-[#34d399]" />
                      {cp.stage_name}
                    </span>
                    <span className="font-mono text-[10px] text-[#64748b]">
                      #{cp.checkpoint_seq}
                    </span>
                  </div>
                  <div className="flex items-center gap-1 text-[10px] text-[#64748b]">
                    <Clock className="h-3 w-3" />
                    {new Date(cp.created_at).toLocaleString()}
                  </div>
                </div>
              ))}
            </div>
          </Card>
        </div>
      ) : (
        <Card>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-1.5">
              {(["all", "llm", "hybrid", "deterministic", "service"] as const).map((k) => (
                <Button
                  key={k}
                  size="sm"
                  variant={filter === k ? "primary" : "outline"}
                  onClick={() => setFilter(k)}
                >
                  {k === "all" ? `All Roles (${AGENTS.length})` : k}
                </Button>
              ))}
            </div>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                void loadRun();
                pushToast("Telemetry refreshed", "info");
              }}
            >
              <RotateCcw className="h-3 w-3" /> Refresh
            </Button>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-[#1e2942] text-[11px] uppercase tracking-wider text-[#64748b]">
                <tr>
                  <th className="pb-2.5 pr-3">#</th>
                  <th className="pb-2.5 pr-4">Agent Role</th>
                  <th className="pb-2.5 pr-4">Kind</th>
                  <th className="pb-2.5 pr-4">Status</th>
                  <th className="pb-2.5 pr-4">Current Action</th>
                  <th className="pb-2.5 pr-3 text-right">Docs</th>
                  <th className="pb-2.5 pr-3 text-right">Findings</th>
                  <th className="pb-2.5 pr-3 text-right">Tools (Fail)</th>
                  <th className="pb-2.5 pr-3 text-right">Retries</th>
                  <th className="pb-2.5 text-right">Cost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#172036]">
                {filteredMock.map((a) => (
                  <tr
                    key={a.id}
                    onClick={() => openIntel({ kind: "agent", data: a })}
                    className="hover:bg-[#121c33] cursor-pointer transition-colors"
                  >
                    <td className="py-3 pr-3 font-mono text-[#64748b]">{a.roleNumber}</td>
                    <td className="py-3 pr-4">
                      <div className="font-medium text-[#f1f5f9]">{a.name}</div>
                      <div className="font-mono text-[10px] text-[#64748b]">{a.id}</div>
                    </td>
                    <td className="py-3 pr-4">
                      <Pill
                        tone={
                          a.executionKind === "deterministic"
                            ? "emerald"
                            : a.executionKind === "llm"
                            ? "violet"
                            : a.executionKind === "hybrid"
                            ? "blue"
                            : "slate"
                        }
                      >
                        {a.executionKind}
                      </Pill>
                    </td>
                    <td className="py-3 pr-4">
                      <Pill
                        tone={
                          a.status === "succeeded"
                            ? "emerald"
                            : a.status === "running"
                            ? "blue"
                            : a.status === "failed"
                            ? "red"
                            : a.status === "queued"
                            ? "amber"
                            : "slate"
                        }
                      >
                        {a.status}
                      </Pill>
                    </td>
                    <td className="py-3 pr-4 max-w-[260px] truncate text-[#cbd5e1]">
                      {a.currentAction}
                    </td>
                    <td className="py-3 pr-3 text-right font-mono tabular-nums text-[#cbd5e1]">
                      {a.docsExamined}
                    </td>
                    <td className="py-3 pr-3 text-right font-mono tabular-nums text-[#93c5fd]">
                      {a.findingsGenerated}
                    </td>
                    <td className="py-3 pr-3 text-right font-mono tabular-nums text-[#94a3b8]">
                      {a.toolCalls}
                      {a.toolFailures > 0 && (
                        <span className="text-[#fca5a5]"> ({a.toolFailures})</span>
                      )}
                    </td>
                    <td className="py-3 pr-3 text-right font-mono tabular-nums text-[#94a3b8]">
                      {a.retries}
                    </td>
                    <td className="py-3 text-right font-mono tabular-nums text-[#e2e8f0]">
                      ${a.costUsd.toFixed(2)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
