"use client";

import React, { useCallback, useEffect, useState } from "react";
import { KeyRound, Plus, RefreshCw, TestTube2, X } from "lucide-react";
import { Button, Card, EmptyState, ErrorState, LoadingSkeleton, PageHeader, Pill, SourceBadge } from "@/components/ui/primitives";
import { CONNECTORS } from "@/lib/mock-data/apila-data";
import { useIntel } from "@/components/shell/intel-context";
import { ALLOW_DEMO_FALLBACK } from "@/lib/runtime-flags";
import {
  ApiConnector,
  createConnector,
  fetchConnectors,
  syncConnector,
  testConnector,
} from "@/lib/api-client";
import { SourceType } from "@/types/apila";

interface ConnectorCardItem {
  id: string;
  name: string;
  type: SourceType;
  baseUrl: string;
  secretRef: string;
  isMock: boolean;
  status: string;
  rateLimitRpm: number;
  itemsIndexed: number;
  allowlistedScopes: string[];
  lastHealthAt: string;
  lastError?: string;
}

function normType(raw: string): SourceType {
  const s = raw.toLowerCase();
  if (s.includes("github")) return "github";
  if (s.includes("jira")) return "jira";
  if (s.includes("sharepoint")) return "sharepoint";
  if (s.includes("api") || s.includes("upload")) return "api";
  return "confluence";
}

export default function ConnectorManagementPage() {
  const { pushToast, authReady, selectedProductCode } = useIntel();
  const [items, setItems] = useState<ConnectorCardItem[]>(ALLOW_DEMO_FALLBACK ? CONNECTORS : []);
  const [sourceMode, setSourceMode] = useState<"live" | "demo">(ALLOW_DEMO_FALLBACK ? "demo" : "live");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [showAdd, setShowAdd] = useState(false);
  const [cName, setCName] = useState("");
  const [cType, setCType] = useState<"confluence" | "jira" | "sharepoint" | "github">("github");
  const [cUrl, setCUrl] = useState("https://api.github.com");
  const [cSecret, setCSecret] = useState("vault://apila/connectors/github-token");
  const [cMock, setCMock] = useState(true);
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    if (!authReady) {
      if (ALLOW_DEMO_FALLBACK) {
        setItems(CONNECTORS);
        setSourceMode("demo");
      }
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const rows: ApiConnector[] = await fetchConnectors();
      if (rows.length > 0) {
        setItems(
          rows.map((c) => {
            const scopes = Array.isArray(c.config?.allowlisted_scopes)
              ? (c.config.allowlisted_scopes as string[])
              : [c.connector_type, "read-only"];
            return {
              id: c.id,
              name: c.name,
              type: normType(c.connector_type),
              baseUrl: c.base_url,
              secretRef: c.secret_ref_masked,
              isMock: c.is_mock,
              status: c.status,
              rateLimitRpm: c.rate_limit_rpm,
              itemsIndexed: Number(c.config?.items_indexed ?? 0),
              allowlistedScopes: scopes,
              lastHealthAt: c.last_health_at
                ? new Date(c.last_health_at).toLocaleString()
                : "Not checked",
              lastError: c.last_error || undefined,
            };
          })
        );
        setSourceMode("live");
      } else if (!ALLOW_DEMO_FALLBACK) {
        setItems([]);
        setSourceMode("live");
      }
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load connectors.";
      setErrorMsg(msg);
      if (ALLOW_DEMO_FALLBACK) {
        setItems(CONNECTORS);
        setSourceMode("demo");
      } else {
        setItems([]);
      }
    } finally {
      setLoading(false);
    }
  }, [authReady]);

  useEffect(() => {
    const id = window.setTimeout(() => { void load(); }, 0);
    return () => window.clearTimeout(id);
  }, [load]);

  const handleTest = async (c: ConnectorCardItem) => {
    if (sourceMode === "live") {
      try {
        await testConnector(c.id);
        await load();
        pushToast(`Connection test passed for ${c.name}`, "success");
      } catch (err) {
        pushToast(
          `Test failed: ${err instanceof Error ? err.message : "error"}`,
          "error"
        );
      }
      return;
    }
    pushToast(`Mock connection test passed for ${c.name}`, "success");
  };

  const handleSync = async (c: ConnectorCardItem) => {
    if (sourceMode === "live") {
      try {
        await syncConnector(c.id, selectedProductCode);
        await load();
        pushToast(`Synced ${c.name} for ${selectedProductCode}`, "success");
      } catch (err) {
        pushToast(
          `Sync failed: ${err instanceof Error ? err.message : "error"}`,
          "error"
        );
      }
      return;
    }
    pushToast(`Sync queued for ${c.name} (demo fallback)`, "info");
  };

  const handleCreate = async () => {
    if (!cName.trim()) {
      pushToast("Enter a connector name.", "error");
      return;
    }
    setSaving(true);
    try {
      await createConnector({
        name: cName.trim(),
        connector_type: cType,
        base_url: cUrl.trim() || undefined,
        secret_ref: cSecret.trim() || undefined,
        is_mock: cMock,
      });
      pushToast(`Added ${cType} connector '${cName.trim()}'`, "success");
      setShowAdd(false);
      setCName("");
      await load();
    } catch (err) {
      pushToast(`Create failed: ${err instanceof Error ? err.message : "error"}`, "error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Official APIs + Explicit Mock Adapters"
        title="Connector Management"
        description="Manage Confluence REST v2, Jira REST v3, Microsoft Graph SharePoint, and GitHub / GitHub Enterprise connectors. Credentials use vault://, env://, or file:// URIs only."
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Pill tone={sourceMode === "live" ? "emerald" : "amber"}>
              {sourceMode === "live"
                ? `${items.length} connectors`
                : "Preview"}
            </Pill>
            <Button size="sm" variant="secondary" onClick={() => setShowAdd(true)}>
              <Plus className="h-3 w-3" /> Add Connector
            </Button>
            <Button size="sm" variant="outline" onClick={() => void load()} disabled={loading}>
              <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} /> Refresh
            </Button>
          </div>
        }
      />

      {errorMsg && (
        <ErrorState
          title="Could not load live connectors"
          message={
            ALLOW_DEMO_FALLBACK
              ? `${errorMsg} Showing demo fallback connectors.`
              : errorMsg
          }
          onRetry={() => void load()}
        />
      )}

      {showAdd && (
        <Card className="border-[#3b82f6]/50 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-[#f1f5f9]">Add Enterprise Source Connector</h2>
            <button onClick={() => setShowAdd(false)} className="text-[#64748b] hover:text-[#f1f5f9]">
              <X className="h-4 w-4" />
            </button>
          </div>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <input
              value={cName}
              onChange={(e) => setCName(e.target.value)}
              placeholder="Connector Name (e.g. GitHub Legacy Org)"
              className="rounded-lg border border-[#233252] bg-[#0a0f1c] px-3 py-2 text-xs text-[#f1f5f9]"
            />
            <select
              value={cType}
              onChange={(e) => {
                const v = e.target.value as "confluence" | "jira" | "sharepoint" | "github";
                setCType(v);
                if (v === "github") setCUrl("https://api.github.com");
                if (v === "confluence") setCUrl("https://company.atlassian.net/wiki");
                if (v === "jira") setCUrl("https://company.atlassian.net");
                if (v === "sharepoint") setCUrl("https://graph.microsoft.com/v1.0");
              }}
              className="rounded-lg border border-[#233252] bg-[#0a0f1c] px-3 py-2 text-xs text-[#f1f5f9]"
            >
              <option value="github">GitHub / GitHub Enterprise</option>
              <option value="confluence">Confluence REST v2</option>
              <option value="jira">Jira REST v3</option>
              <option value="sharepoint">SharePoint (MS Graph)</option>
            </select>
            <input
              value={cUrl}
              onChange={(e) => setCUrl(e.target.value)}
              placeholder="Base API URL"
              className="rounded-lg border border-[#233252] bg-[#0a0f1c] px-3 py-2 font-mono text-xs text-[#f1f5f9]"
            />
            <input
              value={cSecret}
              onChange={(e) => setCSecret(e.target.value)}
              placeholder="vault://..., env://..., or file://..."
              className="rounded-lg border border-[#233252] bg-[#0a0f1c] px-3 py-2 font-mono text-xs text-[#f1f5f9]"
            />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="flex cursor-pointer items-center gap-2 text-xs text-[#e2e8f0]">
              <input type="checkbox" checked={cMock} onChange={(e) => setCMock(e.target.checked)} className="accent-[#10b981]" />
              Use explicit mock adapter (no external API calls)
            </label>
            <div className="flex gap-2">
              <Button size="sm" variant="outline" onClick={() => setShowAdd(false)}>Cancel</Button>
              <Button size="sm" onClick={() => void handleCreate()} disabled={saving}>Save Connector</Button>
            </div>
          </div>
        </Card>
      )}

      {loading && items.length === 0 ? (
        <LoadingSkeleton rows={4} label="Loading connectors" />
      ) : items.length === 0 ? (
        <EmptyState
          title="No connectors configured"
          description="Add a Confluence, Jira, SharePoint, or GitHub connector to start syncing documents."
          action={
            <Button size="sm" onClick={() => setShowAdd(true)}>
              <Plus className="h-3.5 w-3.5" aria-hidden="true" /> Add Connector
            </Button>
          }
        />
      ) : (
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        {items.map((c) => (
          <Card key={c.id} className="space-y-4">
            <div className="flex items-start justify-between gap-2">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <SourceBadge type={c.type} />
                  <Pill tone={c.status === "healthy" ? "emerald" : "amber"}>{c.status}</Pill>
                  {c.isMock && <Pill tone="amber">Sample</Pill>}
                </div>
                <h2 className="text-base font-semibold text-[#f1f5f9]">{c.name}</h2>
                <p className="font-mono text-[11px] text-[#64748b] truncate">{c.baseUrl}</p>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 text-xs">
              <div className="min-w-0 rounded-lg border border-[#1a243b] bg-[#0a0f1c] p-3">
                <div className="text-[10px] uppercase tracking-wider text-[#64748b]">Secret Reference</div>
                <div className="mt-1 flex items-start gap-1.5 font-mono text-[11px] text-[#93c5fd] break-all">
                  <KeyRound className="h-3 w-3 shrink-0 mt-0.5" /> <span>{c.secretRef}</span>
                </div>
              </div>
              <div className="rounded-lg border border-[#1a243b] bg-[#0a0f1c] p-3">
                <div className="text-[10px] uppercase tracking-wider text-[#64748b]">Indexed / Rate Limit</div>
                <div className="mt-1 font-mono text-[#e2e8f0] tabular-nums">
                  {c.itemsIndexed} items · {c.rateLimitRpm} rpm
                </div>
              </div>
            </div>

            <div>
              <p className="text-[11px] text-[#64748b] mb-1.5">Allowlisted Scopes</p>
              <div className="flex flex-wrap gap-1.5">
                {c.allowlistedScopes.map((s) => (
                  <span key={s} className="rounded border border-[#25324f] bg-[#10182b] px-2 py-0.5 font-mono text-[11px] text-[#cbd5e1]">
                    {s}
                  </span>
                ))}
              </div>
            </div>

            {c.lastError && (
              <div className="rounded-lg border border-[#f59e0b]/35 bg-[#f59e0b]/10 p-3 text-xs text-[#fde68a]">
                {c.lastError}
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
              <span className="text-[11px] text-[#64748b]">Last check: {c.lastHealthAt}</span>
              <div className="flex gap-2">
                <Button size="sm" variant="outline" onClick={() => void handleTest(c)}>
                  <TestTube2 className="h-3 w-3" /> Test Connection
                </Button>
                <Button size="sm" variant="secondary" onClick={() => void handleSync(c)}>
                  <RefreshCw className="h-3 w-3" /> Sync Now
                </Button>
              </div>
            </div>
          </Card>
        ))}
      </div>
      )}
    </div>
  );
}
