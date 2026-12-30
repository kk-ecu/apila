"use client";

import React, { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { ExternalLink, RefreshCw, Search } from "lucide-react";
import {
  Button,
  Card,
  ErrorState,
  EvidenceStatusPill,
  PageHeader,
  Pill,
  SourceBadge,
  SubTabs,
} from "@/components/ui/primitives";
import { FINDINGS } from "@/lib/mock-data/apila-data";
import { EvidenceStatus, Finding, SourceType } from "@/types/apila";
import { useIntel } from "@/components/shell/intel-context";
import { ALLOW_DEMO_FALLBACK } from "@/lib/runtime-flags";
import { ApiFinding, fetchFindings } from "@/lib/api-client";

function inferSourceType(url: string | null): SourceType {
  const s = (url ?? "").toLowerCase();
  if (s.includes("jira")) return "jira";
  if (s.includes("sharepoint") || s.includes("sp-")) return "sharepoint";
  if (s.includes("oas") || s.includes("api") || s.includes("swagger")) return "api";
  return "confluence";
}

function mapApiFinding(f: ApiFinding): Finding {
  const allowedStatuses: EvidenceStatus[] = [
    "verified",
    "partially_verified",
    "inferred",
    "historical",
    "conflicting",
    "unsupported",
    "needs_human_validation",
  ];
  const allowedCategories: Finding["category"][] = [
    "architecture",
    "requirement",
    "integration",
    "api",
    "security",
    "ops",
  ];
  const raw = f.evidence_status as EvidenceStatus;
  const evidenceStatus: EvidenceStatus = allowedStatuses.includes(raw)
    ? raw
    : "needs_human_validation";
  const category: Finding["category"] = allowedCategories.includes(
    f.category as Finding["category"]
  )
    ? (f.category as Finding["category"])
    : "architecture";
  return {
    id: f.id,
    code: f.finding_code,
    productCode: f.product_code || "PAY-CORE",
    component: f.component || "General",
    category,
    claim: f.claim,
    isMaterial: f.is_material,
    evidenceStatus,
    validity: (f.validity as Finding["validity"]) || "current",
    confidence: f.confidence ?? 0.5,
    confidenceMethod:
      f.confidence_method || "Calibrated against indexed PostgreSQL evidence",
    reviewStatus: (f.review_status as Finding["reviewStatus"]) || "pending",
    reviewerNotes: f.reviewer_notes || undefined,
    createdByAgent: f.created_by_agent || "researcher_agent",
    verifiedByAgent: f.verified_by_agent || "fact_checker_agent",
    dossierSections: [1, 6],
    evidence: (f.evidence || []).map((ev) => ({
      source: inferSourceType(ev.source_url),
      documentId: ev.document_version_id.slice(0, 8),
      title: ev.source_section || "Source Passage",
      version: "live",
      section: ev.source_section || "Referenced section",
      excerpt: ev.excerpt,
      url: ev.source_url || "#",
      stance:
        ev.stance === "contradicts" || ev.stance === "supports"
          ? ev.stance
          : "contextualises",
    })),
  };
}

export default function EvidenceExplorerPage() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { openIntel, authReady, selectedProductCode, backendState } = useIntel();
  const [items, setItems] = useState<Finding[]>(ALLOW_DEMO_FALLBACK ? FINDINGS : []);
  const [sourceMode, setSourceMode] = useState<"live" | "demo">(ALLOW_DEMO_FALLBACK ? "demo" : "live");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const statusFilter = (searchParams.get("status") || "all") as "all" | EvidenceStatus;
  const query = searchParams.get("q") || "";

  const updateParam = useCallback(
    (key: "status" | "q", val: string) => {
      const next = new URLSearchParams(searchParams.toString());
      if (!val || (key === "status" && val === "all")) next.delete(key);
      else next.set(key, val);
      const qs = next.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [pathname, router, searchParams]
  );

  const load = useCallback(async () => {
    if (!authReady) {
      if (ALLOW_DEMO_FALLBACK) {
        setItems(FINDINGS);
        setSourceMode("demo");
      }
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const rows = await fetchFindings({
        product_code: selectedProductCode,
        limit: 120,
      });
      setItems(rows.map(mapApiFinding));
      setSourceMode("live");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load evidence findings.";
      if (ALLOW_DEMO_FALLBACK) {
        setItems(FINDINGS);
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

  const filtered = items.filter((f) => {
    const matchStatus = statusFilter === "all" || f.evidenceStatus === statusFilter;
    const matchQuery = `${f.code} ${f.claim} ${f.component} ${f.category}`
      .toLowerCase()
      .includes(query.toLowerCase());
    return matchStatus && matchQuery;
  });

  return (
    <div className="space-y-6">
      <SubTabs
        label="Review views"
        tabs={[
          { label: "Evidence", href: "/evidence", active: true },
          { label: "Repositories", href: "/repositories", active: false },
          { label: "Version Compare", href: "/versions", active: false },
          { label: "Quality", href: "/quality", active: false },
        ]}
      />

      <PageHeader
        eyebrow={`Claims & Citations · ${selectedProductCode}`}
        title="Evidence"
        description="Every material statement links directly to source passages, versions, and confidence basis. Click any row to inspect details."
        actions={
          <div className="flex items-center gap-2">
            <Pill tone={sourceMode === "live" ? "emerald" : "amber"}>
              {sourceMode === "live"
                ? `${items.length} findings`
                : backendState === "checking"
                ? "Connecting…"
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
          title={ALLOW_DEMO_FALLBACK ? "Live evidence unavailable (showing demo fallback)" : "Could not load evidence"}
          message={errorMsg}
          onRetry={() => void load()}
        />
      )}

      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div role="group" aria-label="Filter findings by evidence status" className="flex flex-wrap gap-1.5">
          {(["all", "verified", "conflicting", "unsupported", "historical", "inferred"] as const).map((s) => (
            <Button
              key={s}
              size="sm"
              aria-pressed={statusFilter === s}
              variant={statusFilter === s ? "primary" : "outline"}
              onClick={() => updateParam("status", s)}
            >
              {s === "all" ? `All Findings (${items.length})` : s}
            </Button>
          ))}
        </div>
        <div className="relative w-full md:w-80">
          <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-[#64748b]" aria-hidden="true" />
          <input
            aria-label="Search claims, components, and categories"
            value={query}
            onChange={(e) => updateParam("q", e.target.value)}
            placeholder="Hybrid search claims, components..."
            className="w-full rounded-lg border border-[#2c3b5e] bg-[#0a0f1c] py-2 pl-9 pr-3 text-xs text-[#f1f5f9] placeholder:text-[#64748b] focus:border-[#3b82f6] focus:outline-none"
          />
        </div>
      </div>

      <div className="space-y-3">
        {filtered.map((f) => (
          <div
            key={f.id}
            onClick={() => openIntel({ kind: "finding", data: f })}
            className="apila-card apila-card-interactive rounded-xl p-5 cursor-pointer"
          >
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-mono text-xs font-semibold text-[#60a5fa]">{f.code}</span>
                <EvidenceStatusPill status={f.evidenceStatus} />
                <Pill tone="slate">{f.component}</Pill>
                <Pill tone="indigo">{f.category}</Pill>
                {f.isMaterial && <Pill tone="blue">Material Claim</Pill>}
              </div>
              <div className="font-mono text-xs tabular-nums text-[#cbd5e1]">
                Confidence: {Math.round(f.confidence * 100)}%
              </div>
            </div>

            <p className="mt-3 text-sm leading-relaxed text-[#f1f5f9]">{f.claim}</p>

            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#64748b]">
              <div className="flex flex-wrap items-center gap-2">
                {f.evidence.length === 0 ? (
                  <span className="italic text-[#c4b5fd]">No attached source — marked Inference</span>
                ) : (
                  f.evidence.slice(0, 3).map((ev, i) => (
                    <span key={i} className="inline-flex items-center gap-1.5">
                      <SourceBadge type={ev.source} />
                      <span className="font-mono text-[#94a3b8]">{ev.documentId} ({ev.version})</span>
                      <ExternalLink className="h-3 w-3" />
                    </span>
                  ))
                )}
              </div>
              <span>
                Verified by <span className="font-mono text-[#93c5fd]">{f.verifiedByAgent}</span>
              </span>
            </div>
          </div>
        ))}
        {filtered.length === 0 && (
          <Card className="text-center text-xs text-[#64748b] py-10">
            {loading
              ? `Loading findings for ${selectedProductCode}…`
              : `No findings found for ${selectedProductCode} matching your filter. Launch a run from Quick Setup or Workspace.`}
          </Card>
        )}
      </div>
    </div>
  );
}
