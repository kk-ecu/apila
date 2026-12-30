"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { Download, RefreshCw, Send, ShieldAlert } from "lucide-react";
import { Button, Card, EmptyState, ErrorState, LoadingSkeleton, PageHeader, Pill } from "@/components/ui/primitives";
import { DOSSIER_DIAGRAMS, DOSSIER_SECTIONS, FINDINGS } from "@/lib/mock-data/apila-data";
import { MermaidViewer } from "@/components/studio/mermaid-viewer";
import { useIntel } from "@/components/shell/intel-context";
import { ALLOW_DEMO_FALLBACK } from "@/lib/runtime-flags";
import {
  exportDossier,
  fetchDossier,
  fetchDossierDiagrams,
  fetchDossiers,
  getApiBase,
  regenerateDossierSection,
} from "@/lib/api-client";

interface StudioSection {
  number: number;
  title: string;
  summary: string;
  status: "verified" | "warning" | "needs_review";
  citedFindingCodes: string[];
  regenerationCount: number;
  markdown: string;
}

interface StudioDiagram {
  key: string;
  title: string;
  type: string;
  validationStatus: string;
  sourceFindingCodes: string[];
  code: string;
}

export default function DocumentStudioPage() {
  const params = useParams<{ dossierId: string }>();
  const { openIntel, pushToast, authReady, selectedProductCode } = useIntel();
  const [selectedNum, setSelectedNum] = useState(1);
  const [sections, setSections] = useState<StudioSection[]>(ALLOW_DEMO_FALLBACK ? DOSSIER_SECTIONS : []);
  const [diagrams, setDiagrams] = useState<StudioDiagram[]>(ALLOW_DEMO_FALLBACK ? DOSSIER_DIAGRAMS : []);
  const [dossierTitle, setDossierTitle] = useState(`${selectedProductCode} Dossier`);
  const [dossierId, setDossierId] = useState<string>(params?.dossierId || "latest");
  const [runCode, setRunCode] = useState<string>("");
  const [sourceMode, setSourceMode] = useState<"live" | "demo">(ALLOW_DEMO_FALLBACK ? "demo" : "live");
  const [view, setView] = useState<"section" | "diagrams">("section");
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [regenLoading, setRegenLoading] = useState(false);

  const requestedDossierId = params?.dossierId;
  const load = useCallback(async () => {
    if (!authReady) {
      if (ALLOW_DEMO_FALLBACK) {
        setSections(DOSSIER_SECTIONS);
        setDiagrams(DOSSIER_DIAGRAMS);
        setSourceMode("demo");
      }
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const requested = requestedDossierId;
      const isUuid =
        requested &&
        /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(
          requested
        );
      let targetId: string | null = null;
      // Always prefer the selectedProductCode's latest dossier if URL is 'latest' or mismatched
      if (isUuid && requested) {
        const probe = await fetchDossier(requested).catch(() => null);
        if (probe && (!probe.product_code || probe.product_code === selectedProductCode)) {
          targetId = probe.id;
        }
      }
      if (!targetId) {
        const list = await fetchDossiers(selectedProductCode, 1);
        if (list.length > 0) targetId = list[0].id;
      }
      if (!targetId) {
        setSections([]);
        setDiagrams([]);
        setDossierTitle(`${selectedProductCode} — No dossier yet`);
        setRunCode("");
        setSourceMode("live");
        return;
      }
      const [detail, diagRows] = await Promise.all([
        fetchDossier(targetId),
        fetchDossierDiagrams(targetId).catch(() => []),
      ]);
      setDossierId(detail.id);
      setDossierTitle(detail.title);
      setRunCode(detail.run_code || "");
      setSections(
        detail.sections.map((s) => ({
          number: s.section_number,
          title: s.title,
          summary: `Section ${String(s.section_number).padStart(2, "0")} · ${detail.product_code || selectedProductCode}`,
          status:
            (s.cited_finding_codes || []).length > 0 ? "verified" : "warning",
          citedFindingCodes: s.cited_finding_codes || [],
          regenerationCount: s.regeneration_count || 0,
          markdown: s.content_markdown || "_No content generated yet._",
        }))
      );
      if (diagRows.length > 0) {
        setDiagrams(
          diagRows.map((d) => ({
            key: d.key,
            title: d.title,
            type: d.diagram_type,
            validationStatus: d.validation_status,
            sourceFindingCodes: d.source_finding_codes || [],
            code: d.source_code,
          }))
        );
      } else {
        setDiagrams([]);
      }
      setSourceMode("live");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to load dossier.";
      setErrorMsg(msg);
      if (ALLOW_DEMO_FALLBACK) {
        setSections(DOSSIER_SECTIONS);
        setDiagrams(DOSSIER_DIAGRAMS);
        setSourceMode("demo");
      } else {
        setSections([]);
        setDiagrams([]);
      }
    } finally {
      setLoading(false);
    }
  }, [authReady, requestedDossierId, selectedProductCode]);

  useEffect(() => {
    const id = window.setTimeout(() => {
      void load();
    }, 0);
    return () => window.clearTimeout(id);
  }, [load]);

  const active = sections.find((s) => s.number === selectedNum) ?? sections[0];

  const handleRegenerate = async (num: number) => {
    if (sourceMode === "live") {
      setRegenLoading(true);
      try {
        const res = await regenerateDossierSection(dossierId, num);
        setSections((prev) =>
          prev.map((s) =>
            s.number === num
              ? {
                  ...s,
                  regenerationCount: res.regeneration_count,
                  markdown: res.content_markdown,
                }
              : s
          )
        );
        pushToast(
          `Regenerated §${String(num).padStart(2, "0")} (v×${res.regeneration_count}) in PostgreSQL`,
          "success"
        );
      } catch (err) {
        pushToast(
          `Regeneration failed: ${err instanceof Error ? err.message : "check role"}`,
          "error"
        );
      } finally {
        setRegenLoading(false);
      }
      return;
    }
    setSections((prev) =>
      prev.map((s) =>
        s.number === num
          ? { ...s, regenerationCount: s.regenerationCount + 1 }
          : s
      )
    );
    pushToast(
      `Regenerated §${String(num).padStart(2, "0")} (demo fallback)`,
      "info"
    );
  };

  const handleExport = async (fmt: "HTML" | "PDF" | "DOCX" | "MD") => {
    const apiFmt = fmt === "MD" ? "markdown" : (fmt.toLowerCase() as "html" | "pdf" | "docx");
    if (sourceMode === "live") {
      try {
        const res = await exportDossier(dossierId, apiFmt);
        const root = getApiBase().replace(/\/api\/v1$/, "");
        pushToast(
          `${fmt} exported (${(res.byte_size / 1024).toFixed(1)} KB) — ready at ${res.download_url}`,
          "success"
        );
        window.open(`${root}${res.download_url}`, "_blank", "noopener,noreferrer");
      } catch (err) {
        pushToast(
          `Export failed: ${err instanceof Error ? err.message : "error"}`,
          "error"
        );
      }
      return;
    }
    pushToast(`${fmt} export requires live backend connection`, "warning");
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow={runCode ? `${dossierTitle} · ${runCode}` : `${selectedProductCode} · Document Studio`}
        title="Document Studio"
        description="22-section architecture dossier with inline source citations, verified diagrams, single-section regeneration, and exports."
        actions={
          <>
            <Pill tone={sourceMode === "live" ? "emerald" : "amber"}>
              {sourceMode === "live" ? `${sections.length} sections` : "Preview"}
            </Pill>
            {sections.length > 0 && (["HTML", "PDF", "DOCX", "MD"] as const).map((fmt) => (
              <Button
                key={fmt}
                size="sm"
                variant="outline"
                onClick={() => void handleExport(fmt)}
              >
                <Download className="h-3 w-3" aria-hidden="true" /> {fmt}
              </Button>
            ))}
            <Link href="/publisher">
              <Button size="sm">
                <Send className="h-3 w-3" aria-hidden="true" /> Publish Queue
              </Button>
            </Link>
          </>
        }
      />

      {errorMsg && (
        <ErrorState
          title="Could not load dossier"
          message={errorMsg}
          onRetry={() => void load()}
        />
      )}

      {loading && sections.length === 0 ? (
        <LoadingSkeleton rows={5} label="Loading product dossier" />
      ) : sections.length === 0 ? (
        <EmptyState
          title={`No dossier generated for ${selectedProductCode} yet`}
          description="Run research for this product to generate a 22-section architecture dossier, diagrams, and citation manifest."
          action={
            <Link href="/workspace">
              <Button size="sm">Start Research for {selectedProductCode}</Button>
            </Link>
          }
        />
      ) : (
      <>
      <div className="rounded-xl border border-[#ef4444]/35 bg-[#201015] px-4 py-3 flex flex-wrap items-center justify-between gap-2 text-xs text-[#fecaca]">
        <div className="flex items-center gap-2">
          <ShieldAlert className="h-4 w-4 text-[#f87171] shrink-0" aria-hidden="true" />
          <span>
            <strong>Publishing safeguard:</strong> Official Confluence updates remain locked until critical quality checks pass and an approver signs off.
          </span>
        </div>
        <Link href="/quality" className="text-[#fca5a5] underline">
          Check quality
        </Link>
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Sticky 22-Section TOC */}
        <Card className="lg:col-span-4 p-3 lg:sticky lg:top-20 lg:max-h-[calc(100vh-7rem)] overflow-y-auto">
          <div className="px-2 pb-2.5 border-b border-[#1e2942] mb-2 space-y-2">
            <span className="block text-[11px] font-semibold uppercase tracking-[0.12em] text-[#64748b]">
              {sections.length}-Section Dossier
            </span>
            <div className="flex flex-wrap gap-1.5">
              <Button size="sm" variant={view === "section" ? "secondary" : "ghost"} onClick={() => setView("section")}>
                Sections ({sections.length})
              </Button>
              <Button size="sm" variant={view === "diagrams" ? "secondary" : "ghost"} onClick={() => setView("diagrams")}>
                Diagrams ({diagrams.length})
              </Button>
            </div>
          </div>

          <div className="space-y-0.5">
            {sections.map((s) => {
              const isSelected = view === "section" && s.number === selectedNum;
              return (
                <button
                  key={s.number}
                  onClick={() => {
                    setSelectedNum(s.number);
                    setView("section");
                  }}
                  className={`flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition cursor-pointer ${
                    isSelected
                      ? "bg-[#172544] text-[#93c5fd] border border-[#3b82f6]/35"
                      : "text-[#cbd5e1] border border-transparent hover:bg-[#111a2e]"
                  }`}
                >
                  <span className="font-mono text-[10px] text-[#64748b] w-5 shrink-0">
                    {String(s.number).padStart(2, "0")}
                  </span>
                  <span className="flex-1 leading-snug break-words">{s.title}</span>
                  <span
                    className={`h-1.5 w-1.5 rounded-full shrink-0 ${
                      s.status === "verified"
                        ? "bg-[#10b981]"
                        : s.status === "warning"
                        ? "bg-[#f59e0b]"
                        : "bg-[#ef4444]"
                    }`}
                    title={s.status}
                  />
                </button>
              );
            })}
          </div>
        </Card>

        {/* Preview Pane */}
        <div className="lg:col-span-8 space-y-5">
          {view === "section" && active ? (
            <Card className="space-y-5">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[#1e2942] pb-4">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs text-[#60a5fa]">
                      SECTION {String(active.number).padStart(2, "0")}
                    </span>
                    <Pill tone={active.status === "verified" ? "emerald" : active.status === "warning" ? "amber" : "red"}>
                      {active.status}
                    </Pill>
                    {active.regenerationCount > 0 && (
                      <Pill tone="slate">Regenerated ×{active.regenerationCount}</Pill>
                    )}
                  </div>
                  <h2 className="mt-1 text-xl font-semibold text-[#f1f5f9]">{active.title}</h2>
                  <p className="mt-1 text-xs text-[#64748b]">{active.summary}</p>
                </div>
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={regenLoading || loading}
                  onClick={() => void handleRegenerate(active.number)}
                >
                  <RefreshCw className={`h-3 w-3 ${regenLoading ? "animate-spin" : ""}`} /> Regenerate Section
                </Button>
              </div>

              <div className="space-y-3 text-sm leading-7 text-[#e2e8f0]">
                {active.markdown.split("\n\n").map((para, i) => (
                  <p key={i}>
                    {para.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, idx) => {
                      if (part.startsWith("**") && part.endsWith("**")) {
                        return (
                          <strong key={idx} className="font-semibold text-[#f8fafc]">
                            {part.slice(2, -2)}
                          </strong>
                        );
                      }
                      if (part.startsWith("`") && part.endsWith("`")) {
                        return (
                          <code
                            key={idx}
                            className="rounded border border-[#25324f] bg-[#0a0f1c] px-1.5 py-0.5 font-mono text-[12px] text-[#93c5fd]"
                          >
                            {part.slice(1, -1)}
                          </code>
                        );
                      }
                      return <React.Fragment key={idx}>{part}</React.Fragment>;
                    })}
                  </p>
                ))}
              </div>

              <div className="border-t border-[#1e2942] pt-4">
                <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#64748b] mb-2">
                  Linked Evidence Citations
                </p>
                <div className="flex flex-wrap gap-2">
                  {active.citedFindingCodes.length === 0 ? (
                    <span className="text-xs text-[#64748b]">No direct finding codes linked on this section.</span>
                  ) : (
                    active.citedFindingCodes.map((code) => {
                      const finding = FINDINGS.find((f) => f.code === code);
                      return (
                        <button
                          key={code}
                          onClick={() => finding && openIntel({ kind: "finding", data: finding })}
                          className="rounded-lg border border-[#2c3b5e] bg-[#0a0f1c] px-2.5 py-1.5 font-mono text-xs text-[#93c5fd] hover:border-[#3b82f6] cursor-pointer"
                        >
                          [{code}] {finding?.component ?? ""}
                        </button>
                      );
                    })
                  )}
                </div>
              </div>

              <div className="rounded-lg border border-[#1a243b] bg-[#0a0f1c] p-3 text-[11px] text-[#64748b] flex flex-wrap justify-between gap-2">
                <span>Dossier: {dossierId.slice(0, 12)} · Run: {runCode}</span>
                <span>Source: {sourceMode === "live" ? "Live" : "Preview"}</span>
              </div>
            </Card>
          ) : (
            <div className="space-y-4">
              {diagrams.map((d) => (
                <div key={d.key} className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Pill tone="violet">{d.type}</Pill>
                    <Pill tone={d.validationStatus === "valid" ? "emerald" : "amber"}>
                      {d.validationStatus}
                    </Pill>
                    <span className="text-[11px] text-[#64748b]">
                      Sources: {d.sourceFindingCodes.join(", ") || "Run manifest"}
                    </span>
                  </div>
                  <MermaidViewer code={d.code} title={d.title} />
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
      </>
      )}
    </div>
  );
}
