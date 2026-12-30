"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { RefreshCw } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  LoadingSkeleton,
  PageHeader,
  Pill,
  SeverityPill,
} from "@/components/ui/primitives";
import { GAPS } from "@/lib/mock-data/apila-data";
import { GapRecord } from "@/types/apila";
import { useIntel } from "@/components/shell/intel-context";
import { ALLOW_DEMO_FALLBACK } from "@/lib/runtime-flags";
import { ApiGap, fetchGaps, updateGapStatus } from "@/lib/api-client";

function mapApiGap(g: ApiGap, productCode: string): GapRecord {
  const sev = (["critical", "high", "medium", "low"].includes(g.severity)
    ? g.severity
    : "medium") as GapRecord["severity"];
  const status = (["open", "proposed", "accepted", "closed", "wont_fix"].includes(
    g.status
  )
    ? g.status
    : "open") as GapRecord["status"];
  const top = g.proposals?.[0];
  return {
    id: g.id,
    code: g.gap_code,
    productCode,
    component: g.component || "General",
    category: g.category || "documentation",
    severity: sev,
    description: g.description,
    missingEvidence: g.missing_evidence,
    businessImpact: g.business_impact || "Potential delivery or audit ambiguity",
    technicalImpact: g.technical_impact || "Unverified interface or dependency",
    proposalKind:
      top?.kind === "evidence_backed_conclusion"
        ? "evidence_backed_conclusion"
        : "recommendation",
    suggestedResolution:
      top?.text || "Assign an owner to supply the missing approved artifact.",
    confidence: top?.confidence ?? 0.7,
    status,
  };
}

export default function GapAnalysisPage() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { openIntel, pushToast, authReady, selectedProductCode, theme } = useIntel();
  const [gaps, setGaps] = useState<GapRecord[]>(ALLOW_DEMO_FALLBACK ? GAPS : []);
  const [sourceMode, setSourceMode] = useState<"live" | "demo">(ALLOW_DEMO_FALLBACK ? "demo" : "live");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const sevFilter = (searchParams.get("severity") || "all") as "all" | GapRecord["severity"];

  const setSevFilter = useCallback(
    (val: "all" | GapRecord["severity"]) => {
      const next = new URLSearchParams(searchParams.toString());
      if (val === "all") next.delete("severity");
      else next.set("severity", val);
      const qs = next.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [pathname, router, searchParams]
  );

  const load = useCallback(async () => {
    if (!authReady) {
      if (ALLOW_DEMO_FALLBACK) {
        setGaps(GAPS);
        setSourceMode("demo");
      }
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const rows = await fetchGaps({
        product_code: selectedProductCode,
        limit: 100,
      });
      setGaps(rows.map((g) => mapApiGap(g, selectedProductCode)));
      setSourceMode("live");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load gaps from API.";
      if (ALLOW_DEMO_FALLBACK) {
        setGaps(GAPS);
        setSourceMode("demo");
      } else {
        setGaps([]);
      }
      setErrorMsg(msg);
    } finally {
      setLoading(false);
    }
  }, [authReady, selectedProductCode]);

  useEffect(() => {
    const id = window.setTimeout(() => { void load(); }, 0);
    return () => window.clearTimeout(id);
  }, [load]);

  const filtered = sevFilter === "all" ? gaps : gaps.filter((g) => g.severity === sevFilter);

  const chartData = useMemo(() => {
    const counts = { critical: 0, high: 0, medium: 0, low: 0 };
    gaps.forEach((g) => counts[g.severity]++);
    return [
      { name: "Critical", count: counts.critical, color: "#ef4444" },
      { name: "High", count: counts.high, color: "#f59e0b" },
      { name: "Medium", count: counts.medium, color: "#3b82f6" },
      { name: "Low", count: counts.low, color: "#64748b" },
    ];
  }, [gaps]);

  const acceptProposal = async (g: GapRecord) => {
    if (sourceMode === "live") {
      try {
        await updateGapStatus(g.id, "accepted");
        setGaps((prev) =>
          prev.map((x) => (x.id === g.id ? { ...x, status: "accepted" } : x))
        );
        pushToast(`${g.code} persisted as Accepted in PostgreSQL`, "success");
        return;
      } catch (err) {
        pushToast(
          `Update failed: ${err instanceof Error ? err.message : "check role"}`,
          "error"
        );
        return;
      }
    }
    setGaps((prev) =>
      prev.map((x) => (x.id === g.id ? { ...x, status: "accepted" } : x))
    );
    pushToast(`${g.code} marked Accepted (demo fallback)`, "success");
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={`Missing Information · ${selectedProductCode}`}
        title="Gaps"
        description="Missing requirements, undocumented changes, inaccessible specs, and outdated diagrams. Facts and suggestions stay clearly separated."
        actions={
          <div className="flex items-center gap-2">
            <Pill tone={sourceMode === "live" ? "emerald" : "amber"}>
              {sourceMode === "live"
                ? `${gaps.length} gaps`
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
          title={ALLOW_DEMO_FALLBACK ? "Live gaps unavailable (showing demo fallback)" : "Could not load gaps"}
          message={errorMsg}
          onRetry={() => void load()}
        />
      )}

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-[#f1f5f9]">Gaps by Severity</h2>
            <div role="group" aria-label="Filter gaps by severity" className="flex flex-wrap gap-1.5">
              {(["all", "critical", "high", "medium", "low"] as const).map((s) => (
                <Button
                  key={s}
                  size="sm"
                  aria-pressed={sevFilter === s}
                  variant={sevFilter === s ? "primary" : "outline"}
                  onClick={() => setSevFilter(s)}
                >
                  {s}
                </Button>
              ))}
            </div>
          </div>
          <div className="h-[200px] w-full">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 8, right: 12, left: -18, bottom: 0 }}>
                <CartesianGrid stroke={theme === "light" ? "#e2e8f0" : "#1a243b"} strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" stroke="#64748b" fontSize={11} tickLine={false} axisLine={false} />
                <YAxis allowDecimals={false} stroke="#64748b" fontSize={11} tickLine={false} axisLine={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: theme === "light" ? "#ffffff" : "#0d1322",
                    border: theme === "light" ? "1px solid #cbd5e1" : "1px solid #2c3b5e",
                    color: theme === "light" ? "#0f172a" : "#f1f5f9",
                    borderRadius: 10,
                    fontSize: 12,
                  }}
                />
                <Bar dataKey="count" radius={[6, 6, 0, 0]}>
                  {chartData.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Card>

        <Card className="space-y-3">
          <h2 className="text-sm font-semibold text-[#f1f5f9]">Bridge Gap Principle</h2>
          <p className="text-xs leading-relaxed text-[#94a3b8]">
            APILA never invents missing implementation details. Every proposal is explicitly typed as either:
          </p>
          <div className="rounded-lg border border-[#10b981]/30 bg-[#10b981]/10 p-3 text-xs text-[#a7f3d0]">
            <strong>Evidence-Backed Conclusion</strong> — derived directly from verified partial artifacts.
          </div>
          <div className="rounded-lg border border-[#7c3aed]/35 bg-[#7c3aed]/10 p-3 text-xs text-[#c4b5fd]">
            <strong>Recommendation</strong> — proposed action requiring owner input or new documentation.
          </div>
        </Card>
      </div>

      <div className="space-y-3">
        {loading && gaps.length === 0 ? (
          <LoadingSkeleton rows={3} label="Loading gaps" />
        ) : filtered.length === 0 ? (
          <EmptyState
            title="No gaps match the current filter"
            description={
              sevFilter !== "all"
                ? "Clear the URL-synced severity filter to inspect all disclosed documentation gaps."
                : `No gaps are currently recorded for ${selectedProductCode}.`
            }
            action={
              sevFilter !== "all" ? (
                <Button size="sm" variant="secondary" onClick={() => setSevFilter("all")}>
                  Show all severities
                </Button>
              ) : undefined
            }
          />
        ) : (
          filtered.map((g) => (
            <div
              key={g.id}
              role="button"
              tabIndex={0}
              onClick={() => openIntel({ kind: "gap", data: g })}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  openIntel({ kind: "gap", data: g });
                }
              }}
              className="apila-card apila-card-interactive rounded-xl p-5 space-y-3 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#3b82f6]"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-[#60a5fa]">{g.code}</span>
                  <SeverityPill severity={g.severity} />
                  <Pill tone="indigo">{g.category}</Pill>
                  <Pill tone="slate">{g.component}</Pill>
                  <Pill tone={g.status === "accepted" || g.status === "closed" ? "emerald" : "amber"}>
                    {g.status}
                  </Pill>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={(e) => {
                    e.stopPropagation();
                    void acceptProposal(g);
                  }}
                >
                  Accept Proposal
                </Button>
              </div>
              <p className="text-sm text-[#f1f5f9]">{g.description}</p>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2 text-xs">
                <div className="rounded-lg border border-[#1e2942] bg-[#0a0f1c] p-3">
                  <span className="text-[#64748b]">Missing Evidence: </span>
                  <span className="text-[#cbd5e1]">{g.missingEvidence}</span>
                </div>
                <div className="rounded-lg border border-[#7c3aed]/30 bg-[#151129] p-3">
                  <span className="font-semibold text-[#c4b5fd]">
                    {g.proposalKind === "evidence_backed_conclusion" ? "Conclusion" : "Recommendation"}:{" "}
                  </span>
                  <span className="text-[#e2e8f0]">{g.suggestedResolution}</span>
                </div>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
