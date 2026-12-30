"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Check, Flag, RefreshCw, ShieldAlert } from "lucide-react";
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
import { CONFLICTS } from "@/lib/mock-data/apila-data";
import { ConflictRecord } from "@/types/apila";
import { useIntel } from "@/components/shell/intel-context";
import { ALLOW_DEMO_FALLBACK } from "@/lib/runtime-flags";
import {
  ApiConflict,
  decideConflict,
  fetchConflicts,
} from "@/lib/api-client";

function mapApiConflict(c: ApiConflict, productCode: string): ConflictRecord {
  const sev = (["critical", "high", "medium", "low"].includes(c.severity)
    ? c.severity
    : "medium") as ConflictRecord["severity"];
  const status = (["open", "acknowledged", "resolved", "escalated"].includes(
    c.status
  )
    ? c.status
    : "open") as ConflictRecord["status"];
  return {
    id: c.id,
    code: c.conflict_code,
    productCode,
    component: c.component || "General",
    severity: sev,
    summary: c.summary,
    findingACode: c.source_a || "SRC-A",
    findingAClaim: c.claim_a,
    findingASource: c.source_a,
    findingBCode: c.source_b || "SRC-B",
    findingBClaim: c.claim_b,
    findingBSource: c.source_b,
    status,
    resolutionNote: c.resolution_note || undefined,
    detectedAt: c.resolved_by ? `Reviewed by ${c.resolved_by}` : "Live DB",
  };
}

export default function ConflictsPage() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { openIntel, pushToast, authReady, selectedProductCode } = useIntel();
  const [items, setItems] = useState<ConflictRecord[]>(ALLOW_DEMO_FALLBACK ? CONFLICTS : []);
  const [sourceMode, setSourceMode] = useState<"live" | "demo">(ALLOW_DEMO_FALLBACK ? "demo" : "live");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const sevFilter = (searchParams.get("severity") || "all") as "all" | ConflictRecord["severity"];
  const statusFilter = (searchParams.get("status") || "all") as "all" | ConflictRecord["status"];

  const updateFilter = useCallback(
    (key: "severity" | "status", val: string) => {
      const next = new URLSearchParams(searchParams.toString());
      if (val === "all") next.delete(key);
      else next.set(key, val);
      const qs = next.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [pathname, router, searchParams]
  );

  const load = useCallback(async () => {
    if (!authReady) {
      if (ALLOW_DEMO_FALLBACK) {
        setItems(CONFLICTS);
        setSourceMode("demo");
      }
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const rows = await fetchConflicts({
        product_code: selectedProductCode,
        limit: 80,
      });
      setItems(rows.map((c) => mapApiConflict(c, selectedProductCode)));
      setSourceMode("live");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load conflicts from API.";
      if (ALLOW_DEMO_FALLBACK) {
        setItems(CONFLICTS);
        setSourceMode("demo");
      } else {
        setItems([]);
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

  const filtered = useMemo(
    () =>
      items.filter(
        (c) =>
          (sevFilter === "all" || c.severity === sevFilter) &&
          (statusFilter === "all" || c.status === statusFilter)
      ),
    [items, sevFilter, statusFilter]
  );

  const updateStatus = async (
    id: string,
    status: "acknowledged" | "resolved" | "escalated",
    note: string
  ) => {
    if (sourceMode === "live") {
      try {
        await decideConflict(id, status, note);
        setItems((prev) =>
          prev.map((c) => (c.id === id ? { ...c, status, resolutionNote: note } : c))
        );
        pushToast(
          `Conflict persisted as ${status} in PostgreSQL`,
          status === "resolved" ? "success" : "warning"
        );
        return;
      } catch (err) {
        pushToast(
          `Decision failed: ${err instanceof Error ? err.message : "check role"}`,
          "error"
        );
        return;
      }
    }
    setItems((prev) =>
      prev.map((c) => (c.id === id ? { ...c, status, resolutionNote: note } : c))
    );
    pushToast(
      `Conflict marked as ${status} (demo fallback)`,
      status === "resolved" ? "success" : "warning"
    );
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={`Contradictions · ${selectedProductCode}`}
        title="Conflicts"
        description="Cross-repository and version contradictions preserved side-by-side — APILA never silently overwrites conflicting claims."
        actions={
          <div className="flex items-center gap-2">
            <Pill tone={sourceMode === "live" ? "emerald" : "amber"}>
              {sourceMode === "live"
                ? `${items.length} conflicts`
                : "Preview"}
            </Pill>
            <Button size="sm" variant="outline" onClick={() => void load()} disabled={loading}>
              <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} aria-hidden="true" /> Refresh
            </Button>
          </div>
        }
      />

      {errorMsg && (
        <ErrorState
          title={ALLOW_DEMO_FALLBACK ? "Live conflicts unavailable (showing demo fallback)" : "Could not load conflicts"}
          message={errorMsg}
          onRetry={() => void load()}
        />
      )}

      {/* URL-synced Shareable Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="group" aria-label="Filter conflicts by severity" className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-medium text-[#64748b] mr-1">Severity:</span>
          {(["all", "critical", "high", "medium", "low"] as const).map((s) => (
            <Button
              key={s}
              size="sm"
              aria-pressed={sevFilter === s}
              variant={sevFilter === s ? "primary" : "outline"}
              onClick={() => updateFilter("severity", s)}
            >
              {s}
            </Button>
          ))}
        </div>
        <div role="group" aria-label="Filter conflicts by status" className="flex flex-wrap items-center gap-1.5">
          <span className="text-[11px] font-medium text-[#64748b] mr-1">Status:</span>
          {(["all", "open", "acknowledged", "resolved", "escalated"] as const).map((st) => (
            <Button
              key={st}
              size="sm"
              aria-pressed={statusFilter === st}
              variant={statusFilter === st ? "secondary" : "ghost"}
              onClick={() => updateFilter("status", st)}
            >
              {st}
            </Button>
          ))}
        </div>
      </div>

      <div className="space-y-4">
        {loading && items.length === 0 ? (
          <LoadingSkeleton rows={3} label="Loading conflicts" />
        ) : filtered.length === 0 ? (
          <EmptyState
            icon={<ShieldAlert className="h-8 w-8" />}
            title={`No conflicts match for ${selectedProductCode}`}
            description={
              sevFilter !== "all" || statusFilter !== "all"
                ? "Clear your URL-synced severity or status filters to see all preserved contradictions."
                : "No conflicting claims are currently open for this product."
            }
            action={
              sevFilter !== "all" || statusFilter !== "all" ? (
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => router.replace(pathname, { scroll: false })}
                >
                  Clear filters
                </Button>
              ) : undefined
            }
          />
        ) : (
          filtered.map((c) => (
            <Card key={c.id} className="space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      onClick={() => openIntel({ kind: "conflict", data: c })}
                      className="font-mono text-xs font-semibold text-[#60a5fa] hover:underline cursor-pointer"
                    >
                      {c.code}
                    </button>
                    <SeverityPill severity={c.severity} />
                    <Pill tone="slate">{c.component}</Pill>
                    <Pill tone={c.status === "resolved" ? "emerald" : c.status === "escalated" ? "red" : c.status === "acknowledged" ? "blue" : "amber"}>
                      {c.status}
                    </Pill>
                  </div>
                  <h2 className="text-sm font-semibold text-[#f1f5f9]">{c.summary}</h2>
                </div>
                <span className="font-mono text-[11px] text-[#64748b]">{c.detectedAt}</span>
              </div>

              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <div className="rounded-lg border border-[#10b981]/30 bg-[#0c1c19] p-3.5">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-[#6ee7b7]">
                    Claim A · {c.findingASource}
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-[#e2e8f0]">{c.findingAClaim}</p>
                </div>
                <div className="rounded-lg border border-[#ef4444]/30 bg-[#1e1015] p-3.5">
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-[#fca5a5]">
                    Claim B · {c.findingBSource}
                  </div>
                  <p className="mt-1.5 text-xs leading-relaxed text-[#e2e8f0]">{c.findingBClaim}</p>
                </div>
              </div>

              {c.resolutionNote && (
                <p className="text-xs text-[#94a3b8]">
                  <strong className="text-[#cbd5e1]">Note:</strong> {c.resolutionNote}
                </p>
              )}

              <div className="flex flex-wrap items-center gap-2 pt-1">
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => void updateStatus(c.id, "acknowledged", "Acknowledged by architect during review.")}
                >
                  <Check className="h-3 w-3" aria-hidden="true" /> Acknowledge
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void updateStatus(c.id, "resolved", "Ratified via Architecture Board decision record.")}
                >
                  <ShieldAlert className="h-3 w-3" aria-hidden="true" /> Mark Resolved
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  onClick={() => void updateStatus(c.id, "escalated", "Escalated to Principal Architect & Product Owner.")}
                >
                  <Flag className="h-3 w-3" aria-hidden="true" /> Escalate
                </Button>
              </div>
            </Card>
          ))
        )}
      </div>
    </div>
  );
}
