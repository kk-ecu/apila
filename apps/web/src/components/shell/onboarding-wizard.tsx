"use client";

import React, { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ArrowRight,
  CheckCircle2,
  Cpu,
  FolderGit2,
  Play,
  Rocket,
  Sparkles,
  X,
} from "lucide-react";
import { useIntel } from "@/components/shell/intel-context";
import { Button, Pill, useFocusTrap } from "@/components/ui/primitives";
import {
  createRun,
  executeRun,
  fetchModelRouting,
  ModelRoutingConfig,
} from "@/lib/api-client";

const SOURCE_OPTIONS = [
  { id: "confluence", label: "Confluence", desc: "Architecture pages & ADRs" },
  { id: "jira", label: "Jira", desc: "Epics, stories & hotfix tickets" },
  { id: "sharepoint", label: "SharePoint", desc: "Specs, runbooks & policies" },
  { id: "github", label: "GitHub", desc: "Repos, ADRs, OpenAPI & IaC" },
  { id: "api", label: "OpenAPI / Uploads", desc: "Contracts & diagrams" },
] as const;

export function OnboardingWizard() {
  const router = useRouter();
  const {
    onboardingOpen,
    setOnboardingOpen,
    apiProducts,
    selectedProductCode,
    setSelectedProductCode,
    setLatestRunCode,
    pushToast,
    authReady,
  } = useIntel();

  const [step, setStep] = useState(0);
  const [sources, setSources] = useState<string[]>([
    "confluence",
    "jira",
    "sharepoint",
    "github",
    "api",
  ]);
  const [workflowId, setWorkflowId] = useState("full_dossier");
  const [routing, setRouting] = useState<ModelRoutingConfig | null>(null);
  const [launching, setLaunching] = useState(false);
  const dialogRef = useFocusTrap<HTMLDivElement>(onboardingOpen);

  useEffect(() => {
    if (!onboardingOpen || !authReady) return;
    void fetchModelRouting()
      .then(setRouting)
      .catch(() => setRouting(null));
  }, [onboardingOpen, authReady]);

  if (!onboardingOpen) return null;

  const products =
    apiProducts.length > 0
      ? apiProducts
      : [
          { id: "demo-1", code: "PAY-CORE", name: "Payment Settlement Core" },
          { id: "demo-2", code: "IAM-EDGE", name: "Identity Federation Gateway" },
          { id: "demo-3", code: "LEDGER-X", name: "Double-Entry Clearing Ledger" },
          { id: "demo-4", code: "NOTIFY-HUB", name: "Event Notification Hub" },
        ];

  const toggleSource = (id: string) => {
    setSources((prev) =>
      prev.includes(id)
        ? prev.length > 1
          ? prev.filter((s) => s !== id)
          : prev
        : [...prev, id]
    );
  };

  const launch = async () => {
    setLaunching(true);
    try {
      const created = await createRun({
        product_code: selectedProductCode,
        operating_mode: "autonomous_research",
        trigger_type: "onboarding_wizard",
        scope_config: {
          sources,
          historical_depth_years: 5,
          objectives: "First-run guided product architecture dossier",
          workflow_id: workflowId,
        },
        cost_usd_budget: 6.0,
      });
      setLatestRunCode(created.run_code);
      void executeRun(created.run_code, { workflow_id: workflowId }).catch(() => {
        // run status page surfaces progress or failures directly
      });
      try {
        window.localStorage.setItem("apila.onboardingDone", "1");
      } catch {
        // ignore
      }
      pushToast(`Launched ${created.run_code} for ${selectedProductCode}`, "success");
      setOnboardingOpen(false);
      setStep(0);
      router.push(`/runs/${created.run_code}`);
    } catch (err) {
      pushToast(
        `Could not start run: ${err instanceof Error ? err.message : "API unavailable"}`,
        "error"
      );
    } finally {
      setLaunching(false);
    }
  };

  const dismiss = () => {
    try {
      window.localStorage.setItem("apila.onboardingDone", "1");
    } catch {
      // ignore
    }
    setOnboardingOpen(false);
    setStep(0);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      onKeyDown={(e) => {
        if (e.key === "Escape") dismiss();
      }}
    >
      <div
        className="fixed inset-0 bg-black/75 backdrop-blur-sm"
        aria-hidden="true"
        onClick={dismiss}
      />
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-label="Quick setup wizard"
        className="relative z-10 w-full max-w-2xl overflow-hidden rounded-2xl border border-[#2c3b5e] bg-[#0d1322] shadow-2xl"
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-[#1e2942] px-6 py-4 bg-gradient-to-r from-[#101c36] to-[#17122b]">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#2563eb] to-[#7c3aed] text-white">
              <Sparkles className="h-4 w-4" aria-hidden="true" />
            </div>
            <div>
              <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[#93c5fd]">
                Quick Setup
              </p>
              <h2 className="text-base font-semibold text-[#f8fafc]">
                Start Researching a Product
              </h2>
            </div>
          </div>
          <button
            onClick={dismiss}
            aria-label="Close onboarding wizard"
            className="rounded-lg p-1.5 text-[#94a3b8] hover:bg-[#1e2942] hover:text-white cursor-pointer"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        {/* Step indicator */}
        <div className="grid grid-cols-3 border-b border-[#1e2942] bg-[#0a0f1c] text-xs">
          {[
            { label: "1. Product", icon: <FolderGit2 className="h-3.5 w-3.5" /> },
            { label: "2. Sources", icon: <CheckCircle2 className="h-3.5 w-3.5" /> },
            { label: "3. Launch", icon: <Rocket className="h-3.5 w-3.5" /> },
          ].map((item, idx) => (
            <button
              key={item.label}
              onClick={() => setStep(idx)}
              className={`flex items-center justify-center gap-2 py-2.5 font-medium transition cursor-pointer ${
                step === idx
                  ? "border-b-2 border-[#3b82f6] text-[#93c5fd] bg-[#111c34]"
                  : idx < step
                  ? "text-[#6ee7b7]"
                  : "text-[#64748b]"
              }`}
            >
              {item.icon}
              {item.label}
            </button>
          ))}
        </div>

        {/* Body */}
        <div className="p-6 space-y-5">
          {step === 0 && (
            <div className="space-y-3">
              <p className="text-xs text-[#94a3b8]">
                Choose which product you want APILA to investigate and document.
                Your selection scopes every screen across the command centre.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {products.slice(0, 6).map((p) => {
                  const active = p.code === selectedProductCode;
                  return (
                    <button
                      key={p.code}
                      onClick={() => setSelectedProductCode(p.code)}
                      className={`rounded-xl border p-3.5 text-left transition cursor-pointer ${
                        active
                          ? "border-[#3b82f6] bg-[#142342]"
                          : "border-[#1e2942] bg-[#0a0f1c] hover:border-[#2c3b5e]"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-xs font-semibold text-[#60a5fa]">
                          {p.code}
                        </span>
                        {active && <Pill tone="emerald">Selected</Pill>}
                      </div>
                      <p className="mt-1 text-sm font-medium text-[#f1f5f9] truncate">
                        {p.name}
                      </p>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {step === 1 && (
            <div className="space-y-3">
              <p className="text-xs text-[#94a3b8]">
                Pick which repositories to search. APILA enforces this exact
                list server-side during discovery — e.g., select{" "}
                <strong>Confluence only</strong> for a focused wiki audit.
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                {SOURCE_OPTIONS.map((opt) => {
                  const checked = sources.includes(opt.id);
                  return (
                    <button
                      key={opt.id}
                      onClick={() => toggleSource(opt.id)}
                      className={`rounded-xl border p-3.5 text-left transition cursor-pointer ${
                        checked
                          ? "border-[#10b981]/50 bg-[#0d221d]"
                          : "border-[#1e2942] bg-[#0a0f1c] hover:border-[#2c3b5e]"
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="text-sm font-medium text-[#f1f5f9]">
                          {opt.label}
                        </span>
                        <Pill tone={checked ? "emerald" : "slate"}>
                          {checked ? "Enabled" : "Off"}
                        </Pill>
                      </div>
                      <p className="mt-1 text-xs text-[#94a3b8]">{opt.desc}</p>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-4">
              <div className="rounded-xl border border-[#1e2942] bg-[#0a0f1c] p-4 space-y-2.5 text-xs">
                <div className="flex items-center justify-between">
                  <span className="text-[#64748b]">Target Product</span>
                  <span className="font-mono font-semibold text-[#60a5fa]">
                    {selectedProductCode}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="text-[#64748b]">Allowed Sources</span>
                  <span className="font-mono text-[#a7f3d0]">
                    {sources.join(", ")}
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span className="flex items-center gap-1.5 text-[#64748b]">
                    <Cpu className="h-3.5 w-3.5" /> Active AI Model
                  </span>
                  <span className="font-mono text-[#c4b5fd]">
                    {routing
                      ? `${routing.default_provider}::${routing.default_model}`
                      : "deterministic (zero-cost local)"}
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2.5">
                {[
                  {
                    id: "full_dossier",
                    title: "Full 22-Section Dossier",
                    desc: "End-to-end discovery, trace, gaps & Mermaid diagrams",
                  },
                  {
                    id: "deep_research",
                    title: "Deep Research Run",
                    desc: "Multi-hop iterative investigation for hard questions",
                  },
                ].map((wf) => (
                  <button
                    key={wf.id}
                    onClick={() => setWorkflowId(wf.id)}
                    className={`rounded-xl border p-3 text-left transition cursor-pointer ${
                      workflowId === wf.id
                        ? "border-[#7c3aed] bg-[#1a1433]"
                        : "border-[#1e2942] bg-[#0a0f1c] hover:border-[#2c3b5e]"
                    }`}
                  >
                    <p className="text-xs font-semibold text-[#f1f5f9]">
                      {wf.title}
                    </p>
                    <p className="mt-1 text-[11px] text-[#94a3b8]">{wf.desc}</p>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="flex items-center justify-between border-t border-[#1e2942] bg-[#0a0f1c] px-6 py-3.5">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => (step > 0 ? setStep(step - 1) : dismiss())}
          >
            {step > 0 ? "Back" : "Skip for now"}
          </Button>
          {step < 2 ? (
            <Button size="sm" onClick={() => setStep(step + 1)}>
              Next Step <ArrowRight className="h-3.5 w-3.5" />
            </Button>
          ) : (
            <Button size="sm" onClick={() => void launch()} disabled={launching}>
              <Play className="h-3.5 w-3.5" />
              {launching ? "Launching…" : "Launch First Run"}
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}
