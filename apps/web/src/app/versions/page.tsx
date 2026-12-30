"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ArrowRight, GitBranch, RefreshCw, ShieldCheck } from "lucide-react";
import {
  AuthorityPill,
  Button,
  Card,
  EmptyState,
  ErrorState,
  LoadingSkeleton,
  PageHeader,
  Pill,
  SourceBadge,
  SubTabs,
} from "@/components/ui/primitives";
import { VERSION_LINEAGE } from "@/lib/mock-data/apila-data";
import { useIntel } from "@/components/shell/intel-context";
import { ALLOW_DEMO_FALLBACK } from "@/lib/runtime-flags";
import {
  ApiLineageEdge,
  compareVersions,
  fetchDocumentLineage,
  fetchDocuments,
} from "@/lib/api-client";
import { AuthorityClass, SourceType } from "@/types/apila";

interface LiveVersionItem {
  id: string;
  externalId: string;
  documentGroup: string;
  sourceType: SourceType;
  versionLabel: string;
  date: string;
  author: string;
  approvalStatus: string;
  authorityClass: AuthorityClass;
  authorityRationale: string;
  summary: string;
  excerpt: string;
  contentHash: string;
}

function normSource(raw: string): SourceType {
  const s = (raw || "").toLowerCase();
  if (s.includes("github")) return "github";
  if (s.includes("jira")) return "jira";
  if (s.includes("api") || s.includes("oas") || s.includes("openapi") || s.includes("upload")) return "api";
  if (s.includes("sharepoint") || s === "sp" || s.startsWith("sp_") || s.startsWith("sp-")) return "sharepoint";
  return "confluence";
}

function normAuth(raw: string): AuthorityClass {
  const allowed: AuthorityClass[] = [
    "current_approved",
    "implemented_undocumented",
    "proposed_change",
    "historical",
    "unresolved_contradiction",
    "unresolved",
  ];
  return allowed.includes(raw as AuthorityClass)
    ? (raw as AuthorityClass)
    : "unresolved";
}

export default function VersionComparisonPage() {
  const { authReady, selectedProductCode } = useIntel();
  const [versions, setVersions] = useState<LiveVersionItem[]>(
    ALLOW_DEMO_FALLBACK
      ? VERSION_LINEAGE.map((v) => ({
          ...v,
          externalId: v.documentGroup,
        }))
      : []
  );
  const [edges, setEdges] = useState<ApiLineageEdge[]>([]);
  const [leftId, setLeftId] = useState("ver-3");
  const [rightId, setRightId] = useState("ver-4");
  const [diffLines, setDiffLines] = useState<string[]>([]);
  const [sourceMode, setSourceMode] = useState<"live" | "demo">(ALLOW_DEMO_FALLBACK ? "demo" : "live");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!authReady) {
      if (ALLOW_DEMO_FALLBACK) {
        setVersions(VERSION_LINEAGE.map((v) => ({ ...v, externalId: v.documentGroup })));
        setEdges([]);
        setSourceMode("demo");
      }
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const docsRes = await fetchDocuments({ product_code: selectedProductCode });
      const docItems = docsRes.items || [];
      if (docItems.length === 0) {
        setVersions([]);
        setEdges([]);
        setSourceMode("live");
        return;
      }
      const lineageResults = await Promise.allSettled(
        docItems.map((d) => fetchDocumentLineage(d.id))
      );
      const collected: LiveVersionItem[] = [];
      const edgeMap = new Map<string, ApiLineageEdge>();

      lineageResults.forEach((res, idx) => {
        if (res.status !== "fulfilled") return;
        const doc = docItems[idx];
        const lin = res.value;
        for (const v of lin.versions || []) {
          collected.push({
            id: v.id,
            externalId: lin.external_id,
            documentGroup: `${lin.external_id} · ${doc.title}`,
            sourceType: normSource(doc.source_type),
            versionLabel: v.version_label,
            date: doc.modified_at
              ? new Date(doc.modified_at).toLocaleDateString()
              : "Live",
            author: doc.owner || "Repository Owner",
            approvalStatus: v.approval_status || "unknown",
            authorityClass: normAuth(v.authority_class),
            authorityRationale:
              v.authority_rationale || "Evaluated by Version Intelligence Agent.",
            summary: `${doc.title} (${v.version_label}) — ${v.approval_status} revision in ${doc.source_type}.`,
            excerpt: v.authority_rationale || "Select versions below to inspect unified diff.",
            contentHash: doc.content_hash ? doc.content_hash.slice(0, 12) : v.id.slice(0, 8),
          });
        }
        for (const e of lin.edges || []) {
          const key = `${e.from}|${e.relation_type}|${e.to}`;
          if (!edgeMap.has(key)) edgeMap.set(key, e);
        }
      });

      if (collected.length > 0) {
        const sorted = [...collected].sort((a, b) => {
          const authRank = (v: LiveVersionItem) =>
            v.authorityClass === "current_approved" ? 0 : v.authorityClass === "historical" ? 1 : 2;
          return authRank(a) - authRank(b) || a.externalId.localeCompare(b.externalId);
        });
        setVersions(sorted);
        setEdges(Array.from(edgeMap.values()));
        const archLeft =
          sorted.find((v) => v.authorityClass === "historical") ?? sorted[0];
        const archRight =
          sorted.find((v) => v.authorityClass === "current_approved" && v.id !== archLeft.id) ??
          sorted[Math.min(1, sorted.length - 1)];
        setLeftId(archLeft.id);
        setRightId(archRight.id);
        setSourceMode("live");
      } else {
        setVersions([]);
        setEdges([]);
        setSourceMode("live");
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load document lineage.";
      setErrorMsg(msg);
      if (ALLOW_DEMO_FALLBACK) {
        setSourceMode("demo");
      } else {
        setVersions([]);
        setEdges([]);
      }
    } finally {
      setLoading(false);
    }
  }, [authReady, selectedProductCode]);

  useEffect(() => {
    const id = window.setTimeout(() => {
      void load();
    }, 0);
    return () => window.clearTimeout(id);
  }, [load]);

  const canCompare =
    sourceMode === "live" &&
    Boolean(leftId) &&
    Boolean(rightId) &&
    leftId !== rightId &&
    versions.some((v) => v.id === leftId) &&
    versions.some((v) => v.id === rightId);

  useEffect(() => {
    if (!canCompare) return;
    let cancelled = false;
    void compareVersions(leftId, rightId)
      .then((res) => {
        if (!cancelled) setDiffLines(res.unified_diff || []);
      })
      .catch(() => {
        if (!cancelled) setDiffLines([]);
      });
    return () => {
      cancelled = true;
    };
  }, [canCompare, leftId, rightId]);

  const visibleDiffLines = canCompare ? diffLines : [];

  const left = versions.find((v) => v.id === leftId) ?? versions[0];
  const right = versions.find((v) => v.id === rightId) ?? versions[Math.min(1, versions.length - 1)];

  return (
    <div className="space-y-6">
      <SubTabs
        label="Review views"
        tabs={[
          { label: "Evidence", href: "/evidence", active: false },
          { label: "Repositories", href: "/repositories", active: false },
          { label: "Version Compare", href: "/versions", active: true },
          { label: "Quality", href: "/quality", active: false },
        ]}
      />

      <PageHeader
        eyebrow={`Version History · ${selectedProductCode}`}
        title="Version Compare"
        description="Compare document revisions side-by-side across sources. Authority depends on approval status and ownership, not just newest timestamp."
        actions={
          <div className="flex items-center gap-2">
            <Pill tone={sourceMode === "live" ? "emerald" : "amber"}>
              {sourceMode === "live"
                ? `${versions.length} revisions · ${edges.length} links`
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
          title="Could not load version lineage"
          message={
            ALLOW_DEMO_FALLBACK
              ? `${errorMsg} Showing preview lineage.`
              : errorMsg
          }
          onRetry={() => void load()}
        />
      )}

      {loading && versions.length === 0 ? (
        <LoadingSkeleton rows={4} label="Loading document versions" />
      ) : versions.length === 0 ? (
        <EmptyState
          title={`No document versions for ${selectedProductCode}`}
          description="Sync connected spaces or run research to index document revisions for comparison."
        />
      ) : (
      <>

      {/* Horizontal Lineage Rail */}
      <Card>
        <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#64748b] mb-4">
          Revision & Drift Timeline ({versions.length} indexed revisions)
        </p>
        <div className="flex flex-wrap items-center gap-2">
          {versions.map((v, idx) => (
            <React.Fragment key={v.id}>
              <button
                onClick={() => setRightId(v.id)}
                className={`rounded-xl border px-3 py-2 text-left transition cursor-pointer ${
                  v.id === rightId
                    ? "border-[#3b82f6] bg-[#13213f]"
                    : v.id === leftId
                    ? "border-[#7c3aed] bg-[#1b1433]"
                    : "border-[#1e2942] bg-[#0a0f1c] hover:border-[#2c3b5e]"
                }`}
              >
                <div className="flex items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-[#f1f5f9]">
                    {v.externalId}
                  </span>
                  <span className="font-mono text-[10px] text-[#93c5fd]">{v.versionLabel}</span>
                </div>
                <div className="mt-1 flex items-center gap-1.5">
                  <SourceBadge type={v.sourceType} />
                </div>
              </button>
              {idx < versions.length - 1 && (
                <ArrowRight className="h-3.5 w-3.5 text-[#334155] shrink-0" />
              )}
            </React.Fragment>
          ))}
        </div>
      </Card>

      {/* Side-by-Side Comparison */}
      {left && right ? (
      <>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {[
          { label: "Baseline (Left)", value: leftId, setValue: setLeftId, rec: left, ring: "border-[#7c3aed]/40" },
          { label: "Compared (Right)", value: rightId, setValue: setRightId, rec: right, ring: "border-[#3b82f6]/40" },
        ].map(({ label, value, setValue, rec, ring }) => (
          <Card key={label} className={`space-y-4 ${ring}`}>
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-[#94a3b8]">{label}</span>
              <select
                value={value}
                onChange={(e) => setValue(e.target.value)}
                className="max-w-[280px] rounded-lg border border-[#2c3b5e] bg-[#0a0f1c] px-2.5 py-1.5 text-xs text-[#f1f5f9] focus:outline-none"
              >
                {versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    {v.externalId} · {v.versionLabel} ({v.sourceType})
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-wrap gap-1.5">
              <SourceBadge type={rec.sourceType} />
              <AuthorityPill authority={rec.authorityClass} />
              <Pill tone="slate">Approval: {rec.approvalStatus}</Pill>
            </div>

            <div>
              <h3 className="text-sm font-semibold text-[#f1f5f9]">
                {rec.documentGroup} — {rec.versionLabel}
              </h3>
              <p className="text-[11px] text-[#64748b] mt-0.5">
                Owner: {rec.author} · Date: {rec.date} · {rec.contentHash}
              </p>
            </div>

            <div className="rounded-lg border border-[#1e2942] bg-[#0a0f1c] p-3.5 text-xs leading-relaxed text-[#e2e8f0]">
              <p className="font-medium text-[#94a3b8] mb-1">Revision Summary</p>
              <p>{rec.summary}</p>
            </div>

            <div className="rounded-lg border border-[#10b981]/25 bg-[#10b981]/8 p-3 text-xs">
              <div className="flex items-center gap-1.5 font-semibold text-[#6ee7b7] mb-1">
                <ShieldCheck className="h-3.5 w-3.5" />
                Authority Assessment
              </div>
              <p className="text-[#d1fae5] leading-relaxed">{rec.authorityRationale}</p>
            </div>
          </Card>
        ))}
      </div>

      {/* Live Unified Diff */}
      <Card className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-[#f1f5f9]">
            Unified Content Diff ({left.externalId} {left.versionLabel} → {right.externalId} {right.versionLabel})
          </h2>
          <Pill tone="slate">{visibleDiffLines.length} lines</Pill>
        </div>
        {visibleDiffLines.length === 0 ? (
          <p className="text-xs text-[#64748b]">
            {sourceMode === "live"
              ? "No textual difference returned (versions may have identical content or one artifact failed extraction)."
              : "Connect to the live API to compute unified diffs from stored snapshots."}
          </p>
        ) : (
          <pre className="max-h-72 overflow-auto rounded-lg border border-[#1e2942] bg-[#070b14] p-3 font-mono text-[11px] leading-relaxed">
            {visibleDiffLines.map((line, i) => (
              <div
                key={i}
                className={
                  line.startsWith("+") && !line.startsWith("+++")
                    ? "text-[#6ee7b7] bg-[#10b981]/10 px-1"
                    : line.startsWith("-") && !line.startsWith("---")
                    ? "text-[#fca5a5] bg-[#ef4444]/10 px-1"
                    : line.startsWith("@@")
                    ? "text-[#93c5fd] px-1"
                    : "text-[#94a3b8] px-1"
                }
              >
                {line || " "}
              </div>
            ))}
          </pre>
        )}
      </Card>
      </>
      ) : (
        <Card className="py-10 text-center text-xs text-[#64748b]">
          {loading
            ? "Loading document versions from PostgreSQL…"
            : "No document versions available for comparison yet. Sync a repository or run discovery first."}
        </Card>
      )}

      {/* Live Lineage Edges */}
      {edges.length > 0 && (
        <Card className="space-y-3">
          <div className="flex items-center gap-2">
            <GitBranch className="h-4 w-4 text-[#a78bfa]" />
            <h2 className="text-sm font-semibold text-[#f1f5f9]">
              Discovered Lineage Graph Edges ({edges.length})
            </h2>
          </div>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
            {edges.slice(0, 12).map((e, idx) => (
              <div
                key={idx}
                className="rounded-lg border border-[#1e2942] bg-[#0a0f1c] px-3 py-2 text-xs flex flex-col gap-1"
              >
                <div className="flex flex-wrap items-center gap-1.5 font-mono text-[11px]">
                  <span className="text-[#93c5fd]">{e.from}</span>
                  <Pill tone="violet">{e.relation_type}</Pill>
                  <span className="text-[#e2e8f0]">{e.to}</span>
                </div>
                {e.evidence_note && (
                  <p className="text-[11px] text-[#94a3b8]">{e.evidence_note}</p>
                )}
              </div>
            ))}
          </div>
        </Card>
      )}
      </>
      )}
    </div>
  );
}
