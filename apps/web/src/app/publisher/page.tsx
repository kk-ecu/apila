"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ExternalLink, Lock, RefreshCw, ShieldAlert, XCircle } from "lucide-react";
import { Button, Card, EmptyState, ErrorState, LoadingSkeleton, PageHeader, Pill } from "@/components/ui/primitives";
import { PUBLICATIONS } from "@/lib/mock-data/apila-data";
import { PublicationRequest } from "@/types/apila";
import { useIntel } from "@/components/shell/intel-context";
import { ALLOW_DEMO_FALLBACK } from "@/lib/runtime-flags";
import {
  approvePublication,
  fetchPublicationDiff,
  fetchPublications,
  rejectPublication,
} from "@/lib/api-client";

export default function ConfluencePublisherPage() {
  const { pushToast, authReady, selectedProductCode } = useIntel();
  const [requests, setRequests] = useState<PublicationRequest[]>(ALLOW_DEMO_FALLBACK ? PUBLICATIONS : []);
  const [sourceMode, setSourceMode] = useState<"live" | "demo">(ALLOW_DEMO_FALLBACK ? "demo" : "live");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!authReady) {
      if (ALLOW_DEMO_FALLBACK) {
        setRequests(PUBLICATIONS);
        setSourceMode("demo");
      }
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const rows = await fetchPublications(selectedProductCode);
      const enriched: PublicationRequest[] = await Promise.all(
        rows.slice(0, 20).map(async (r) => {
          let oldExcerpt = "(Baseline Confluence page snapshot)";
          let newExcerpt = "Approved dossier snapshot ready for promotion.";
          try {
            const diff = await fetchPublicationDiff(r.id);
            oldExcerpt = diff.existing_excerpt || oldExcerpt;
            newExcerpt = diff.proposed_excerpt || newExcerpt;
          } catch {
            // keep summary excerpt
          }
          return {
            id: r.id,
            dossierId: r.dossier_id,
            productCode: r.product_code || selectedProductCode,
            dossierTitle: r.dossier_title || `Dossier ${r.dossier_id.slice(0, 8)}`,
            targetSpaceKey: r.target_space_key,
            targetTier: (r.target_tier === "authoritative_space"
              ? "authoritative_space"
              : "draft_space") as PublicationRequest["targetTier"],
            targetPageTitle: r.target_page_title,
            status: r.status as PublicationRequest["status"],
            requestedBy: r.requested_by,
            requestedAt: r.requested_at
              ? new Date(r.requested_at).toLocaleString()
              : "Recent",
            gatesPassed: r.gates_passed,
            criticalDefects: r.critical_defects,
            confluenceUrl: r.published_url || undefined,
            diffSummary:
              r.confluence_version != null
                ? `Published version v${r.confluence_version} to space ${r.target_space_key}`
                : `Promotion request targeting ${r.target_space_key}`,
            oldExcerpt,
            newExcerpt,
          };
        })
      );
      setRequests(enriched);
      setSourceMode("live");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load publication requests.";
      setErrorMsg(msg);
      if (ALLOW_DEMO_FALLBACK) {
        setRequests(PUBLICATIONS);
        setSourceMode("demo");
      } else {
        setRequests([]);
      }
    } finally {
      setLoading(false);
    }
  }, [authReady, selectedProductCode]);

  useEffect(() => {
    const id = window.setTimeout(() => { void load(); }, 0);
    return () => window.clearTimeout(id);
  }, [load]);

  const decide = async (id: string, status: "approved" | "rejected") => {
    if (sourceMode === "live") {
      try {
        if (status === "approved") {
          await approvePublication(id, "Approved via APILA Command Centre");
        } else {
          await rejectPublication(id, "Rejected via APILA Command Centre — rework requested");
        }
        await load();
        pushToast(
          status === "approved"
            ? "Approved & published in PostgreSQL"
            : "Rejected — targeted rework logged",
          status === "approved" ? "success" : "warning"
        );
      } catch (err) {
        pushToast(
          `Blocked: ${err instanceof Error ? err.message : "check role or gates"}`,
          "error"
        );
      }
      return;
    }
    setRequests((prev) => prev.map((r) => (r.id === id ? { ...r, status } : r)));
    pushToast(
      status === "approved"
        ? "Approved (demo fallback)"
        : "Rejected (demo fallback)",
      status === "approved" ? "success" : "warning"
    );
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={`Governed Publishing Boundary · ${selectedProductCode}`}
        title="Confluence Publisher"
        description="Deterministic publishing pipeline: draft spaces may auto-publish with warning banners; authoritative enterprise spaces strictly require passed quality gates and human sign-off."
        actions={
          <div className="flex items-center gap-2">
            <Pill tone={sourceMode === "live" ? "emerald" : "amber"}>
              {sourceMode === "live"
                ? `${requests.length} requests`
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
          title="Could not load publication queue"
          message={
            ALLOW_DEMO_FALLBACK
              ? `${errorMsg} Showing demo fallback requests.`
              : errorMsg
          }
          onRetry={() => void load()}
        />
      )}

      {loading && requests.length === 0 ? (
        <LoadingSkeleton rows={3} label="Loading publication queue" />
      ) : requests.length === 0 ? (
        <EmptyState
          title={`No publish requests for ${selectedProductCode}`}
          description="Generate a dossier and submit it from Document Studio to review and approve Confluence updates here."
        />
      ) : (
      <div className="space-y-4">
        {requests.map((r) => (
          <Card key={r.id} className="space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Pill tone={r.targetTier === "authoritative_space" ? "violet" : "blue"}>
                    {r.targetTier === "authoritative_space" ? (
                      <><Lock className="h-3 w-3" /> Authoritative Space</>
                    ) : (
                      "Draft Space"
                    )}
                  </Pill>
                  <Pill tone="slate">{r.targetSpaceKey}</Pill>
                  <Pill
                    tone={
                      r.status === "published" || r.status === "approved"
                        ? "emerald"
                        : r.status === "blocked_by_gate" || r.status === "rejected"
                        ? "red"
                        : "amber"
                    }
                  >
                    {r.status.replace(/_/g, " ")}
                  </Pill>
                </div>
                <h2 className="text-base font-semibold text-[#f1f5f9]">{r.targetPageTitle}</h2>
                <p className="text-xs text-[#64748b]">
                  {r.dossierTitle} · Requested by {r.requestedBy} · {r.requestedAt}
                </p>
              </div>
              <Pill tone={r.gatesPassed ? "emerald" : "red"}>
                {r.gatesPassed ? (
                  <><CheckCircle2 className="h-3 w-3" /> Gates Passed</>
                ) : (
                  <><ShieldAlert className="h-3 w-3" /> {r.criticalDefects} Critical Block(s)</>
                )}
              </Pill>
            </div>

            <p className="text-xs text-[#cbd5e1]">{r.diffSummary}</p>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-2 text-xs font-mono">
              <div className="rounded-lg border border-[#1e2942] bg-[#0a0f1c] p-3">
                <div className="text-[10px] uppercase tracking-wider text-[#64748b] mb-1">Existing Confluence Page</div>
                <div className="text-[#94a3b8] whitespace-pre-wrap break-words">{r.oldExcerpt}</div>
              </div>
              <div className="rounded-lg border border-[#25324f] bg-[#10192d] p-3">
                <div className="text-[10px] uppercase tracking-wider text-[#93c5fd] mb-1">Proposed Update</div>
                <div className="text-[#f1f5f9] whitespace-pre-wrap break-words">{r.newExcerpt}</div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {r.confluenceUrl && (
                <span className="inline-flex items-center gap-1 text-xs text-[#60a5fa]">
                  <ExternalLink className="h-3 w-3" /> {r.confluenceUrl}
                </span>
              )}
              {r.targetTier === "authoritative_space" && r.status === "pending_approval" && (
                <>
                  <Button size="sm" onClick={() => void decide(r.id, "approved")}>
                    <CheckCircle2 className="h-3.5 w-3.5" /> Approve & Publish
                  </Button>
                  <Button size="sm" variant="danger" onClick={() => void decide(r.id, "rejected")}>
                    <XCircle className="h-3.5 w-3.5" /> Reject w/ Feedback
                  </Button>
                </>
              )}
              {r.status === "blocked_by_gate" && (
                <Button size="sm" disabled>
                  <Lock className="h-3.5 w-3.5" /> Locked by Quality Gate
                </Button>
              )}
            </div>
          </Card>
        ))}
      </div>
      )}
    </div>
  );
}
