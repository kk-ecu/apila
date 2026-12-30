"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  FileCheck2,
  Layers,
  Play,
  Plus,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import { Button, Card, EmptyState, ErrorState, LoadingSkeleton, PageHeader, Pill, SourceBadge } from "@/components/ui/primitives";
import { PRODUCTS } from "@/lib/mock-data/apila-data";
import { useIntel } from "@/components/shell/intel-context";
import { ALLOW_DEMO_FALLBACK } from "@/lib/runtime-flags";
import { createProduct, fetchProducts } from "@/lib/api-client";
import { SourceType } from "@/types/apila";

interface PortfolioCard {
  id: string;
  code: string;
  name: string;
  businessUnit: string;
  owner: string;
  description: string;
  status: string;
  sources: SourceType[];
  sourceBreakdown: Record<string, number>;
  bindingsCount: number;
  erasCount: number;
  sharedDocsCount: number;
  indexedDocs: number;
  componentsCount: number;
  openConflicts: number;
  criticalConflicts: number;
  openGaps: number;
  latestQualityScore: number;
  gatesPassed: boolean;
  lastSyncedAt: string;
  latestDossierId: string;
  lastRunId: string;
}

const PRESETS = [
  {
    id: "simple",
    label: "Simple (1–3 sources)",
    desc: "Fast start from 1 Confluence space or GitHub repo.",
  },
  {
    id: "enterprise",
    label: "Enterprise (Multi-team)",
    desc: "Multiple spaces, Jira projects, SharePoint & repos.",
  },
  {
    id: "legacy_30y",
    label: "Legacy 30-Year Estate",
    desc: "Multi-era archives (mainframe → SOA → cloud) + GitHub code truth.",
  },
];

export default function ProductPortfolioPage() {
  const router = useRouter();
  const {
    authReady,
    selectedProductCode,
    setSelectedProductCode,
    latestRunCode,
    latestDossierId,
    pushToast,
  } = useIntel();
  const [items, setItems] = useState<PortfolioCard[]>(
    ALLOW_DEMO_FALLBACK
      ? PRODUCTS.map((p) => ({
          ...p,
          sourceBreakdown: {},
          bindingsCount: p.sources.length,
          erasCount: 1,
          sharedDocsCount: 0,
        }))
      : []
  );
  const [sourceMode, setSourceMode] = useState<"live" | "demo">(ALLOW_DEMO_FALLBACK ? "demo" : "live");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);
  const [newCode, setNewCode] = useState("");
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newBu, setNewBu] = useState("Engineering");
  const [newPreset, setNewPreset] = useState("legacy_30y");
  const [creating, setCreating] = useState(false);

  const load = useCallback(async () => {
    if (!authReady) return;
    setLoading(true);
    setErrorMsg(null);
    try {
      const rows = await fetchProducts();
      if (rows.length === 0) {
        if (!ALLOW_DEMO_FALLBACK) {
          setItems([]);
          setSourceMode("live");
        }
        return;
      }
      const seen = new Set<string>();
      const mapped: PortfolioCard[] = [];
      for (const raw of rows) {
        const r = raw as unknown as Record<string, unknown>;
        const code = String(r.code || "");
        if (!code || seen.has(code)) continue;
        seen.add(code);
        const mockMatch = PRODUCTS.find((p) => p.code === code);
        const bd = (r.source_breakdown || {}) as Record<string, number>;
        const liveSources = (["confluence", "jira", "sharepoint", "github"] as SourceType[]).filter(
          (k) => Number(bd[k] || 0) > 0
        );
        mapped.push({
          id: String(r.id || code),
          code,
          name: String(r.name || code),
          businessUnit: String(r.business_unit || mockMatch?.businessUnit || "Enterprise"),
          owner: String(r.owner_name || mockMatch?.owner || "Architecture Team"),
          description: String(r.description || mockMatch?.description || "Enrolled product in APILA."),
          status: String(r.status || "active"),
          sources: liveSources.length > 0 ? liveSources : mockMatch?.sources || ["confluence", "jira", "sharepoint"],
          sourceBreakdown: bd,
          bindingsCount: Number(r.bindings_count ?? liveSources.length),
          erasCount: Number(r.eras_count ?? 0),
          sharedDocsCount: Number(r.shared_docs_count ?? 0),
          indexedDocs: Number(r.indexed_docs ?? mockMatch?.indexedDocs ?? 0),
          componentsCount: Number(r.components_count ?? mockMatch?.componentsCount ?? 0),
          openConflicts: Number(r.open_conflicts ?? mockMatch?.openConflicts ?? 0),
          criticalConflicts: Number(r.critical_conflicts ?? mockMatch?.criticalConflicts ?? 0),
          openGaps: Number(r.open_gaps ?? mockMatch?.openGaps ?? 0),
          latestQualityScore: Number(r.latest_quality_score ?? mockMatch?.latestQualityScore ?? 0),
          gatesPassed: typeof r.gates_passed === "boolean" ? r.gates_passed : (mockMatch?.gatesPassed ?? true),
          lastSyncedAt: "Live",
          latestDossierId: latestDossierId || mockMatch?.latestDossierId || "latest",
          lastRunId: String(r.latest_run_code || latestRunCode || mockMatch?.lastRunId || "—"),
        });
      }
      setItems(mapped);
      setSourceMode("live");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load products.";
      setErrorMsg(msg);
      if (!ALLOW_DEMO_FALLBACK) {
        setItems([]);
      }
    } finally {
      setLoading(false);
    }
  }, [authReady, latestDossierId, latestRunCode]);

  useEffect(() => {
    const id = window.setTimeout(() => { void load(); }, 0);
    return () => window.clearTimeout(id);
  }, [load]);

  const handleCreate = async () => {
    if (!newCode.trim() || !newName.trim()) {
      pushToast("Enter both a product code and name.", "error");
      return;
    }
    setCreating(true);
    try {
      const created = await createProduct({
        code: newCode.trim().toUpperCase(),
        name: newName.trim(),
        description: newDesc.trim(),
        business_unit: newBu.trim() || "Engineering",
        metadata: { profile: newPreset },
      });
      pushToast(`Created ${created.code} — now bind your sources!`, "success");
      setShowCreate(false);
      setNewCode("");
      setNewName("");
      setNewDesc("");
      await load();
      router.push(`/products/${encodeURIComponent(created.code)}/sources`);
    } catch (err) {
      pushToast(`Create failed: ${err instanceof Error ? err.message : "error"}`, "error");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Portfolio · Simple to 30+ Year Legacy Estates"
        title="Product Portfolio"
        description="Enroll simple 1-source apps or 30-year legacy systems spanning dozens of Confluence spaces, Jira projects, SharePoint libraries, and GitHub repos."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Pill tone={sourceMode === "live" ? "emerald" : "amber"}>
              {sourceMode === "live"
                ? `${items.length} products`
                : "Preview"}
            </Pill>
            <Button size="sm" variant="secondary" onClick={() => setShowCreate(true)}>
              <Plus className="h-3.5 w-3.5" /> New Product
            </Button>
            <Link href="/workspace">
              <Button size="sm">
                <Play className="h-3.5 w-3.5" /> Configure New Run
              </Button>
            </Link>
          </div>
        }
      />

      {errorMsg && (
        <ErrorState
          title="Could not load product portfolio"
          message={
            ALLOW_DEMO_FALLBACK
              ? `${errorMsg} Showing demo fallback products.`
              : errorMsg
          }
          onRetry={() => void load()}
        />
      )}

      {showCreate && (
        <Card className="border-[#3b82f6]/50 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Sparkles className="h-4 w-4 text-[#38bdf8]" />
              <h2 className="text-sm font-semibold text-[#f1f5f9]">
                Create Product & Jump Straight to Source Binding
              </h2>
            </div>
            <button onClick={() => setShowCreate(false)} className="text-[#64748b] hover:text-[#f1f5f9]">
              <X className="h-4 w-4" />
            </button>
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <input
              value={newCode}
              onChange={(e) => setNewCode(e.target.value)}
              placeholder="Code (e.g. CORE-BANK)"
              className="rounded-lg border border-[#233252] bg-[#0a0f1c] px-3 py-2 font-mono text-xs text-[#f1f5f9]"
            />
            <input
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Product Name"
              className="rounded-lg border border-[#233252] bg-[#0a0f1c] px-3 py-2 text-xs text-[#f1f5f9]"
            />
            <input
              value={newBu}
              onChange={(e) => setNewBu(e.target.value)}
              placeholder="Business Unit"
              className="rounded-lg border border-[#233252] bg-[#0a0f1c] px-3 py-2 text-xs text-[#f1f5f9]"
            />
          </div>
          <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
            {PRESETS.map((pr) => (
              <button
                key={pr.id}
                type="button"
                onClick={() => setNewPreset(pr.id)}
                className={`rounded-lg border p-3 text-left transition ${
                  newPreset === pr.id
                    ? "border-[#3b82f6] bg-[#13203d]"
                    : "border-[#1c2640] bg-[#0a0f1c] hover:border-[#2e3f66]"
                }`}
              >
                <div className="text-xs font-semibold text-[#f1f5f9]">{pr.label}</div>
                <div className="mt-1 text-[11px] text-[#94a3b8]">{pr.desc}</div>
              </button>
            ))}
          </div>
          <div className="flex justify-end gap-2">
            <Button size="sm" variant="outline" onClick={() => setShowCreate(false)}>
              Cancel
            </Button>
            <Button size="sm" onClick={() => void handleCreate()} disabled={creating}>
              <Plus className="h-3.5 w-3.5" /> Create & Configure Sources
            </Button>
          </div>
        </Card>
      )}

      {loading && items.length === 0 ? (
        <LoadingSkeleton rows={4} label="Loading products" />
      ) : items.length === 0 ? (
        <EmptyState
          title="No products enrolled yet"
          description="Create your first product and bind Confluence spaces, Jira projects, SharePoint libraries, or GitHub repos."
          action={
            <Button size="sm" onClick={() => setShowCreate(true)}>
              <Plus className="h-3.5 w-3.5" aria-hidden="true" /> New Product
            </Button>
          }
        />
      ) : (
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {items.map((p) => {
          const isSelected = p.code === selectedProductCode;
          return (
            <Card
              key={p.id}
              interactive
              className={`flex flex-col justify-between gap-5 ${
                isSelected ? "border-[#3b82f6]/60 ring-1 ring-[#3b82f6]/25" : ""
              }`}
            >
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-semibold text-[#60a5fa]">{p.code}</span>
                      <Pill tone={isSelected ? "emerald" : p.status === "pilot" ? "violet" : "slate"}>
                        {isSelected ? "Active Scope" : p.status === "pilot" ? "Release 1 Pilot" : "Active"}
                      </Pill>
                      {p.erasCount > 1 && (
                        <Pill tone="indigo">{p.erasCount} Eras</Pill>
                      )}
                      {p.sharedDocsCount > 0 && (
                        <Pill tone="violet">{p.sharedDocsCount} Shared</Pill>
                      )}
                    </div>
                    <h2 className="mt-1 text-lg font-semibold text-[#f1f5f9]">{p.name}</h2>
                    <p className="text-xs text-[#64748b]">{p.businessUnit} · Owner: {p.owner}</p>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="text-2xl font-semibold tabular-nums text-[#f1f5f9]">
                      {p.latestQualityScore > 0 ? p.latestQualityScore.toFixed(1) : "—"}
                    </div>
                    <div className="mt-1">
                      <Pill tone={p.gatesPassed ? "emerald" : "red"}>
                        {p.gatesPassed ? (
                          <><CheckCircle2 className="h-3 w-3" /> Gates Passed</>
                        ) : (
                          <><ShieldAlert className="h-3 w-3" /> Gate Blocked</>
                        )}
                      </Pill>
                    </div>
                  </div>
                </div>

                <p className="text-xs leading-relaxed text-[#94a3b8]">{p.description}</p>

                <div className="flex flex-wrap items-center gap-1.5">
                  {p.sources.map((s) => {
                    const cnt = p.sourceBreakdown[s];
                    return (
                      <div key={s} className="inline-flex items-center gap-1">
                        <SourceBadge type={s} />
                        {typeof cnt === "number" && cnt > 0 && (
                          <span className="font-mono text-[10px] text-[#94a3b8]">×{cnt}</span>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>

              <div className="space-y-4">
                <div className="grid grid-cols-4 gap-2 rounded-lg border border-[#1a243b] bg-[#0a0f1c] p-3 text-center">
                  <div>
                    <div className="font-mono text-sm font-semibold tabular-nums text-[#f1f5f9]">
                      {p.bindingsCount}
                    </div>
                    <div className="text-[10px] text-[#64748b]">Bindings</div>
                  </div>
                  <div>
                    <div className="font-mono text-sm font-semibold tabular-nums text-[#f1f5f9]">{p.componentsCount}</div>
                    <div className="text-[10px] text-[#64748b]">Components</div>
                  </div>
                  <div>
                    <div className={`font-mono text-sm font-semibold tabular-nums ${p.criticalConflicts > 0 ? "text-[#f87171]" : "text-[#e2e8f0]"}`}>
                      {p.openConflicts}
                    </div>
                    <div className="text-[10px] text-[#64748b]">Conflicts</div>
                  </div>
                  <div>
                    <div className="font-mono text-sm font-semibold tabular-nums text-[#fbbf24]">{p.openGaps}</div>
                    <div className="text-[10px] text-[#64748b]">Gaps</div>
                  </div>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                  <span className="text-[11px] text-[#64748b]">{p.lastSyncedAt}</span>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button
                      size="sm"
                      variant={isSelected ? "outline" : "secondary"}
                      onClick={() => {
                        setSelectedProductCode(p.code);
                        pushToast(`Scoped command centre to ${p.code}`, "success");
                      }}
                    >
                      {isSelected ? "Selected" : "Select"}
                    </Button>
                    <Link href={`/products/${encodeURIComponent(p.code)}/sources`}>
                      <Button size="sm" variant="secondary">
                        <Layers className="h-3 w-3" /> Sources & Eras
                      </Button>
                    </Link>
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => {
                        setSelectedProductCode(p.code);
                        router.push(`/studio/${p.latestDossierId}`);
                      }}
                    >
                      <FileCheck2 className="h-3 w-3" /> Dossier
                    </Button>
                    <Link href={`/runs/${p.lastRunId}`}>
                      <Button size="sm" variant="outline">
                        Run <ArrowRight className="h-3 w-3" />
                      </Button>
                    </Link>
                  </div>
                </div>
              </div>
            </Card>
          );
        })}
      </div>
      )}
    </div>
  );
}
