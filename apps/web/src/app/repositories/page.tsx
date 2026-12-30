"use client";

import React, { useCallback, useEffect, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Lock, RefreshCw, Search, Upload } from "lucide-react";
import {
  AuthorityPill,
  Button,
  Card,
  ErrorState,
  PageHeader,
  Pill,
  SourceBadge,
  SubTabs,
} from "@/components/ui/primitives";
import { REPOSITORY_DOCS } from "@/lib/mock-data/apila-data";
import { AuthorityClass, RepositoryDocument, SourceType } from "@/types/apila";
import { useIntel } from "@/components/shell/intel-context";
import { ALLOW_DEMO_FALLBACK } from "@/lib/runtime-flags";
import { fetchDocuments } from "@/lib/api-client";

function normalizeSourceType(raw: string): SourceType {
  const s = (raw || "").toLowerCase();
  if (s.includes("jira")) return "jira";
  if (s.includes("github")) return "github";
  if (s.includes("sharepoint") || s.includes("sp_")) return "sharepoint";
  if (s.includes("api") || s.includes("oas") || s.includes("upload")) return "api";
  return "confluence";
}

function normalizeAuthority(raw: string | null | undefined): AuthorityClass {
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

export default function RepositoryExplorerPage() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const { openIntel, pushToast, authReady, selectedProductCode } = useIntel();
  const [items, setItems] = useState<RepositoryDocument[]>(ALLOW_DEMO_FALLBACK ? REPOSITORY_DOCS : []);
  const [sourceMode, setSourceMode] = useState<"live" | "demo">(ALLOW_DEMO_FALLBACK ? "demo" : "live");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const sourceFilter = (searchParams.get("source") || "all") as "all" | SourceType;
  const search = searchParams.get("q") || "";

  const updateParam = useCallback(
    (key: "source" | "q", val: string) => {
      const next = new URLSearchParams(searchParams.toString());
      if (!val || (key === "source" && val === "all")) next.delete(key);
      else next.set(key, val);
      const qs = next.toString();
      router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
    },
    [pathname, router, searchParams]
  );

  const load = useCallback(async () => {
    if (!authReady) {
      if (ALLOW_DEMO_FALLBACK) {
        setItems(REPOSITORY_DOCS);
        setSourceMode("demo");
      }
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const res = await fetchDocuments({ product_code: selectedProductCode });
      if (res.items && res.items.length > 0) {
        setItems(
          res.items.map((d) => ({
            id: d.id,
            productCode: selectedProductCode,
            externalId: d.external_id,
            title: d.title,
            sourceType: normalizeSourceType(d.source_type),
            latestVersion: d.latest_version || "v1",
            versionCount: d.version_count ?? 1,
            approvalStatus: "unknown",
            authorityClass: normalizeAuthority(d.authority_class),
            aclPrincipals:
              d.acl_principals && d.acl_principals.length > 0
                ? d.acl_principals
                : ["all-engineering"],
            extractionStatus:
              d.extraction_status === "failed" ||
              d.extraction_status === "partial"
                ? d.extraction_status
                : "extracted",
            extractionError: d.extraction_error || undefined,
            contentHash: d.content_hash ? d.content_hash.slice(0, 14) : "indexed",
            owner: d.owner || "Product Team",
            url: d.url,
            modifiedAt: d.modified_at
              ? new Date(d.modified_at).toLocaleDateString()
              : "—",
            isMock: res.source_mode === "mock",
          }))
        );
        setSourceMode("live");
      } else {
        setItems(ALLOW_DEMO_FALLBACK ? REPOSITORY_DOCS : []);
        setSourceMode(ALLOW_DEMO_FALLBACK ? "demo" : "live");
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load repository documents.";
      if (ALLOW_DEMO_FALLBACK) {
        setItems(REPOSITORY_DOCS);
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

  const docs = items.filter((d) => {
    const matchSource = sourceFilter === "all" || d.sourceType === sourceFilter;
    const matchText = `${d.title} ${d.externalId} ${d.owner}`.toLowerCase().includes(search.toLowerCase());
    return matchSource && matchText;
  });

  return (
    <div className="space-y-6">
      <SubTabs
        label="Review views"
        tabs={[
          { label: "Evidence", href: "/evidence", active: false },
          { label: "Repositories", href: "/repositories", active: true },
          { label: "Version Compare", href: "/versions", active: false },
          { label: "Quality", href: "/quality", active: false },
        ]}
      />

      <PageHeader
        eyebrow={`Sources · ${selectedProductCode}`}
        title="Repositories"
        description="Search indexed Confluence pages, Jira tickets, SharePoint files, GitHub repos, and OpenAPI specs. Restricted files stay clearly marked."
        actions={
          <div className="flex items-center gap-2">
            <Pill tone={sourceMode === "live" ? "emerald" : "amber"}>
              {sourceMode === "live"
                ? `${items.length} documents`
                : "Preview"}
            </Pill>
            <Button size="sm" variant="outline" onClick={() => void load()} disabled={loading}>
              <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} aria-hidden="true" /> Refresh
            </Button>
            <Button
              size="sm"
              variant="secondary"
              onClick={() => pushToast("Upload API ready via S3 / local storage adapter", "info")}
            >
              <Upload className="h-3.5 w-3.5" aria-hidden="true" /> Upload
            </Button>
          </div>
        }
      />

      {errorMsg && (
        <ErrorState
          title={ALLOW_DEMO_FALLBACK ? "Live repositories unavailable (showing demo fallback)" : "Could not load repositories"}
          message={errorMsg}
          onRetry={() => void load()}
        />
      )}

      <Card className="space-y-4">
        <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <div role="group" aria-label="Filter documents by source type" className="flex flex-wrap gap-1.5">
            {(["all", "confluence", "jira", "sharepoint", "github", "api"] as const).map((s) => (
              <Button
                key={s}
                size="sm"
                aria-pressed={sourceFilter === s}
                variant={sourceFilter === s ? "primary" : "outline"}
                onClick={() => updateParam("source", s)}
              >
                {s === "all" ? `All (${items.length})` : s}
              </Button>
            ))}
          </div>
          <div className="relative w-full md:w-72">
            <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-[#64748b]" aria-hidden="true" />
            <input
              aria-label="Filter documents by title, ID, or owner"
              value={search}
              onChange={(e) => updateParam("q", e.target.value)}
              placeholder="Filter title, ID, owner..."
              className="w-full rounded-lg border border-[#2c3b5e] bg-[#0a0f1c] py-2 pl-9 pr-3 text-xs text-[#f1f5f9] placeholder:text-[#64748b] focus:border-[#3b82f6] focus:outline-none"
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[#1e2942] text-[11px] uppercase tracking-wider text-[#64748b]">
              <tr>
                <th className="pb-2.5 pr-4">Document</th>
                <th className="pb-2.5 pr-4">Source</th>
                <th className="pb-2.5 pr-4">Version</th>
                <th className="pb-2.5 pr-4">Authority</th>
                <th className="pb-2.5 pr-4">ACL</th>
                <th className="pb-2.5 pr-4">Extraction</th>
                <th className="pb-2.5 text-right">Modified</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#172036]">
              {docs.map((d) => (
                <tr
                  key={d.id}
                  onClick={() => openIntel({ kind: "doc", data: d })}
                  className="hover:bg-[#121c33] cursor-pointer"
                >
                  <td className="py-3 pr-4">
                    <div className="font-medium text-[#f1f5f9]">{d.title}</div>
                    <div className="font-mono text-[10px] text-[#64748b]">
                      {d.externalId} · {d.contentHash}
                    </div>
                  </td>
                  <td className="py-3 pr-4"><SourceBadge type={d.sourceType} /></td>
                  <td className="py-3 pr-4 font-mono text-[#cbd5e1]">
                    {d.latestVersion} <span className="text-[#64748b]">({d.versionCount})</span>
                  </td>
                  <td className="py-3 pr-4"><AuthorityPill authority={d.authorityClass} /></td>
                  <td className="py-3 pr-4">
                    <span className="inline-flex items-center gap-1 font-mono text-[10px] text-[#94a3b8]">
                      {d.aclPrincipals.includes("treasury-sec-only") && <Lock className="h-3 w-3 text-[#f87171]" />}
                      {d.aclPrincipals[0]}
                    </span>
                  </td>
                  <td className="py-3 pr-4">
                    <Pill tone={d.extractionStatus === "extracted" ? "emerald" : d.extractionStatus === "partial" ? "amber" : "red"}>
                      {d.extractionStatus}
                    </Pill>
                  </td>
                  <td className="py-3 text-right font-mono text-[11px] tabular-nums text-[#94a3b8]">
                    {d.modifiedAt}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
