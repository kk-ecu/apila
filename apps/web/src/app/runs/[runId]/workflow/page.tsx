"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { RefreshCw, ShieldCheck } from "lucide-react";
import { Button, Card, PageHeader, Pill, SubTabs } from "@/components/ui/primitives";
import {
  LiveWorkflowStageInput,
  WorkflowCanvas,
} from "@/components/workflow/workflow-canvas";
import { useIntel } from "@/components/shell/intel-context";
import {
  ApiRun,
  fetchRun,
  fetchRunAgents,
  fetchRunCheckpoints,
  fetchRunWorkflow,
} from "@/lib/api-client";

export default function WorkflowVisualisationPage() {
  const params = useParams<{ runId: string }>();
  const { authReady, latestRunCode } = useIntel();
  const rawParam = params?.runId;
  const runId = rawParam && rawParam !== "latest" ? rawParam : latestRunCode || "";

  const [runMeta, setRunMeta] = useState<ApiRun | null>(null);
  const [liveNodes, setLiveNodes] = useState<LiveWorkflowStageInput[] | null>(null);
  const [checkpointCount, setCheckpointCount] = useState<number>(0);
  const [sourceMode, setSourceMode] = useState<"live" | "demo">("demo");
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    if (!authReady || !runId) {
      setLiveNodes(null);
      setSourceMode(authReady ? "live" : "demo");
      return;
    }
    setLoading(true);
    try {
      const targetRun = runId;
      const [wf, run, cps, agents] = await Promise.all([
        fetchRunWorkflow(targetRun),
        fetchRun(targetRun).catch(() => null),
        fetchRunCheckpoints(targetRun).catch(() => []),
        fetchRunAgents(targetRun).catch(() => []),
      ]);
      const stageLatency: Record<string, number> = {};
      const stageFindings: Record<string, number> = {};
      for (const a of agents) {
        stageLatency[a.stage_name] = (stageLatency[a.stage_name] || 0) + (a.latency_ms || 0);
        const out = a.output_payload as Record<string, unknown> | null;
        if (out && Array.isArray(out.findings)) {
          stageFindings[a.stage_name] =
            (stageFindings[a.stage_name] || 0) + out.findings.length;
        }
      }
      setLiveNodes(
        wf.nodes.map((n) => ({
          ...n,
          duration:
            stageLatency[n.stage] > 0
              ? `${(stageLatency[n.stage] / 1000).toFixed(1)}s`
              : `${n.progress_pct}%`,
          findingsCount: stageFindings[n.stage] || 0,
        }))
      );
      setRunMeta(run);
      setCheckpointCount(cps.length);
      setSourceMode("live");
    } catch {
      setLiveNodes(null);
      setSourceMode("demo");
    } finally {
      setLoading(false);
    }
  }, [authReady, runId]);

  useEffect(() => {
    const id = window.setTimeout(() => {
      void load();
    }, 0);
    return () => window.clearTimeout(id);
  }, [load]);

  const activeRunCode = runMeta?.run_code || runId;
  const tabCode = activeRunCode || "latest";

  return (
    <div className="space-y-6">
      <SubTabs
        label="Run views"
        tabs={[
          { label: "Agents & Telemetry", href: `/runs/${tabCode}`, active: false },
          { label: "Stage Graph", href: `/runs/${tabCode}/workflow`, active: true },
        ]}
      />

      <PageHeader
        eyebrow={activeRunCode ? `${activeRunCode} · Stage Graph` : "Stage Graph"}
        title="Workflow Graph"
        description="Interactive graph of research stages, saved checkpoints, retry loops, and approval gates. Click any stage node to inspect details."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Pill tone={sourceMode === "live" ? "emerald" : "amber"}>
              {sourceMode === "live"
                ? `${liveNodes?.length ?? 0} stages · ${checkpointCount} checkpoints`
                : "Preview"}
            </Pill>
            <Button size="sm" variant="outline" onClick={() => void load()} disabled={loading}>
              <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} aria-hidden="true" /> Refresh
            </Button>
          </div>
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <Pill tone="emerald">Succeeded</Pill>
        <Pill tone="blue">Running</Pill>
        <Pill tone="violet">Awaiting Approval</Pill>
        <Pill tone="amber">Dashed = Targeted Rework Loop</Pill>
        {runMeta && (
          <Pill tone="slate">
            Status: {runMeta.status} · Progress: {runMeta.progress_pct}%
          </Pill>
        )}
      </div>

      <WorkflowCanvas
        liveNodes={liveNodes}
        reworkCount={runMeta?.rework_count ?? 0}
      />

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <Card className="p-4">
          <div className="flex items-center gap-2 text-xs font-semibold text-[#f1f5f9]">
            <ShieldCheck className="h-4 w-4 text-[#34d399]" />
            Checkpoint Resume Guarantee
          </div>
          <p className="mt-1.5 text-xs text-[#94a3b8]">
            {sourceMode === "live"
              ? `${checkpointCount} stage snapshot(s) persisted in PostgreSQL for ${activeRunCode}. Failed branches retry in isolation without restarting completed work.`
              : "Stage snapshots persist in PostgreSQL. If a downstream verifier fails, only that node retries — completed research tracks never restart."}
          </p>
        </Card>
        <Card className="p-4">
          <div className="text-xs font-semibold text-[#f1f5f9]">
            Targeted Rework Loops
          </div>
          <p className="mt-1.5 text-xs text-[#94a3b8]">
            {runMeta
              ? `${runMeta.rework_count} / ${runMeta.max_rework_loops} rework iteration(s) executed on this run. Independent review challenges re-scope only affected findings.`
              : "Independent review challenges re-scope targeted rework strictly to affected API, security, or version findings."}
          </p>
        </Card>
        <Card className="p-4">
          <div className="text-xs font-semibold text-[#f1f5f9]">Governance Boundary</div>
          <p className="mt-1.5 text-xs text-[#94a3b8]">
            Authoritative Confluence promotion stays locked until all mandatory quality gates pass and a human approver signs off in{" "}
            <Link href="/publisher" className="font-mono text-[#c4b5fd] underline">
              /publisher
            </Link>
            .
          </p>
        </Card>
      </div>
    </div>
  );
}
