"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  ArrowLeft,
  ChevronDown,
  ChevronRight,
  Clock,
  GitBranch,
  Layers,
  Link2,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";
import { Button, Card, ConfirmDialog, PageHeader, Pill, SourceBadge } from "@/components/ui/primitives";
import { useIntel } from "@/components/shell/intel-context";
import {
  ApiConnector,
  ApiEraBucket,
  ApiProductTimeline,
  ApiSharedDoc,
  ApiSourceBinding,
  createProductBindingsBulk,
  deleteProductBinding,
  fetchConnectors,
  fetchProductBindings,
  fetchProductTimeline,
  fetchSharedDocuments,
  syncProductBindings,
  updateProductBinding,
} from "@/lib/api-client";
import { SourceType } from "@/types/apila";

function toSourceType(raw: string): SourceType {
  const s = raw.toLowerCase();
  if (s.includes("github")) return "github";
  if (s.includes("jira")) return "jira";
  if (s.includes("sharepoint")) return "sharepoint";
  if (s.includes("api") || s.includes("upload")) return "api";
  return "confluence";
}

function defaultScopeType(connectorType: string): string {
  const s = connectorType.toLowerCase();
  if (s.includes("github")) return "repo";
  if (s.includes("jira")) return "project";
  if (s.includes("sharepoint")) return "library";
  return "space";
}

function scopePlaceholder(connectorType: string): string {
  const s = connectorType.toLowerCase();
  if (s.includes("github")) return "org/core-ledger-api\norg/core-ledger-infra\norg:my-legacy-org";
  if (s.includes("jira")) return "CLED\nCLED-SEC\nMAINFRAME_MIG";
  if (s.includes("sharepoint")) return "/sites/arch/LEDGER\n/sites/heritage/1998";
  return "LEDGERARCH\nLEDGER-OPS\nCL_2008_ARCHIVE";
}

const ERA_PRESETS = [
  "2022-Present Cloud",
  "2008-2016 SOA / ESB",
  "1998-2007 Mainframe",
  "Current Approved",
  "Legacy Archive",
];

export default function ProductSourcesAndErasPage() {
  const params = useParams<{ productCode: string }>();
  const productCode = decodeURIComponent(String(params?.productCode || "PAY-CORE")).toUpperCase();
  const { authReady, pushToast, setSelectedProductCode } = useIntel();

  const [bindings, setBindings] = useState<ApiSourceBinding[]>([]);
  const [connectors, setConnectors] = useState<ApiConnector[]>([]);
  const [timeline, setTimeline] = useState<ApiProductTimeline | null>(null);
  const [sharedDocs, setSharedDocs] = useState<ApiSharedDoc[]>([]);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [syncSummary, setSyncSummary] = useState<string | null>(null);

  // Bulk-add composer state (simple first, advanced collapsed)
  const [selectedConnectorId, setSelectedConnectorId] = useState("");
  const [rawScopes, setRawScopes] = useState("");
  const [eraLabel, setEraLabel] = useState("2022-Present Cloud");
  const [isAuthoritative, setIsAuthoritative] = useState(true);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [priorityWeight, setPriorityWeight] = useState("1.0");
  const [sinceDate, setSinceDate] = useState("");
  const [untilDate, setUntilDate] = useState("");
  const [maxRevisions, setMaxRevisions] = useState("");
  const [includePatterns, setIncludePatterns] = useState("");
  const [excludePatterns, setExcludePatterns] = useState("");
  const [adding, setAdding] = useState(false);
  const [pendingConfirm, setPendingConfirm] = useState<
    | { kind: "delete"; binding: ApiSourceBinding }
    | { kind: "reset_cursor"; binding: ApiSourceBinding }
    | null
  >(null);
  const [confirmBusy, setConfirmBusy] = useState(false);

  const loadAll = useCallback(async () => {
    if (!authReady) return;
    setLoading(true);
    try {
      const [bRows, cRows, tl, sh] = await Promise.all([
        fetchProductBindings(productCode),
        fetchConnectors(),
        fetchProductTimeline(productCode),
        fetchSharedDocuments(productCode),
      ]);
      setBindings(bRows);
      setConnectors(cRows);
      setTimeline(tl);
      setSharedDocs(sh);
      setSelectedConnectorId((prev) => prev || cRows[0]?.id || "");
    } catch (err) {
      pushToast(
        `Failed to load sources for ${productCode}: ${err instanceof Error ? err.message : "error"}`,
        "error"
      );
    } finally {
      setLoading(false);
    }
  }, [authReady, productCode, pushToast]);

  useEffect(() => {
    const id = window.setTimeout(() => {
      setSelectedProductCode(productCode);
      void loadAll();
    }, 0);
    return () => window.clearTimeout(id);
  }, [loadAll, productCode, setSelectedProductCode]);

  const activeConnector = connectors.find((c) => c.id === selectedConnectorId);

  const parsedScopes = useMemo(
    () =>
      Array.from(
        new Set(
          rawScopes
            .split(/[\n,;]+/)
            .map((s) => s.trim())
            .filter(Boolean)
        )
      ),
    [rawScopes]
  );

  const groupedByEra = useMemo(() => {
    const map = new Map<string, ApiSourceBinding[]>();
    for (const b of bindings) {
      const key = b.era_label || "Unassigned / General";
      if (!map.has(key)) map.set(key, []);
      map.get(key)!.push(b);
    }
    return Array.from(map.entries());
  }, [bindings]);

  const handleBulkAdd = async () => {
    if (!selectedConnectorId || parsedScopes.length === 0) {
      pushToast("Choose a connector and paste at least 1 space, project, library, or repo.", "error");
      return;
    }
    setAdding(true);
    try {
      const res = await createProductBindingsBulk(productCode, {
        connector_id: selectedConnectorId,
        scope_type: defaultScopeType(activeConnector?.connector_type || "confluence"),
        scope_values: parsedScopes,
        is_authoritative: isAuthoritative,
        era_label: eraLabel.trim() || null,
        priority_weight: Number(priorityWeight) || 1.0,
        since_date: sinceDate || null,
        until_date: untilDate || null,
        max_revisions: maxRevisions ? Number(maxRevisions) : null,
        include_patterns: includePatterns
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        exclude_patterns: excludePatterns
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
      });
      pushToast(
        `Added ${res.created_count} source binding(s)${res.skipped_count ? ` (${res.skipped_count} already linked)` : ""}`,
        "success"
      );
      setRawScopes("");
      await loadAll();
    } catch (err) {
      pushToast(`Add failed: ${err instanceof Error ? err.message : "error"}`, "error");
    } finally {
      setAdding(false);
    }
  };

  const handleToggle = async (
    b: ApiSourceBinding,
    patch: Partial<{ enabled: boolean; is_authoritative: boolean; reset_cursor: boolean }>
  ) => {
    try {
      await updateProductBinding(productCode, b.id, patch);
      await loadAll();
      pushToast(
        patch.reset_cursor
          ? `Cursor reset for ${b.scope_value}`
          : `Updated ${b.scope_value}`,
        "success"
      );
    } catch (err) {
      pushToast(`Update failed: ${err instanceof Error ? err.message : "error"}`, "error");
    }
  };

  const handleDelete = async (b: ApiSourceBinding) => {
    try {
      await deleteProductBinding(productCode, b.id);
      await loadAll();
      pushToast(`Unlinked ${b.scope_value}`, "info");
    } catch (err) {
      pushToast(`Delete failed: ${err instanceof Error ? err.message : "error"}`, "error");
    }
  };

  const handleFanoutSync = async (opts: {
    only_authoritative?: boolean;
    dry_run?: boolean;
    resume_cursors?: boolean;
  }) => {
    setSyncing(true);
    setSyncSummary(null);
    try {
      const res = await syncProductBindings(productCode, {
        only_authoritative: opts.only_authoritative,
        dry_run: opts.dry_run,
        resume_cursors: opts.resume_cursors ?? true,
      });
      if (opts.dry_run) {
        const count = Number(res.bindings_planned ?? 0);
        setSyncSummary(`Dry-run plan ready: ${count} enabled binding(s) queued in priority order.`);
        pushToast(`Sync plan previewed (${count} bindings)`, "info");
      } else {
        const t = (res.totals || {}) as Record<string, number>;
        setSyncSummary(
          `Synced ${String(res.bindings_synced ?? 0)} binding(s) · ${t.items_scanned ?? 0} scanned · ${t.items_changed ?? 0} new/updated · ${t.shared_linked ?? 0} shared linked · ${t.acl_denied ?? 0} ACL denied`
        );
        pushToast(`Fan-out sync finished for ${productCode}`, "success");
        await loadAll();
      }
    } catch (err) {
      pushToast(`Sync failed: ${err instanceof Error ? err.message : "error"}`, "error");
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={`1-to-Many Source & Era Configurator · ${productCode}`}
        title={`${timeline?.product_name || productCode} — Sources & History`}
        description="Connect 1 source or 30+ years of Confluence spaces, Jira projects, SharePoint libraries, and GitHub repos. Mark current truth as Authoritative and APILA separates history automatically."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Link href="/products">
              <Button size="sm" variant="outline">
                <ArrowLeft className="h-3.5 w-3.5" /> Portfolio
              </Button>
            </Link>
            <Link href="/workspace">
              <Button size="sm" variant="secondary">
                <Play className="h-3.5 w-3.5" /> Research Product
              </Button>
            </Link>
            <Button size="sm" variant="outline" onClick={() => void loadAll()} disabled={loading}>
              <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} /> Refresh
            </Button>
          </div>
        }
      />

      {/* Aaha Moment: Era Evolution Timeline Strip */}
      <Card className="border-[#3b82f6]/30 bg-gradient-to-br from-[#0e1526] to-[#0a101d] space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-[#38bdf8]" />
            <h2 className="text-sm font-semibold text-[#f1f5f9]">
              Living Era Timeline — Instant Product History View
            </h2>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Pill tone="blue">{timeline?.total_bindings ?? bindings.length} Bound Sources</Pill>
            <Pill tone="emerald">{timeline?.total_documents ?? 0} Docs Indexed</Pill>
            <Pill tone="violet">{timeline?.shared_documents ?? sharedDocs.length} Shared Policies</Pill>
            <Pill tone={(timeline?.open_conflicts ?? 0) > 0 ? "red" : "slate"}>
              {timeline?.open_conflicts ?? 0} Open Conflicts
            </Pill>
          </div>
        </div>

        {timeline && timeline.eras.length > 0 ? (
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            {timeline.eras.map((era: ApiEraBucket) => (
              <div
                key={era.era_label}
                className="rounded-xl border border-[#233252] bg-[#070b14]/70 p-4 space-y-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[11px] font-semibold text-[#38bdf8]">
                    {era.year_span}
                  </span>
                  {era.authoritative_bindings > 0 ? (
                    <Pill tone="emerald">
                      <ShieldCheck className="h-3 w-3" /> {era.authoritative_bindings} Auth
                    </Pill>
                  ) : (
                    <Pill tone="amber">Archive</Pill>
                  )}
                </div>
                <div className="text-sm font-semibold text-[#f1f5f9]">{era.era_label}</div>
                <div className="flex flex-wrap gap-1.5 text-[10px] text-[#94a3b8]">
                  <span>{era.bindings_count} sources</span>
                  <span>·</span>
                  <span>{era.docs_count} docs</span>
                  <span>·</span>
                  <span>{era.versions_count} versions</span>
                  {era.shared_docs_count > 0 && (
                    <>
                      <span>·</span>
                      <span className="text-[#a78bfa]">{era.shared_docs_count} shared</span>
                    </>
                  )}
                </div>
                <div className="flex flex-wrap gap-1 pt-1">
                  {Object.entries(era.source_types).map(([st, cnt]) => (
                    <Pill key={st} tone="slate">
                      {st}: {cnt}
                    </Pill>
                  ))}
                </div>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-xs text-[#64748b]">
            Bind 1 or more sources below and click Sync to populate your product&apos;s era timeline.
          </p>
        )}

        <div className="flex flex-wrap items-center gap-2 border-t border-[#1c2640] pt-3">
          <Button
            size="sm"
            onClick={() => void handleFanoutSync({ only_authoritative: true, resume_cursors: true })}
            disabled={syncing || bindings.length === 0}
          >
            <ShieldCheck className="h-3.5 w-3.5" /> Sync Active Truth Only (Fast)
          </Button>
          <Button
            size="sm"
            variant="secondary"
            onClick={() => void handleFanoutSync({ only_authoritative: false, resume_cursors: true })}
            disabled={syncing || bindings.length === 0}
          >
            <RefreshCw className={`h-3.5 w-3.5 ${syncing ? "animate-spin" : ""}`} /> Sync All + Resume Cursors
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => void handleFanoutSync({ dry_run: true })}
            disabled={syncing || bindings.length === 0}
          >
            Preview Sync Plan
          </Button>
          {syncSummary && (
            <span className="ml-auto font-mono text-[11px] text-[#34d399]">{syncSummary}</span>
          )}
        </div>
      </Card>

      {/* Dead-Simple Bulk Add Bar */}
      <Card className="space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-[#f1f5f9] flex items-center gap-2">
              <Plus className="h-4 w-4 text-[#60a5fa]" /> Add 1 or Many Sources in One Click
            </h2>
            <p className="text-xs text-[#64748b]">
              Paste Confluence spaces, Jira projects, SharePoint libraries, or GitHub repos (one per line or comma-separated).
            </p>
          </div>
          {parsedScopes.length > 0 && (
            <Pill tone="blue">{parsedScopes.length} ready to bind</Pill>
          )}
        </div>

        <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
          <div className="lg:col-span-4 space-y-1">
            <label className="text-[11px] font-medium text-[#94a3b8]">Connector</label>
            <select
              value={selectedConnectorId}
              onChange={(e) => setSelectedConnectorId(e.target.value)}
              className="w-full rounded-lg border border-[#233252] bg-[#0a0f1c] px-3 py-2 text-xs text-[#f1f5f9] outline-none focus:border-[#3b82f6]"
            >
              {connectors.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.connector_type}{c.is_mock ? " · mock" : ""})
                </option>
              ))}
            </select>
          </div>

          <div className="lg:col-span-4 space-y-1">
            <label className="text-[11px] font-medium text-[#94a3b8]">Era Label</label>
            <input
              list="era-presets"
              value={eraLabel}
              onChange={(e) => setEraLabel(e.target.value)}
              placeholder="e.g. 2022-Present Cloud"
              className="w-full rounded-lg border border-[#233252] bg-[#0a0f1c] px-3 py-2 text-xs text-[#f1f5f9] outline-none focus:border-[#3b82f6]"
            />
            <datalist id="era-presets">
              {ERA_PRESETS.map((p) => (
                <option key={p} value={p} />
              ))}
            </datalist>
          </div>

          <div className="lg:col-span-4 flex items-end gap-3">
            <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-[#233252] bg-[#0a0f1c] px-3 py-2 text-xs text-[#e2e8f0]">
              <input
                type="checkbox"
                checked={isAuthoritative}
                onChange={(e) => setIsAuthoritative(e.target.checked)}
                className="accent-[#10b981]"
              />
              Authoritative (Source of Truth)
            </label>
            <Button onClick={() => void handleBulkAdd()} disabled={adding || parsedScopes.length === 0}>
              <Plus className="h-3.5 w-3.5" /> Add {parsedScopes.length > 1 ? `All (${parsedScopes.length})` : "Source"}
            </Button>
          </div>
        </div>

        <textarea
          rows={3}
          value={rawScopes}
          onChange={(e) => setRawScopes(e.target.value)}
          placeholder={scopePlaceholder(activeConnector?.connector_type || "confluence")}
          className="w-full rounded-lg border border-[#233252] bg-[#0a0f1c] p-3 font-mono text-xs text-[#f1f5f9] outline-none focus:border-[#3b82f6]"
        />

        {parsedScopes.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {parsedScopes.slice(0, 16).map((sc) => (
              <Pill key={sc} tone="indigo">
                {defaultScopeType(activeConnector?.connector_type || "confluence")}: {sc}
              </Pill>
            ))}
            {parsedScopes.length > 16 && (
              <Pill tone="slate">+{parsedScopes.length - 16} more</Pill>
            )}
          </div>
        )}

        {/* Progressive disclosure for 30-year legacy power controls */}
        <button
          type="button"
          onClick={() => setShowAdvanced((v) => !v)}
          className="flex items-center gap-1.5 text-xs text-[#94a3b8] hover:text-[#f1f5f9]"
        >
          {showAdvanced ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
          Advanced Legacy Filters (date window, max revisions, glob include/exclude, priority weight)
        </button>

        {showAdvanced && (
          <div className="grid grid-cols-1 gap-3 rounded-lg border border-[#1c2640] bg-[#0a0f1c] p-4 md:grid-cols-3">
            <div className="space-y-1">
              <label className="text-[11px] text-[#94a3b8]">Since Date</label>
              <input
                type="date"
                value={sinceDate}
                onChange={(e) => setSinceDate(e.target.value)}
                className="w-full rounded border border-[#233252] bg-[#070b14] px-2.5 py-1.5 text-xs text-[#f1f5f9]"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] text-[#94a3b8]">Until Date</label>
              <input
                type="date"
                value={untilDate}
                onChange={(e) => setUntilDate(e.target.value)}
                className="w-full rounded border border-[#233252] bg-[#070b14] px-2.5 py-1.5 text-xs text-[#f1f5f9]"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] text-[#94a3b8]">Max Revisions / Doc</label>
              <input
                type="number"
                min={1}
                max={200}
                value={maxRevisions}
                onChange={(e) => setMaxRevisions(e.target.value)}
                placeholder="All (or e.g. 5)"
                className="w-full rounded border border-[#233252] bg-[#070b14] px-2.5 py-1.5 text-xs text-[#f1f5f9]"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] text-[#94a3b8]">Priority Weight (0.1–5.0)</label>
              <input
                type="number"
                step="0.1"
                min="0.1"
                max="5"
                value={priorityWeight}
                onChange={(e) => setPriorityWeight(e.target.value)}
                className="w-full rounded border border-[#233252] bg-[#070b14] px-2.5 py-1.5 text-xs text-[#f1f5f9]"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] text-[#94a3b8]">Include Globs (comma-sep)</label>
              <input
                value={includePatterns}
                onChange={(e) => setIncludePatterns(e.target.value)}
                placeholder="docs/**, openapi*.yaml, README*"
                className="w-full rounded border border-[#233252] bg-[#070b14] px-2.5 py-1.5 font-mono text-xs text-[#f1f5f9]"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] text-[#94a3b8]">Exclude Globs (comma-sep)</label>
              <input
                value={excludePatterns}
                onChange={(e) => setExcludePatterns(e.target.value)}
                placeholder="node_modules/**, vendor/**"
                className="w-full rounded border border-[#233252] bg-[#070b14] px-2.5 py-1.5 font-mono text-xs text-[#f1f5f9]"
              />
            </div>
          </div>
        )}
      </Card>

      {/* Era-Grouped Bindings */}
      <div className="space-y-4">
        <div className="flex items-center gap-2">
          <Layers className="h-4 w-4 text-[#8b5cf6]" />
          <h2 className="text-sm font-semibold text-[#f1f5f9]">
            Bound Sources by Era ({bindings.length})
          </h2>
        </div>

        {groupedByEra.length === 0 ? (
          <Card>
            <p className="text-xs text-[#64748b]">
              No source bindings configured yet for {productCode}. Paste 1 or more spaces/projects/libraries/repos above.
            </p>
          </Card>
        ) : (
          groupedByEra.map(([era, items]) => (
            <Card key={era} className="space-y-3">
              <div className="flex items-center justify-between gap-2 border-b border-[#1c2640] pb-2">
                <div className="flex items-center gap-2">
                  <Clock className="h-3.5 w-3.5 text-[#38bdf8]" />
                  <h3 className="text-sm font-semibold text-[#f1f5f9]">{era}</h3>
                  <Pill tone="slate">{items.length} binding(s)</Pill>
                </div>
              </div>

              <div className="divide-y divide-[#1a243b]">
                {items.map((b) => {
                  const hasCursor = Boolean(b.cursor_state && b.cursor_state.next_cursor);
                  return (
                    <div
                      key={b.id}
                      className="flex flex-wrap items-center justify-between gap-3 py-3"
                    >
                      <div className="min-w-0 space-y-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <SourceBadge type={toSourceType(b.connector_type)} />
                          <span className="font-mono text-xs font-semibold text-[#f1f5f9]">
                            {b.scope_value}
                          </span>
                          <Pill tone="slate">{b.scope_type}</Pill>
                          {b.is_authoritative && (
                            <Pill tone="emerald">Authoritative</Pill>
                          )}
                          {!b.enabled && <Pill tone="amber">Paused</Pill>}
                          {hasCursor && <Pill tone="indigo">Cursor Saved</Pill>}
                        </div>
                        <div className="flex flex-wrap gap-3 text-[11px] text-[#64748b]">
                          <span>{b.connector_name}</span>
                          <span>Weight: {b.priority_weight.toFixed(1)}×</span>
                          <span>Docs: {b.docs_indexed}</span>
                          {b.max_revisions && <span>Max rev: {b.max_revisions}</span>}
                          {(b.since_date || b.until_date) && (
                            <span>
                              Window: {b.since_date || "start"} → {b.until_date || "now"}
                            </span>
                          )}
                          {b.last_sync_status && <span>Last: {b.last_sync_status}</span>}
                        </div>
                      </div>

                      <div className="flex items-center gap-1.5">
                        <Button
                          size="sm"
                          variant={b.is_authoritative ? "secondary" : "outline"}
                          onClick={() =>
                            void handleToggle(b, { is_authoritative: !b.is_authoritative })
                          }
                        >
                          <ShieldCheck className="h-3 w-3" />{" "}
                          {b.is_authoritative ? "Auth" : "Mark Auth"}
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => void handleToggle(b, { enabled: !b.enabled })}
                        >
                          {b.enabled ? "Pause" : "Enable"}
                        </Button>
                        {hasCursor && (
                          <Button
                            size="sm"
                            variant="outline"
                            aria-label={`Reset saved cursor for ${b.scope_value}`}
                            onClick={() => setPendingConfirm({ kind: "reset_cursor", binding: b })}
                            title="Reset saved cursor to re-sync from scratch"
                          >
                            <RotateCcw className="h-3 w-3" aria-hidden="true" />
                          </Button>
                        )}
                        <Button
                          size="sm"
                          variant="outline"
                          aria-label={`Unlink binding ${b.scope_value}`}
                          onClick={() => setPendingConfirm({ kind: "delete", binding: b })}
                          title="Unlink binding"
                        >
                          <Trash2 className="h-3 w-3 text-[#f87171]" aria-hidden="true" />
                        </Button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </Card>
          ))
        )}
      </div>

      {/* Shared Enterprise Documents */}
      {sharedDocs.length > 0 && (
        <Card className="space-y-3 border-[#8b5cf6]/30">
          <div className="flex items-center gap-2">
            <Link2 className="h-4 w-4 text-[#a78bfa]" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-[#f1f5f9]">
              Shared Cross-Product Documents ({sharedDocs.length})
            </h2>
            <Pill tone="violet">Zero Duplicate Storage</Pill>
          </div>
          <div className="divide-y divide-[#1a243b]">
            {sharedDocs.map((sd) => (
              <div key={sd.document_id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <div className="min-w-0">
                  <div className="text-xs font-medium text-[#f1f5f9]">{sd.title}</div>
                  <div className="font-mono text-[10px] text-[#64748b]">{sd.external_id}</div>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  <GitBranch className="h-3 w-3 text-[#a78bfa]" aria-hidden="true" />
                  {sd.linked_products.map((pc) => (
                    <Pill key={pc} tone={pc === productCode ? "blue" : "violet"}>
                      {pc}
                    </Pill>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}

      <ConfirmDialog
        open={pendingConfirm !== null}
        danger={pendingConfirm?.kind === "delete"}
        busy={confirmBusy}
        title={
          pendingConfirm?.kind === "delete"
            ? `Unlink "${pendingConfirm.binding.scope_value}"?`
            : `Reset sync cursor for "${pendingConfirm?.binding.scope_value ?? ""}"?`
        }
        description={
          pendingConfirm?.kind === "delete"
            ? "This removes the source binding from this product. Previously indexed documents remain preserved, and you can re-bind this scope anytime."
            : "This clears the saved incremental checkpoint so the next sync re-scans all pages/items from the beginning."
        }
        confirmLabel={pendingConfirm?.kind === "delete" ? "Unlink Binding" : "Reset Cursor"}
        onCancel={() => setPendingConfirm(null)}
        onConfirm={async () => {
          if (!pendingConfirm) return;
          setConfirmBusy(true);
          try {
            if (pendingConfirm.kind === "delete") {
              await handleDelete(pendingConfirm.binding);
            } else {
              await handleToggle(pendingConfirm.binding, { reset_cursor: true });
            }
            setPendingConfirm(null);
          } finally {
            setConfirmBusy(false);
          }
        }}
      />
    </div>
  );
}
