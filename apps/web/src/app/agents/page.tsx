"use client";

import React, { useEffect, useState } from "react";
import { Code2, Play, Plug, Search, Sparkles, X } from "lucide-react";
import { Button, Card, PageHeader, Pill } from "@/components/ui/primitives";
import { AGENTS } from "@/lib/mock-data/apila-data";
import { useIntel } from "@/components/shell/intel-context";
import {
  ApiAgent,
  callMcpRpc,
  fetchAgentCard,
  fetchAgents,
  fetchMcpTools,
  invokeAgent,
  McpToolDef,
  patchAgent,
} from "@/lib/api-client";

const MCP_DEFAULT_ARGS: Record<string, Record<string, unknown>> = {
  "trace.hybrid_search": {
    product_code: "PAY-CORE",
    query: "idempotency retention",
    limit: 5,
    include_historical: true,
  },
  "trace.list_sources": {
    product_code: "PAY-CORE",
  },
  "trace.get_conflict_edges": {
    product_code: "PAY-CORE",
  },
  "trace.get_failed_versions": {
    product_code: "PAY-CORE",
  },
  "agents.list_cards": {
    reuse_tier: "tier_1_core",
  },
};

function defaultPayloadForAgent(agentId: string): string {
  if (agentId === "researcher_agent") {
    return JSON.stringify(
      {
        product_code: "PAY-CORE",
        investigation_mode: "iterative",
        max_hops: 2,
        objective: "Trace idempotency retention across PAYARCH-4120 and PAY-482",
        seed_queries: ["idempotency retention", "PAY-482"],
      },
      null,
      2
    );
  }
  return JSON.stringify({ objective: "Verify architecture boundaries" }, null, 2);
}

export default function AgentRegistryPage() {
  const { openIntel, pushToast, backendState, authReady } = useIntel();
  const [activeTab, setActiveTab] = useState<"agents" | "mcp">("agents");
  const [liveAgents, setLiveAgents] = useState<ApiAgent[]>([]);
  const [search, setSearch] = useState("");
  const [kindFilter, setKindFilter] = useState<string>("all");
  const [enabledMap, setEnabledMap] = useState<Record<string, boolean>>(
    Object.fromEntries(AGENTS.map((a) => [a.id, a.enabled]))
  );

  // Modal state for A2A Card & standalone test invocation
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [cardJson, setCardJson] = useState<Record<string, unknown> | null>(null);
  const [invokePayload, setInvokePayload] = useState(defaultPayloadForAgent("researcher_agent"));
  const [invokeResult, setInvokeResult] = useState<string | null>(null);
  const [invoking, setInvoking] = useState(false);

  // MCP Playground state
  const [mcpMeta, setMcpMeta] = useState<{ protocol_version: string; server: { name: string; version: string } } | null>(null);
  const [mcpTools, setMcpTools] = useState<McpToolDef[]>([]);
  const [selectedTool, setSelectedTool] = useState<string>("trace.get_failed_versions");
  const [mcpArgsText, setMcpArgsText] = useState(
    JSON.stringify(MCP_DEFAULT_ARGS["trace.get_failed_versions"], null, 2)
  );
  const [mcpResult, setMcpResult] = useState<string | null>(null);
  const [mcpRunning, setMcpRunning] = useState(false);

  useEffect(() => {
    if (backendState !== "live" || !authReady) return;
    fetchAgents()
      .then((rows) => {
        setLiveAgents(rows);
        setEnabledMap(Object.fromEntries(rows.map((a) => [a.id, a.is_enabled])));
      })
      .catch(() => {});

    fetchMcpTools()
      .then((res) => {
        setMcpMeta({ protocol_version: res.protocol_version, server: res.server });
        setMcpTools(res.tools);
        if (res.tools.length > 0 && !res.tools.some((t) => t.name === selectedTool)) {
          const first = res.tools[0].name;
          setSelectedTool(first);
          setMcpArgsText(JSON.stringify(MCP_DEFAULT_ARGS[first] ?? {}, null, 2));
        }
      })
      .catch(() => {});
  }, [backendState, authReady, selectedTool]);

  const toggle = async (id: string, name: string) => {
    const next = !enabledMap[id];
    setEnabledMap((prev) => ({ ...prev, [id]: next }));
    if (backendState === "live" && authReady) {
      try {
        await patchAgent(id, { is_enabled: next });
        pushToast(`${name} ${next ? "enabled" : "disabled"} (saved to DB)`, "success");
      } catch (err) {
        setEnabledMap((prev) => ({ ...prev, [id]: !next }));
        pushToast(`Toggle failed: ${(err as Error).message}`, "error");
      }
    } else {
      pushToast(`${name} ${next ? "enabled" : "disabled"} (demo config)`, "info");
    }
  };

  const openCardModal = async (id: string) => {
    setSelectedId(id);
    setCardJson(null);
    setInvokeResult(null);
    setInvokePayload(defaultPayloadForAgent(id));
    if (backendState === "live" && authReady) {
      try {
        const card = await fetchAgentCard(id);
        setCardJson(card);
      } catch (err) {
        setCardJson({ error: (err as Error).message });
      }
    }
  };

  const runTestInvoke = async () => {
    if (!selectedId) return;
    setInvoking(true);
    setInvokeResult(null);
    try {
      const parsed = JSON.parse(invokePayload) as Record<string, unknown>;
      const res = await invokeAgent(selectedId, {
        product_code: "PAY-CORE",
        data_classification: "internal",
        investigation_mode:
          typeof parsed.investigation_mode === "string"
            ? parsed.investigation_mode
            : "single_pass",
        payload: parsed,
      });
      setInvokeResult(JSON.stringify(res, null, 2));
      pushToast(`${selectedId} invoked cleanly`, "success");
    } catch (err) {
      setInvokeResult(`ERROR: ${(err as Error).message}`);
      pushToast(`Invoke failed: ${(err as Error).message}`, "error");
    } finally {
      setInvoking(false);
    }
  };

  const selectMcpTool = (name: string) => {
    setSelectedTool(name);
    setMcpArgsText(JSON.stringify(MCP_DEFAULT_ARGS[name] ?? {}, null, 2));
    setMcpResult(null);
  };

  const runMcpTool = async () => {
    setMcpRunning(true);
    setMcpResult(null);
    try {
      const args = JSON.parse(mcpArgsText) as Record<string, unknown>;
      const res = await callMcpRpc("tools/call", { name: selectedTool, arguments: args }, 1);
      setMcpResult(JSON.stringify(res, null, 2));
      pushToast(`MCP tools/call → ${selectedTool} completed`, "success");
    } catch (err) {
      setMcpResult(`ERROR: ${(err as Error).message}`);
      pushToast(`MCP call failed: ${(err as Error).message}`, "error");
    } finally {
      setMcpRunning(false);
    }
  };

  const cards =
    liveAgents.length > 0
      ? liveAgents.map((a) => ({
          id: a.id,
          roleNumber: a.role_number,
          name: a.name,
          executionKind: a.execution_kind,
          modelProfile: a.model_profile,
          description: a.description,
          allowedTools: a.allowed_tools,
          timeoutSec: a.timeout_seconds,
          maxRetries: a.max_retries,
          reuseTier: a.reuse_tier,
          agentRef: a.agent_ref,
          mockData: AGENTS.find((m) => m.id === a.id),
        }))
      : AGENTS.map((a) => ({
          id: a.id,
          roleNumber: a.roleNumber,
          name: a.name,
          executionKind: a.executionKind,
          modelProfile: a.modelProfile,
          description: a.description,
          allowedTools: a.allowedTools,
          timeoutSec: a.timeoutSec,
          maxRetries: a.maxRetries,
          reuseTier: undefined as string | undefined,
          agentRef: `${a.id}@1.0.0`,
          mockData: a,
        }));

  const filtered = cards.filter((a) => {
    const matchesKind = kindFilter === "all" || a.executionKind === kindFilter;
    const q = search.trim().toLowerCase();
    const matchesText =
      !q ||
      a.name.toLowerCase().includes(q) ||
      a.id.toLowerCase().includes(q) ||
      a.description.toLowerCase().includes(q);
    return matchesKind && matchesText;
  });

  const activeToolDef = mcpTools.find((t) => t.name === selectedTool);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Hybrid Workforce · A2A Agent Cards · MCP JSON-RPC 2.0"
        title="Agent Registry & Interop"
        description="19 decoupled, contract-validated roles plus a live MCP JSON-RPC 2.0 playground for external IDE/AI clients. Toggle availability, inspect A2A cards, test-invoke any role, or run ACL-scoped MCP tools."
        actions={
          <Pill tone={liveAgents.length > 0 ? "emerald" : "slate"}>
            <Sparkles className="h-3 w-3" />
            {liveAgents.length > 0 ? "Live DB Registry" : "Mock Registry"}
          </Pill>
        }
      />

      {/* Mode Tabs: A2A Registry vs MCP Playground */}
      <div className="flex flex-wrap items-center gap-2 border-b border-[#1e2942] pb-3">
        <Button
          size="sm"
          variant={activeTab === "agents" ? "primary" : "outline"}
          onClick={() => setActiveTab("agents")}
        >
          <Code2 className="h-3.5 w-3.5" /> A2A Agent Registry ({cards.length})
        </Button>
        <Button
          size="sm"
          variant={activeTab === "mcp" ? "primary" : "outline"}
          onClick={() => setActiveTab("mcp")}
        >
          <Plug className="h-3.5 w-3.5" /> MCP Tool Playground ({mcpTools.length || 5})
        </Button>
        <span className="ml-auto font-mono text-[10px] text-[#64748b] hidden sm:inline">
          /.well-known/agent.json · /api/v1/mcp
        </span>
      </div>

      {activeTab === "agents" ? (
        <>
          {/* Search + Filters */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="relative flex-1 min-w-[220px] max-w-md">
              <Search className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-[#64748b]" />
              <input
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Filter agents by name, ID, or capability…"
                className="w-full rounded-lg border border-[#25324f] bg-[#0a0f1c] pl-9 pr-3 py-2 text-xs text-[#f1f5f9] placeholder:text-[#64748b] focus:border-[#3b82f6] focus:outline-none"
              />
            </div>
            <div className="flex flex-wrap gap-1.5">
              {["all", "llm", "hybrid", "deterministic", "service"].map((k) => (
                <Button
                  key={k}
                  size="sm"
                  variant={kindFilter === k ? "primary" : "outline"}
                  onClick={() => setKindFilter(k)}
                >
                  {k === "all" ? `All (${cards.length})` : k}
                </Button>
              ))}
            </div>
          </div>

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
            {filtered.map((a) => {
              const isOn = enabledMap[a.id] ?? true;
              return (
                <Card key={a.id} interactive className="flex flex-col justify-between gap-4 p-4">
                  <div className="space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <button
                        onClick={() => a.mockData && openIntel({ kind: "agent", data: a.mockData })}
                        className="text-left cursor-pointer"
                      >
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-[11px] text-[#64748b]">
                            #{String(a.roleNumber).padStart(2, "0")}
                          </span>
                          <span className="text-sm font-semibold text-[#f1f5f9] hover:text-[#93c5fd]">
                            {a.name}
                          </span>
                        </div>
                        <p className="font-mono text-[10px] text-[#60a5fa] mt-0.5">
                          {a.agentRef || a.id}
                        </p>
                      </button>
                      <button
                        onClick={() => void toggle(a.id, a.name)}
                        aria-label={`Toggle ${a.name}`}
                        className={`h-5 w-9 rounded-full p-0.5 transition-colors cursor-pointer shrink-0 ${
                          isOn ? "bg-[#2563eb]" : "bg-[#23314f]"
                        }`}
                      >
                        <span
                          className={`block h-4 w-4 rounded-full bg-white transition-transform ${
                            isOn ? "translate-x-4" : "translate-x-0"
                          }`}
                        />
                      </button>
                    </div>

                    <div className="flex flex-wrap gap-1.5">
                      <Pill
                        tone={
                          a.executionKind === "deterministic"
                            ? "emerald"
                            : a.executionKind === "llm"
                            ? "violet"
                            : a.executionKind === "hybrid"
                            ? "blue"
                            : "slate"
                        }
                      >
                        {a.executionKind}
                      </Pill>
                      {a.modelProfile && <Pill tone="slate">{a.modelProfile}</Pill>}
                      {a.reuseTier && <Pill tone="indigo">{a.reuseTier.replace(/_/g, " ")}</Pill>}
                    </div>
                    <p className="text-xs leading-relaxed text-[#94a3b8]">{a.description}</p>
                  </div>

                  <div className="space-y-2.5 border-t border-[#1a243b] pt-3">
                    <div className="flex flex-wrap gap-1">
                      {a.allowedTools.map((t) => (
                        <span
                          key={t}
                          className="rounded bg-[#0a0f1c] border border-[#1e2942] px-1.5 py-0.5 font-mono text-[10px] text-[#94a3b8]"
                        >
                          {t}
                        </span>
                      ))}
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] font-mono text-[#64748b] tabular-nums">
                        {a.timeoutSec}s · {a.maxRetries} retries
                      </span>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => void openCardModal(a.id)}
                      >
                        <Code2 className="h-3 w-3" /> Card & Test
                      </Button>
                    </div>
                  </div>
                </Card>
              );
            })}
          </div>
        </>
      ) : (
        /* Live MCP JSON-RPC 2.0 Tool Playground */
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-3">
          <Card className="space-y-3 p-4">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold text-[#f1f5f9]">
                  {mcpMeta?.server.name ?? "apila-mcp-server"}
                </h2>
                <p className="text-[11px] font-mono text-[#64748b]">
                  MCP {mcpMeta?.protocol_version ?? "2024-11-05"} · v{mcpMeta?.server.version ?? "1.0.0"}
                </p>
              </div>
              <Pill tone="emerald">POST /api/v1/mcp</Pill>
            </div>

            <div className="space-y-2">
              {mcpTools.map((tool) => {
                const active = selectedTool === tool.name;
                return (
                  <button
                    key={tool.name}
                    type="button"
                    onClick={() => selectMcpTool(tool.name)}
                    className={`w-full rounded-xl border p-3 text-left transition cursor-pointer ${
                      active
                        ? "border-[#3b82f6] bg-[#13213f]"
                        : "border-[#1e2942] bg-[#0a0f1c] hover:border-[#2c3b5e]"
                    }`}
                  >
                    <div className="font-mono text-xs font-semibold text-[#93c5fd]">
                      {tool.name}
                    </div>
                    <p className="mt-1 text-[11px] leading-snug text-[#94a3b8]">
                      {tool.description}
                    </p>
                  </button>
                );
              })}
              {mcpTools.length === 0 && (
                <p className="text-xs text-[#64748b] p-3 rounded-lg border border-dashed border-[#2c3b5e]">
                  Connect the live FastAPI backend to load MCP tool definitions.
                </p>
              )}
            </div>
          </Card>

          <Card className="xl:col-span-2 space-y-4 p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-sm font-semibold font-mono text-[#f1f5f9]">
                  tools/call → {selectedTool}
                </h2>
                <p className="text-xs text-[#94a3b8]">
                  {activeToolDef?.description ??
                    "Execute ACL-scoped MCP tools directly via JSON-RPC 2.0."}
                </p>
              </div>
              <Button
                size="sm"
                disabled={mcpRunning || backendState !== "live"}
                onClick={() => void runMcpTool()}
              >
                <Play className="h-3.5 w-3.5" />
                {mcpRunning ? "Calling…" : "Run MCP Tool"}
              </Button>
            </div>

            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <div className="space-y-1.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748b]">
                  Arguments JSON
                </p>
                <textarea
                  rows={8}
                  value={mcpArgsText}
                  onChange={(e) => setMcpArgsText(e.target.value)}
                  className="w-full rounded-lg border border-[#2c3b5e] bg-[#090f1d] p-3 text-xs font-mono text-[#e2e8f0] focus:border-[#3b82f6] focus:outline-none"
                />
              </div>
              <div className="space-y-1.5">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748b]">
                  JSON-RPC 2.0 Envelope Preview
                </p>
                <pre className="h-[192px] overflow-auto rounded-lg border border-[#1e2942] bg-[#090f1d] p-3 text-[11px] font-mono text-[#94a3b8]">
{`{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "${selectedTool}",
    "arguments": ${mcpArgsText.replace(/\n/g, "\n    ")}
  }
}`}
                </pre>
              </div>
            </div>

            <div className="space-y-1.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748b]">
                Structured MCP Response
              </p>
              <pre className="max-h-80 min-h-[140px] overflow-auto rounded-lg border border-[#1e2942] bg-[#090f1d] p-3 text-[11px] font-mono text-[#a7f3d0]">
                {mcpResult ?? "Click 'Run MCP Tool' to execute against the live APILA MCP server."}
              </pre>
            </div>
          </Card>
        </div>
      )}

      {/* A2A Card & Standalone Contract Test Modal */}
      {selectedId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div
            className="fixed inset-0 bg-black/75 backdrop-blur-sm"
            onClick={() => setSelectedId(null)}
          />
          <div className="relative z-10 w-full max-w-2xl max-h-[85vh] overflow-y-auto rounded-2xl border border-[#2c3b5e] bg-[#0d1322] p-5 shadow-2xl space-y-4">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-[#f1f5f9] font-mono">
                  {selectedId} · A2A Card & Standalone Invoke
                </h3>
                <p className="text-xs text-[#64748b]">
                  Test this agent independently via POST /api/v1/agents/{selectedId}/invoke
                </p>
              </div>
              <button
                onClick={() => setSelectedId(null)}
                className="rounded-lg p-1 text-[#94a3b8] hover:bg-[#141c30]"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {cardJson && (
              <div className="space-y-1">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748b]">
                  A2A Discovery Card
                </p>
                <pre className="max-h-40 overflow-auto rounded-lg border border-[#1e2942] bg-[#090f1d] p-3 text-[11px] font-mono text-[#cbd5e1]">
                  {JSON.stringify(cardJson, null, 2)}
                </pre>
              </div>
            )}

            <div className="space-y-2">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748b]">
                Standalone Input Payload (JSON)
              </p>
              <textarea
                rows={6}
                value={invokePayload}
                onChange={(e) => setInvokePayload(e.target.value)}
                className="w-full rounded-lg border border-[#2c3b5e] bg-[#090f1d] p-2.5 text-xs font-mono text-[#e2e8f0] focus:border-[#3b82f6] focus:outline-none"
              />
              <Button
                size="sm"
                disabled={invoking || backendState !== "live"}
                onClick={() => void runTestInvoke()}
              >
                <Play className="h-3 w-3" /> {invoking ? "Invoking…" : "Invoke Agent (PAY-CORE)"}
              </Button>
            </div>

            {invokeResult && (
              <div className="space-y-1">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-[#64748b]">
                  Result Envelope
                </p>
                <pre className="max-h-56 overflow-auto rounded-lg border border-[#1e2942] bg-[#090f1d] p-3 text-[11px] font-mono text-[#a7f3d0]">
                  {invokeResult}
                </pre>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
