"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, RefreshCw, ShieldAlert, XCircle } from "lucide-react";
import {
  PolarAngleAxis,
  PolarGrid,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
} from "recharts";
import { Button, Card, ErrorState, MetricCard, PageHeader, Pill, SubTabs } from "@/components/ui/primitives";
import { QUALITY_DIMENSIONS, QUALITY_GATES } from "@/lib/mock-data/apila-data";
import { useIntel } from "@/components/shell/intel-context";
import { ALLOW_DEMO_FALLBACK } from "@/lib/runtime-flags";
import {
  ApiQualityEvaluation,
  fetchQualityEvaluations,
} from "@/lib/api-client";

const DIM_LABELS: Record<string, string> = {
  evidence_traceability: "Evidence Traceability",
  technical_correctness: "Technical Correctness",
  requirements_coverage: "Requirements Coverage",
  version_consistency: "Version Consistency",
  architecture_completeness: "Architecture Completeness",
  gap_resolution_quality: "Gap Resolution Quality",
  editorial_quality: "Editorial Quality",
  diagram_correctness: "Diagram Correctness",
};

export default function QualityDashboardPage() {
  const { authReady, selectedProductCode } = useIntel();
  const [liveEval, setLiveEval] = useState<ApiQualityEvaluation | null>(null);
  const [sourceMode, setSourceMode] = useState<"live" | "demo">(ALLOW_DEMO_FALLBACK ? "demo" : "live");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!authReady) {
      setLiveEval(null);
      if (ALLOW_DEMO_FALLBACK) setSourceMode("demo");
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const rows = await fetchQualityEvaluations({
        product_code: selectedProductCode,
      });
      if (rows.length > 0) {
        setLiveEval(rows[0]);
        setSourceMode("live");
      } else {
        setLiveEval(null);
        setSourceMode(ALLOW_DEMO_FALLBACK ? "demo" : "live");
      }
    } catch (err) {
      setLiveEval(null);
      setErrorMsg(err instanceof Error ? err.message : "Failed to load quality evaluation.");
      if (ALLOW_DEMO_FALLBACK) setSourceMode("demo");
    } finally {
      setLoading(false);
    }
  }, [authReady, selectedProductCode]);

  useEffect(() => {
    const id = window.setTimeout(() => { void load(); }, 0);
    return () => window.clearTimeout(id);
  }, [load]);

  const dimensions =
    liveEval && Object.keys(liveEval.dimension_scores || {}).length >= 3
      ? Object.entries(liveEval.dimension_scores).map(([key, score]) => ({
          key,
          label: DIM_LABELS[key] || key.replace(/_/g, " "),
          weight: liveEval.weights_snapshot?.[key] ?? 0,
          score: Number(score),
          threshold: 80,
        }))
      : QUALITY_DIMENSIONS;

  const gates =
    liveEval && liveEval.gates && liveEval.gates.length > 0
      ? liveEval.gates.map((g) => ({
          key: g.gate_key,
          label: g.label,
          isCritical: g.is_critical,
          passed: g.passed,
          detail: g.detail,
          affectedRefs: g.affected_refs || [],
        }))
      : QUALITY_GATES;

  const weightedScore = liveEval
    ? liveEval.weighted_score
    : dimensions.reduce((sum, d) => sum + (d.score * d.weight) / 100, 0);
  const failedCritical = liveEval
    ? liveEval.critical_defects
    : gates.filter((g) => g.isCritical && !g.passed).length;

  return (
    <div className="space-y-6">
      <SubTabs
        label="Review views"
        tabs={[
          { label: "Evidence", href: "/evidence", active: false },
          { label: "Repositories", href: "/repositories", active: false },
          { label: "Version Compare", href: "/versions", active: false },
          { label: "Quality", href: "/quality", active: true },
        ]}
      />

      <PageHeader
        eyebrow={`Quality Checks · ${selectedProductCode}`}
        title="Quality"
        description="8-dimension scoring paired with mandatory pass/fail checks. High scores never override a failed critical check."
        actions={
          <div className="flex items-center gap-2">
            <Pill tone={sourceMode === "live" ? "emerald" : "amber"}>
              {sourceMode === "live"
                ? `Profile: ${liveEval?.profile_name ?? "default"}`
                : "Preview"}
            </Pill>
            <Button size="sm" variant="outline" onClick={() => void load()} disabled={loading}>
              <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} /> Refresh
            </Button>
          </div>
        }
      />

      {errorMsg && (
        <ErrorState
          title="Could not load quality evaluation"
          message={
            ALLOW_DEMO_FALLBACK
              ? `${errorMsg} Showing demo fallback evaluation.`
              : errorMsg
          }
          onRetry={() => void load()}
        />
      )}

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Weighted Aggregate Score"
          value={`${weightedScore.toFixed(1)} / 100`}
          sublabel={
            liveEval
              ? `${selectedProductCode} · profile: ${liveEval.profile_name}`
              : `${selectedProductCode} (demo preview)`
          }
          tone="blue"
        />
        <MetricCard
          label="Gate Status"
          value={failedCritical > 0 ? "BLOCKED" : "PASSED"}
          sublabel={`${failedCritical} critical gate(s) failed`}
          tone={failedCritical > 0 ? "red" : "emerald"}
        />
        <MetricCard
          label="Passed Gates"
          value={`${gates.filter((g) => g.passed).length} / ${gates.length}`}
          sublabel="Independent verification checks"
          tone="emerald"
        />
        <MetricCard
          label="Critical Defects"
          value={failedCritical}
          sublabel={
            liveEval?.limitations_note
              ? "See evaluation limitations below"
              : "F-004 (HSM ACL 403)"
          }
          tone={failedCritical > 0 ? "amber" : "emerald"}
        />
      </div>

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <Card>
          <h2 className="text-sm font-semibold text-[#f1f5f9] mb-1">
            Quality Dimension Radar
          </h2>
          <p className="text-xs text-[#64748b] mb-4">
            Target thresholds vs. latest dossier scores (weights total 100%)
          </p>
          <div className="h-[320px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <RadarChart data={dimensions} outerRadius="54%" margin={{ top: 22, right: 68, bottom: 22, left: 68 }}>
                <PolarGrid stroke="#23314f" />
                <PolarAngleAxis dataKey="label" tick={{ fill: "#94a3b8", fontSize: 10 }} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0d1322",
                    border: "1px solid #2c3b5e",
                    borderRadius: 10,
                    fontSize: 12,
                  }}
                />
                <Radar name="Threshold" dataKey="threshold" stroke="#64748b" fill="#64748b" fillOpacity={0.12} />
                <Radar name="Actual Score" dataKey="score" stroke="#3b82f6" fill="#3b82f6" fillOpacity={0.32} />
              </RadarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="space-y-3">
          <h2 className="text-sm font-semibold text-[#f1f5f9]">
            Dimension Breakdown & Weights
          </h2>
          <div className="space-y-3">
            {dimensions.map((d) => {
              const below = d.score < d.threshold;
              return (
                <div key={d.key} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-[#e2e8f0]">
                      {d.label} <span className="text-[#64748b]">({d.weight}%)</span>
                    </span>
                    <span className={`font-mono tabular-nums ${below ? "text-[#fca5a5]" : "text-[#6ee7b7]"}`}>
                      {d.score} <span className="text-[#64748b]">/ min {d.threshold}</span>
                    </span>
                  </div>
                  <div className="h-2 w-full rounded-full bg-[#1a243b] overflow-hidden">
                    <div
                      className={`h-full rounded-full ${below ? "bg-[#ef4444]" : "bg-[#3b82f6]"}`}
                      style={{ width: `${Math.min(100, d.score)}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
          {liveEval?.limitations_note && (
            <div className="mt-4 rounded-lg border border-[#1e2942] bg-[#0a0f1c] p-3 text-[11px] text-[#94a3b8]">
              <strong className="text-[#cbd5e1]">Evaluation Note:</strong>{" "}
              {liveEval.limitations_note}
            </div>
          )}
        </Card>
      </div>

      {/* Mandatory Quality Gates */}
      <Card>
        <div className="mb-4 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-[#f87171]" />
            <h2 className="text-sm font-semibold text-[#f1f5f9]">Mandatory Quality Gates</h2>
          </div>
          <Pill tone={failedCritical > 0 ? "red" : "emerald"}>
            {failedCritical > 0 ? "Blocks Authoritative Publish" : "Ready for Approval"}
          </Pill>
        </div>
        <div className="divide-y divide-[#172036]">
          {gates.map((g) => (
            <div key={g.key} className="flex flex-col gap-2 py-3.5 sm:flex-row sm:items-start sm:justify-between">
              <div className="flex items-start gap-3">
                {g.passed ? (
                  <CheckCircle2 className="h-4 w-4 text-[#34d399] shrink-0 mt-0.5" />
                ) : (
                  <XCircle className="h-4 w-4 text-[#f87171] shrink-0 mt-0.5" />
                )}
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-medium text-[#f1f5f9]">{g.label}</span>
                    {g.isCritical && <Pill tone="slate">Critical</Pill>}
                  </div>
                  <p className="mt-0.5 text-xs text-[#94a3b8]">{g.detail}</p>
                </div>
              </div>
              <div className="flex flex-wrap gap-1.5 pl-7 sm:pl-0 shrink-0">
                {g.affectedRefs.map((ref) => (
                  <span key={ref} className="rounded border border-[#2c3b5e] bg-[#0a0f1c] px-1.5 py-0.5 font-mono text-[10px] text-[#93c5fd]">
                    {ref}
                  </span>
                ))}
                <Pill tone={g.passed ? "emerald" : "red"}>{g.passed ? "PASS" : "FAIL"}</Pill>
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}
