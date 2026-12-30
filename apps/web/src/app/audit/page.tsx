"use client";

import React, { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { CheckCircle2, RefreshCw, ShieldAlert, ShieldCheck } from "lucide-react";
import { Button, Card, EmptyState, ErrorState, LoadingSkeleton, PageHeader, Pill } from "@/components/ui/primitives";
import { AUDIT_LOGS } from "@/lib/mock-data/apila-data";
import { AuditEntry } from "@/types/apila";
import { useIntel } from "@/components/shell/intel-context";
import { ALLOW_DEMO_FALLBACK } from "@/lib/runtime-flags";
import { fetchAuditLogs, verifyAuditChain } from "@/lib/api-client";

export default function AuditHistoryPage() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { authReady, pushToast } = useIntel();
  const filter = (searchParams.get("severity") || "all") as "all" | "info" | "warning" | "critical";
  const setFilter = useCallback(
    (val: "all" | "info" | "warning" | "critical") => {
      const next = new URLSearchParams(searchParams.toString());
      if (val === "all") next.delete("severity");
      else next.set("severity", val);
      const qs = next.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [pathname, router, searchParams]
  );
  const [rows, setRows] = useState<AuditEntry[]>(ALLOW_DEMO_FALLBACK ? AUDIT_LOGS : []);
  const [sourceMode, setSourceMode] = useState<"live" | "demo">(ALLOW_DEMO_FALLBACK ? "demo" : "live");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [chainStatus, setChainStatus] = useState<{
    valid: boolean;
    checked: number;
    broken_at: string | null;
  } | null>(null);

  const load = useCallback(async () => {
    if (!authReady) {
      if (ALLOW_DEMO_FALLBACK) {
        setRows(AUDIT_LOGS);
        setSourceMode("demo");
      }
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const apiRows = await fetchAuditLogs({
        severity: filter === "all" ? undefined : filter,
        limit: 80,
      });
      setRows(
        apiRows.map((a) => ({
          id: a.id,
          timestamp: a.created_at
            ? new Date(a.created_at).toLocaleString()
            : "—",
          actorType: (a.actor_type === "user" || a.actor_type === "agent"
            ? a.actor_type
            : "system") as AuditEntry["actorType"],
          actorId: a.actor_id,
          action: a.action,
          resource: `${a.resource_type}:${a.resource_id}`,
          severity: (["info", "warning", "critical"].includes(a.severity)
            ? a.severity
            : "info") as AuditEntry["severity"],
          detail:
            Object.keys(a.metadata || {}).length > 0
              ? JSON.stringify(a.metadata)
              : `${a.action} on ${a.resource_id}`,
        }))
      );
      setSourceMode("live");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load audit logs.";
      setErrorMsg(msg);
      if (ALLOW_DEMO_FALLBACK) {
        setRows(AUDIT_LOGS);
        setSourceMode("demo");
      } else {
        setRows([]);
      }
    } finally {
      setLoading(false);
    }
  }, [authReady, filter]);

  useEffect(() => {
    const id = window.setTimeout(() => { void load(); }, 0);
    return () => window.clearTimeout(id);
  }, [load]);

  const handleVerify = async () => {
    try {
      const res = await verifyAuditChain();
      setChainStatus(res);
      pushToast(
        res.valid
          ? `SHA-256 chain verified across ${res.checked} records`
          : `Integrity break detected at ${res.broken_at}`,
        res.valid ? "success" : "error"
      );
    } catch (err) {
      pushToast(
        `Verify failed: ${err instanceof Error ? err.message : "offline"}`,
        "error"
      );
    }
  };

  const visible =
    sourceMode === "live" || filter === "all"
      ? rows
      : rows.filter((a) => a.severity === filter);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Append-Only Audit Trail · Hash-Chained in PostgreSQL"
        title="Audit & Execution History"
        description="Immutable secret-redacted log of run transitions, ACL denials, agent challenges, quality gate blocks, and publication approvals."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Pill tone={sourceMode === "live" ? "emerald" : "amber"}>
              {sourceMode === "live"
                ? `${visible.length} events`
                : "Preview"}
            </Pill>
            <Button size="sm" variant="secondary" onClick={() => void handleVerify()} disabled={!authReady}>
              <ShieldCheck className="h-3.5 w-3.5" /> Verify SHA-256 Chain
            </Button>
            <Button size="sm" variant="outline" onClick={() => void load()} disabled={loading}>
              <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} /> Refresh
            </Button>
          </div>
        }
      />

      {errorMsg && (
        <ErrorState
          title="Could not load live audit trail"
          message={
            ALLOW_DEMO_FALLBACK
              ? `${errorMsg} Showing demo fallback audit rows.`
              : errorMsg
          }
          onRetry={() => void load()}
        />
      )}

      {chainStatus && (
        <div
          className={`flex items-center gap-2.5 rounded-xl border px-4 py-3 text-xs ${
            chainStatus.valid
              ? "border-[#10b981]/35 bg-[#0d221d] text-[#a7f3d0]"
              : "border-[#ef4444]/35 bg-[#270e12] text-[#fecaca]"
          }`}
        >
          {chainStatus.valid ? (
            <CheckCircle2 className="h-4 w-4 text-[#34d399] shrink-0" />
          ) : (
            <ShieldAlert className="h-4 w-4 text-[#f87171] shrink-0" />
          )}
          <span>
            {chainStatus.valid
              ? `Tamper-evident hash chain VALID — verified ${chainStatus.checked} sequential PostgreSQL audit rows.`
              : `Hash chain verification FAILED at row ${chainStatus.broken_at}.`}
          </span>
        </div>
      )}

      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Filter audit logs by severity">
        {(["all", "critical", "warning", "info"] as const).map((s) => (
          <button
            key={s}
            type="button"
            aria-pressed={filter === s}
            onClick={() => setFilter(s)}
            className={`rounded-lg border px-3 py-1.5 text-xs font-medium cursor-pointer ${
              filter === s
                ? "border-[#3b82f6] bg-[#172544] text-[#93c5fd]"
                : "border-[#1e2942] bg-[#0a0f1c] text-[#94a3b8]"
            }`}
          >
            {s}
          </button>
        ))}
      </div>

      {loading && rows.length === 0 ? (
        <LoadingSkeleton rows={4} label="Loading audit log" />
      ) : visible.length === 0 ? (
        <EmptyState
          title="No matching audit events"
          description="Try switching the severity filter or running an action to generate audit records."
        />
      ) : (
      <Card className="overflow-hidden p-4 sm:p-5">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs table-fixed">
            <thead className="border-b border-[#1e2942] text-[10px] uppercase tracking-wider text-[#64748b]">
              <tr>
                <th className="pb-2.5 pr-3 w-[225px]">Time / Actor</th>
                <th className="pb-2.5 pr-3 w-[220px]">Action / Resource</th>
                <th className="pb-2.5 pr-3 w-[88px]">Severity</th>
                <th className="pb-2.5">Detail</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#172036]">
              {visible.map((a) => (
                <tr key={a.id} className="hover:bg-[#10182b] align-top">
                  <td className="py-3 pr-3">
                    <div className="font-mono text-[11px] tabular-nums text-[#94a3b8]">
                      {a.timestamp}
                    </div>
                    <div className="mt-0.5 font-mono text-[11px] text-[#cbd5e1] break-all">
                      {a.actorId}
                      <span className="ml-1 text-[10px] text-[#64748b] whitespace-nowrap">({a.actorType})</span>
                    </div>
                  </td>
                  <td className="py-3 pr-3">
                    <div className="font-mono text-[11px] text-[#93c5fd] break-all">
                      {a.action}
                    </div>
                    <div className="mt-0.5 font-mono text-[10px] text-[#64748b] break-all">
                      {a.resource}
                    </div>
                  </td>
                  <td className="py-3 pr-3">
                    <Pill tone={a.severity === "critical" ? "red" : a.severity === "warning" ? "amber" : "blue"}>
                      {a.severity}
                    </Pill>
                  </td>
                  <td className="py-3 text-[#cbd5e1] leading-relaxed break-words">
                    {a.detail}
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
