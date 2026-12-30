"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  Bot,
  ChevronLeft,
  ChevronRight,
  Compass,
  Cpu,
  ExternalLink,
  FileCheck2,
  FileClock,
  FileSearch,
  FolderGit2,
  Gauge,
  GitCompareArrows,
  Layers,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Network,
  Play,
  Plug,
  RefreshCw,
  Rocket,
  ScrollText,
  Search,
  Send,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Sun,
  UserCheck,
  X,
  Zap,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useIntel } from "@/components/shell/intel-context";
import { OnboardingWizard } from "@/components/shell/onboarding-wizard";
import {
  AuthorityPill,
  EvidenceStatusPill,
  Pill,
  SeverityPill,
  SourceBadge,
  useFocusTrap,
} from "@/components/ui/primitives";
import { ApiFinding, fetchFindings } from "@/lib/api-client";
import { FINDINGS, PRODUCTS } from "@/lib/mock-data/apila-data";
import { ALLOW_DEMO_FALLBACK } from "@/lib/runtime-flags";

interface NavItem {
  label: string;
  href: string;
  icon: React.ReactNode;
  badgeKey?: "conflicts" | "gaps" | "live_run";
  staticBadge?: string;
}

interface NavGroup {
  label: string;
  adminOnly?: boolean;
  items: NavItem[];
}

// Calm, task-oriented navigation (Simple View = 8 focused items; Admin adds 5 platform tools).
// Secondary power views (/versions, /repositories, /quality, /runs/[id]/workflow) stay 1 click away via page tabs & Cmd+K.
const NAV_GROUPS: NavGroup[] = [
  {
    label: "Workspace",
    items: [
      { label: "Overview", href: "/", icon: <LayoutDashboard className="h-4 w-4" aria-hidden="true" /> },
      { label: "Products", href: "/products", icon: <Compass className="h-4 w-4" aria-hidden="true" /> },
      { label: "Research", href: "/workspace", icon: <Play className="h-4 w-4" aria-hidden="true" />, badgeKey: "live_run" },
    ],
  },
  {
    label: "Review",
    items: [
      { label: "Conflicts", href: "/conflicts", icon: <AlertTriangle className="h-4 w-4" aria-hidden="true" />, badgeKey: "conflicts" },
      { label: "Gaps", href: "/gaps", icon: <FileClock className="h-4 w-4" aria-hidden="true" />, badgeKey: "gaps" },
      { label: "Evidence", href: "/evidence", icon: <FileSearch className="h-4 w-4" aria-hidden="true" /> },
    ],
  },
  {
    label: "Deliverables",
    items: [
      { label: "Document Studio", href: "/studio/latest", icon: <FileCheck2 className="h-4 w-4" aria-hidden="true" /> },
      { label: "Publish", href: "/publisher", icon: <Send className="h-4 w-4" aria-hidden="true" /> },
    ],
  },
  {
    label: "Platform",
    adminOnly: true,
    items: [
      { label: "Agents", href: "/agents", icon: <Bot className="h-4 w-4" aria-hidden="true" />, staticBadge: "19" },
      { label: "Models", href: "/models", icon: <Cpu className="h-4 w-4" aria-hidden="true" />, staticBadge: "8" },
      { label: "Connectors", href: "/connectors", icon: <Plug className="h-4 w-4" aria-hidden="true" /> },
      { label: "Audit Log", href: "/audit", icon: <ScrollText className="h-4 w-4" aria-hidden="true" /> },
      { label: "Settings", href: "/settings", icon: <Settings className="h-4 w-4" aria-hidden="true" /> },
    ],
  },
];

// Additional searchable views for Cmd+K Command Palette
const EXTRA_COMMAND_ROUTES: { label: string; href: string; group: string; icon: React.ReactNode }[] = [
  { label: "Sources & Eras Configurator", href: "/products/__CODE__/sources", group: "Products", icon: <Layers className="h-4 w-4" /> },
  { label: "Repositories Explorer", href: "/repositories", group: "Review", icon: <FolderGit2 className="h-4 w-4" /> },
  { label: "Version Compare & Lineage", href: "/versions", group: "Review", icon: <GitCompareArrows className="h-4 w-4" /> },
  { label: "Quality Dashboard", href: "/quality", group: "Review", icon: <Gauge className="h-4 w-4" /> },
  { label: "Latest Research Run", href: "/runs/__RUN__", group: "Research", icon: <Activity className="h-4 w-4" /> },
  { label: "Workflow Stage Graph", href: "/runs/__RUN__/workflow", group: "Research", icon: <Network className="h-4 w-4" /> },
];

const FLAT_NAV = NAV_GROUPS.flatMap((g) =>
  g.items.map((i) => ({ ...i, group: g.label }))
);

function initialsOf(name?: string | null): string {
  if (!name) return "U";
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length >= 2) return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  return name.slice(0, 2).toUpperCase();
}

function IntelDrawerContent() {
  const { intel, closeIntel, latestDossierId } = useIntel();
  if (!intel) return null;
  const studioHref = latestDossierId ? `/studio/${latestDossierId}` : "/workspace";

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between border-b border-[#1e2942] px-4 py-3">
        <div className="min-w-0">
          <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-[#60a5fa]">
            Details
          </p>
          <p className="truncate text-sm font-medium text-[#f1f5f9]">
            {intel.kind === "finding" && `${intel.data.code} · Finding`}
            {intel.kind === "agent" && `#${intel.data.roleNumber} · ${intel.data.name}`}
            {intel.kind === "conflict" && `${intel.data.code} · Conflict`}
            {intel.kind === "gap" && `${intel.data.code} · Gap`}
            {intel.kind === "node" && `Stage · ${intel.data.label}`}
            {intel.kind === "doc" && intel.data.externalId}
          </p>
        </div>
        <button
          type="button"
          onClick={closeIntel}
          aria-label="Close details panel"
          className="rounded-lg p-1.5 text-[#94a3b8] hover:bg-[#141c30] hover:text-[#f1f5f9] cursor-pointer"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4 text-xs">
        {intel.kind === "finding" && (
          <>
            <div className="flex flex-wrap gap-1.5">
              <EvidenceStatusPill status={intel.data.evidenceStatus} />
              <Pill tone="slate">{intel.data.component}</Pill>
              <Pill tone="blue">Confidence: {Math.round(intel.data.confidence * 100)}%</Pill>
            </div>
            <p className="text-sm leading-relaxed text-[#e2e8f0]">{intel.data.claim}</p>
            <div className="rounded-lg border border-[#1e2942] bg-[#0a0f1c] p-3 space-y-1.5">
              <p className="font-medium text-[#94a3b8]">Calibration basis</p>
              <p className="text-[#cbd5e1]">{intel.data.confidenceMethod}</p>
              <p className="text-[#64748b] pt-1">
                Created by <span className="font-mono text-[#93c5fd]">{intel.data.createdByAgent}</span> · Verified by{" "}
                <span className="font-mono text-[#c4b5fd]">{intel.data.verifiedByAgent}</span>
              </p>
            </div>
            {intel.data.reviewerNotes && (
              <div className="rounded-lg border border-[#f59e0b]/30 bg-[#f59e0b]/10 p-3 text-[#fde68a]">
                <p className="font-medium mb-1">Reviewer Note</p>
                <p>{intel.data.reviewerNotes}</p>
              </div>
            )}
            <div className="space-y-2.5">
              <p className="font-medium text-[#94a3b8]">
                Source Evidence ({intel.data.evidence.length})
              </p>
              {intel.data.evidence.length === 0 ? (
                <p className="rounded-lg border border-dashed border-[#2c3b5e] p-3 text-[#94a3b8]">
                  No direct source attached — marked as an inference requiring owner confirmation.
                </p>
              ) : (
                intel.data.evidence.map((ev, i) => (
                  <div key={i} className="rounded-lg border border-[#1e2942] bg-[#10182b] p-3 space-y-2">
                    <div className="flex items-center justify-between gap-2">
                      <SourceBadge type={ev.source} />
                      <Pill tone={ev.stance === "contradicts" ? "red" : ev.stance === "supports" ? "emerald" : "slate"}>
                        {ev.stance}
                      </Pill>
                    </div>
                    <p className="font-medium text-[#f1f5f9]">
                      {ev.title} <span className="font-mono text-[#64748b]">({ev.version})</span>
                    </p>
                    <p className="font-mono text-[11px] text-[#60a5fa]">{ev.section}</p>
                    <blockquote className="border-l-2 border-[#3b82f6]/50 pl-2.5 italic text-[#cbd5e1]">
                      “{ev.excerpt}”
                    </blockquote>
                    <p className="flex min-w-0 items-center gap-1 text-[11px] text-[#64748b]">
                      <ExternalLink className="h-3 w-3 shrink-0" />
                      <span className="truncate">{ev.url}</span>
                    </p>
                  </div>
                ))
              )}
            </div>
            {intel.data.dossierSections.length > 0 && (
              <div>
                <p className="font-medium text-[#94a3b8] mb-1.5">Referenced in Dossier Sections</p>
                <div className="flex flex-wrap gap-1.5">
                  {intel.data.dossierSections.map((sec) => (
                    <Link
                      key={sec}
                      href={studioHref}
                      className="rounded border border-[#25324f] bg-[#10182b] px-2 py-1 font-mono text-[11px] text-[#93c5fd] hover:border-[#3b82f6]"
                    >
                      §{String(sec).padStart(2, "0")}
                    </Link>
                  ))}
                </div>
              </div>
            )}
          </>
        )}

        {intel.kind === "agent" && (
          <>
            <div className="flex flex-wrap gap-1.5">
              <Pill tone={intel.data.executionKind === "deterministic" ? "emerald" : intel.data.executionKind === "llm" ? "violet" : "blue"}>
                {intel.data.executionKind}
              </Pill>
              {intel.data.modelProfile && <Pill tone="slate">{intel.data.modelProfile}</Pill>}
              <Pill tone="indigo">Role #{intel.data.roleNumber}</Pill>
            </div>
            <p className="text-sm text-[#cbd5e1]">{intel.data.description}</p>
            <div className="grid grid-cols-2 gap-2.5">
              {[
                ["Tokens Used", intel.data.tokensUsed.toLocaleString()],
                ["Run Cost", `$${intel.data.costUsd.toFixed(2)}`],
                ["Tool Calls", `${intel.data.toolCalls} (${intel.data.toolFailures} fail)`],
                ["Latency", `${(intel.data.latencyMs / 1000).toFixed(2)}s`],
                ["Timeout", `${intel.data.timeoutSec}s`],
                ["Max Retries", `${intel.data.maxRetries}`],
              ].map(([k, v]) => (
                <div key={k} className="rounded-lg border border-[#1e2942] bg-[#0a0f1c] p-2.5">
                  <p className="text-[10px] text-[#64748b] uppercase tracking-wider">{k}</p>
                  <p className="mt-0.5 font-mono text-sm text-[#f1f5f9] tabular-nums">{v}</p>
                </div>
              ))}
            </div>
            <div>
              <p className="font-medium text-[#94a3b8] mb-1.5">Allowed Tools</p>
              <div className="flex flex-wrap gap-1.5">
                {intel.data.allowedTools.map((t) => (
                  <span key={t} className="rounded bg-[#141c30] px-2 py-1 font-mono text-[11px] text-[#93c5fd] border border-[#25324f]">
                    {t}
                  </span>
                ))}
              </div>
            </div>
            {intel.data.handoffTo.length > 0 && (
              <div>
                <p className="font-medium text-[#94a3b8] mb-1.5">Hands Off To</p>
                <div className="flex flex-wrap gap-1.5">
                  {intel.data.handoffTo.map((h) => (
                    <Pill key={h} tone="slate">{h}</Pill>
                  ))}
                </div>
              </div>
            )}
          </>
        )}

        {intel.kind === "conflict" && (
          <>
            <div className="flex flex-wrap gap-1.5">
              <SeverityPill severity={intel.data.severity} />
              <Pill tone="slate">{intel.data.component}</Pill>
              <Pill tone="amber">{intel.data.status}</Pill>
            </div>
            <p className="text-sm text-[#f1f5f9]">{intel.data.summary}</p>
            <div className="space-y-2.5">
              <div className="rounded-lg border border-[#10b981]/30 bg-[#10b981]/8 p-3">
                <p className="text-[10px] uppercase tracking-wider text-[#6ee7b7] font-semibold">Claim A · {intel.data.findingASource}</p>
                <p className="mt-1 text-[#e2e8f0]">{intel.data.findingAClaim}</p>
              </div>
              <div className="rounded-lg border border-[#ef4444]/30 bg-[#ef4444]/8 p-3">
                <p className="text-[10px] uppercase tracking-wider text-[#fca5a5] font-semibold">Claim B · {intel.data.findingBSource}</p>
                <p className="mt-1 text-[#e2e8f0]">{intel.data.findingBClaim}</p>
              </div>
            </div>
            {intel.data.resolutionNote && (
              <div className="rounded-lg border border-[#1e2942] bg-[#0a0f1c] p-3 text-[#cbd5e1]">
                <p className="font-medium text-[#94a3b8] mb-1">Resolution Note</p>
                <p>{intel.data.resolutionNote}</p>
              </div>
            )}
          </>
        )}

        {intel.kind === "gap" && (
          <>
            <div className="flex flex-wrap gap-1.5">
              <SeverityPill severity={intel.data.severity} />
              <Pill tone="indigo">{intel.data.category}</Pill>
              <Pill tone="slate">{intel.data.status}</Pill>
            </div>
            <p className="text-sm text-[#f1f5f9]">{intel.data.description}</p>
            <div className="space-y-2.5">
              <div className="rounded-lg border border-[#1e2942] bg-[#0a0f1c] p-3">
                <p className="font-medium text-[#94a3b8]">Missing Evidence</p>
                <p className="mt-1 text-[#cbd5e1]">{intel.data.missingEvidence}</p>
              </div>
              <div className="rounded-lg border border-[#1e2942] bg-[#0a0f1c] p-3">
                <p className="font-medium text-[#94a3b8]">Impact</p>
                <p className="mt-1 text-[#cbd5e1]">{intel.data.businessImpact}</p>
                <p className="mt-1 text-[#94a3b8]">{intel.data.technicalImpact}</p>
              </div>
              <div className="rounded-lg border border-[#7c3aed]/35 bg-[#7c3aed]/10 p-3">
                <p className="text-[10px] uppercase tracking-wider font-semibold text-[#c4b5fd]">
                  Suggested Resolution · {intel.data.proposalKind === "evidence_backed_conclusion" ? "Evidence-Backed" : "Recommendation"}
                </p>
                <p className="mt-1 text-[#e2e8f0]">{intel.data.suggestedResolution}</p>
              </div>
            </div>
          </>
        )}

        {intel.kind === "node" && (
          <>
            <div className="flex flex-wrap gap-1.5">
              <Pill tone={intel.data.status === "running" ? "blue" : intel.data.status === "succeeded" ? "emerald" : intel.data.status === "awaiting" ? "violet" : "amber"}>
                {intel.data.status}
              </Pill>
              <Pill tone="slate">Duration: {intel.data.duration}</Pill>
              <Pill tone="indigo">Findings: {intel.data.findingsCount}</Pill>
            </div>
            <div className="rounded-lg border border-[#1e2942] bg-[#0a0f1c] p-3 space-y-1">
              <p className="text-[#64748b] text-[10px] uppercase tracking-wider">Stage Key</p>
              <p className="font-mono text-[#93c5fd]">{intel.data.stage}</p>
              <p className="text-[#64748b] text-[10px] uppercase tracking-wider pt-2">Assigned Roles</p>
              <p className="text-[#e2e8f0]">{intel.data.agents}</p>
            </div>
            <p className="text-sm text-[#cbd5e1]">{intel.data.summary}</p>
          </>
        )}

        {intel.kind === "doc" && (
          <>
            <div className="flex flex-wrap gap-1.5">
              <SourceBadge type={intel.data.sourceType} />
              <AuthorityPill authority={intel.data.authorityClass} />
            </div>
            <p className="text-sm font-medium text-[#f1f5f9]">{intel.data.title}</p>
            <div className="rounded-lg border border-[#1e2942] bg-[#0a0f1c] p-3 space-y-1.5">
              <p><span className="text-[#64748b]">Owner:</span> {intel.data.owner}</p>
              <p><span className="text-[#64748b]">Latest:</span> <span className="font-mono">{intel.data.latestVersion}</span> ({intel.data.versionCount} revisions)</p>
              <p><span className="text-[#64748b]">Hash:</span> <span className="font-mono text-[11px]">{intel.data.contentHash}</span></p>
              <p><span className="text-[#64748b]">ACLs:</span> <span className="font-mono text-[11px]">{intel.data.aclPrincipals.join(", ")}</span></p>
            </div>
            {intel.data.extractionError && (
              <div className="rounded-lg border border-[#ef4444]/35 bg-[#ef4444]/10 p-3 text-[#fca5a5]">
                <p className="font-medium mb-1">Extraction Blocked / Failed</p>
                <p>{intel.data.extractionError}</p>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const {
    intel,
    commandOpen,
    setCommandOpen,
    setOnboardingOpen,
    activeRunStatus,
    latestRunCode,
    latestDossierId,
    selectedProductCode,
    setSelectedProductCode,
    apiProducts,
    openConflictsCount,
    openGapsCount,
    currentUser,
    navMode,
    setNavMode,
    theme,
    toggleTheme,
    toasts,
    openIntel,
    closeIntel,
    backendState,
    health,
    authReady,
    refreshBackend,
    resetSession,
    pushToast,
  } = useIntel();

  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [liveFindings, setLiveFindings] = useState<ApiFinding[]>([]);
  const accountRef = useRef<HTMLDivElement | null>(null);
  const commandPaletteRef = useFocusTrap<HTMLDivElement>(commandOpen);
  const mobileDrawerRef = useFocusTrap<HTMLElement>(mobileOpen);
  const intelDrawerRef = useFocusTrap<HTMLElement>(Boolean(intel));

  const resolveHref = (href: string) => {
    if (href === "/studio/latest") {
      return latestDossierId ? `/studio/${latestDossierId}` : "/studio/latest";
    }
    return href
      .replace("__CODE__", encodeURIComponent(selectedProductCode))
      .replace("__RUN__", latestRunCode || "latest");
  };

  const getBadge = (item: NavItem): { text: string; tone: "blue" | "red" | "amber" | "slate" } | null => {
    if (item.staticBadge) return { text: item.staticBadge, tone: "slate" };
    if (item.badgeKey === "conflicts" && openConflictsCount !== null && openConflictsCount > 0) {
      return { text: String(openConflictsCount), tone: "red" };
    }
    if (item.badgeKey === "gaps" && openGapsCount !== null && openGapsCount > 0) {
      return { text: String(openGapsCount), tone: "amber" };
    }
    if (item.badgeKey === "live_run" && activeRunStatus === "running") {
      return { text: "LIVE", tone: "blue" };
    }
    return null;
  };

  const isOnAdminRoute = useMemo(
    () =>
      ["/agents", "/models", "/connectors", "/audit", "/settings"].some((p) =>
        pathname.startsWith(p)
      ),
    [pathname]
  );

  const visibleNavGroups = useMemo(
    () =>
      NAV_GROUPS.filter(
        (g) => !g.adminOnly || navMode === "admin" || isOnAdminRoute
      ),
    [navMode, isOnAdminRoute]
  );

  const productOptions = useMemo(() => {
    if (apiProducts.length > 0) {
      return apiProducts.map((p) => ({ code: p.code, name: p.name }));
    }
    return ALLOW_DEMO_FALLBACK
      ? PRODUCTS.map((p) => ({ code: p.code, name: p.name }))
      : [{ code: selectedProductCode, name: selectedProductCode }];
  }, [apiProducts, selectedProductCode]);

  const breadcrumb = useMemo(() => {
    if (pathname.startsWith("/products/") && pathname.endsWith("/sources")) {
      return { group: "Products", label: "Sources & Eras" };
    }
    if (pathname.startsWith("/runs/") && pathname.endsWith("/workflow")) {
      return { group: "Research", label: "Workflow Graph" };
    }
    if (pathname.startsWith("/runs/")) {
      return { group: "Research", label: "Run Detail" };
    }
    if (pathname.startsWith("/studio/")) {
      return { group: "Deliverables", label: "Document Studio" };
    }
    if (pathname.startsWith("/versions")) return { group: "Review", label: "Version Compare" };
    if (pathname.startsWith("/repositories")) return { group: "Review", label: "Repositories" };
    if (pathname.startsWith("/quality")) return { group: "Review", label: "Quality Dashboard" };
    const found =
      FLAT_NAV.find((n) => n.href === pathname) ??
      FLAT_NAV.find((n) => n.href !== "/" && pathname.startsWith(`/${n.href.split("/")[1]}`));
    return found ? { group: found.group, label: found.label } : { group: "Workspace", label: "Overview" };
  }, [pathname]);

  // Fetch live findings for Cmd+K when opened
  useEffect(() => {
    if (!commandOpen || !authReady) return;
    let cancelled = false;
    void fetchFindings({ product_code: selectedProductCode, limit: 20 })
      .then((rows) => {
        if (!cancelled) setLiveFindings(rows);
      })
      .catch(() => {
        if (!cancelled) setLiveFindings([]);
      });
    return () => {
      cancelled = true;
    };
  }, [commandOpen, authReady, selectedProductCode]);

  // Close account dropdown on outside click
  useEffect(() => {
    if (!accountOpen) return;
    const onDown = (e: MouseEvent) => {
      if (accountRef.current && !accountRef.current.contains(e.target as Node)) {
        setAccountOpen(false);
      }
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [accountOpen]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCommandOpen(!commandOpen);
      } else if (e.key === "Escape") {
        setCommandOpen(false);
        setMobileOpen(false);
        setAccountOpen(false);
        closeIntel();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [commandOpen, setCommandOpen, closeIntel]);

  const allCommandRoutes = useMemo(
    () => [
      ...FLAT_NAV.map((n) => ({ label: n.label, href: resolveHref(n.href), group: n.group, icon: n.icon })),
      ...EXTRA_COMMAND_ROUTES.filter((r) => !r.href.includes("__RUN__") || Boolean(latestRunCode)).map((r) => ({
        ...r,
        href: resolveHref(r.href),
      })),
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [selectedProductCode, latestDossierId, latestRunCode]
  );

  const filteredRoutes = allCommandRoutes.filter((n) =>
    `${n.label} ${n.group}`.toLowerCase().includes(query.toLowerCase())
  );

  const matchingFindings = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return [];
    if (authReady && liveFindings.length > 0) {
      return liveFindings
        .filter((f) => `${f.finding_code} ${f.claim} ${f.component || ""}`.toLowerCase().includes(q))
        .slice(0, 6)
        .map((f) => ({ id: f.id, code: f.finding_code, claim: f.claim, isLive: true }));
    }
    if (!ALLOW_DEMO_FALLBACK) return [];
    return FINDINGS.filter((f) => `${f.code} ${f.claim} ${f.component}`.toLowerCase().includes(q))
      .slice(0, 6)
      .map((f) => ({ id: f.id, code: f.code, claim: f.claim, isLive: false }));
  }, [query, authReady, liveFindings]);

  const displayName = currentUser?.display_name || (backendState === "live" ? "Signed-in User" : "Demo Reviewer");
  const roleLabel = currentUser?.roles?.[0] || (backendState === "live" ? "Authenticated" : "Demo Mode");

  return (
    <div className="flex min-h-screen w-full bg-[#070b14] text-[#f1f5f9]">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-[60] focus:rounded-lg focus:bg-[#2563eb] focus:px-3 focus:py-2 focus:text-xs focus:font-semibold focus:text-white focus:shadow-lg"
      >
        Skip to main content
      </a>

      {/* Desktop Sidebar */}
      <aside
        aria-label="Primary navigation"
        className={cn(
          "hidden lg:flex flex-col shrink-0 border-r border-[#1e2942] bg-[#0a0f1d] transition-[width] duration-200 sticky top-0 h-screen",
          collapsed ? "w-[68px]" : "w-[236px]"
        )}
      >
        <div className="flex h-14 items-center justify-between border-b border-[#1e2942] px-3.5">
          <Link href="/" className="flex items-center gap-2.5 overflow-hidden">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-[#2563eb] to-[#7c3aed] text-white shadow-sm">
              <Sparkles className="h-4 w-4" aria-hidden="true" />
            </div>
            {!collapsed && (
              <div className="min-w-0 leading-tight">
                <div className="text-sm font-semibold tracking-[0.18em] text-[#f8fafc]">
                  APILA
                </div>
                <div className="truncate text-[10px] text-[#64748b]">
                  Living Architecture
                </div>
              </div>
            )}
          </Link>
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="hidden lg:inline-flex rounded-md p-1 text-[#64748b] hover:bg-[#141c30] hover:text-[#e2e8f0] cursor-pointer"
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>

        {/* Simple vs Admin Nav Mode Toggle */}
        {!collapsed && (
          <div className="px-3 pt-3">
            <div
              role="group"
              aria-label="Navigation view mode"
              className="grid grid-cols-2 rounded-lg border border-[#1e2942] bg-[#060911] p-0.5 text-[10px] font-semibold"
            >
              <button
                type="button"
                aria-pressed={navMode === "simple"}
                onClick={() => setNavMode("simple")}
                className={cn(
                  "rounded-md py-1 transition cursor-pointer",
                  navMode === "simple"
                    ? "bg-[#172544] text-[#93c5fd]"
                    : "text-[#64748b] hover:text-[#cbd5e1]"
                )}
              >
                Workspace
              </button>
              <button
                type="button"
                aria-pressed={navMode === "admin"}
                onClick={() => setNavMode("admin")}
                className={cn(
                  "flex items-center justify-center gap-1 rounded-md py-1 transition cursor-pointer",
                  navMode === "admin"
                    ? "bg-[#251842] text-[#c4b5fd]"
                    : "text-[#64748b] hover:text-[#cbd5e1]"
                )}
              >
                <SlidersHorizontal className="h-2.5 w-2.5" aria-hidden="true" /> Admin
              </button>
            </div>
          </div>
        )}

        <nav aria-label="Workspace sections" className="flex-1 overflow-y-auto px-2.5 py-3 space-y-4">
          {visibleNavGroups.map((group) => (
            <div key={group.label}>
              {!collapsed && (
                <p className="px-2.5 mb-1.5 text-[10px] font-semibold uppercase tracking-[0.14em] text-[#475569]">
                  {group.label}
                </p>
              )}
              <div className="space-y-0.5">
                {group.items.map((item) => {
                  const targetHref = resolveHref(item.href);
                  const isActive =
                    item.href === "/"
                      ? pathname === "/"
                      : item.href === "/studio/latest"
                      ? pathname.startsWith("/studio/")
                      : pathname.startsWith(`/${item.href.split("/")[1]}`);
                  const badge = getBadge(item);
                  return (
                    <Link
                      key={item.href}
                      href={targetHref}
                      title={collapsed ? item.label : undefined}
                      aria-current={isActive ? "page" : undefined}
                      className={cn(
                        "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#3b82f6]",
                        isActive
                          ? "bg-[#172544] text-[#93c5fd] border border-[#3b82f6]/35"
                          : "text-[#94a3b8] border border-transparent hover:bg-[#11192d] hover:text-[#e2e8f0]",
                        collapsed && "justify-center px-0"
                      )}
                    >
                      <span className="shrink-0">{item.icon}</span>
                      {!collapsed && <span className="truncate flex-1">{item.label}</span>}
                      {!collapsed && badge && (
                        <span
                          className={cn(
                            "rounded px-1.5 py-0.5 text-[10px] font-semibold tabular-nums",
                            badge.tone === "blue" && "bg-[#2563eb]/20 text-[#93c5fd]",
                            badge.tone === "red" && "bg-[#ef4444]/15 text-[#fca5a5]",
                            badge.tone === "amber" && "bg-[#f59e0b]/15 text-[#fcd34d]",
                            badge.tone === "slate" && "bg-[#1e2942] text-[#94a3b8]"
                          )}
                        >
                          {badge.text}
                        </span>
                      )}
                    </Link>
                  );
                })}
              </div>
            </div>
          ))}
          {!collapsed && navMode === "simple" && !isOnAdminRoute && (
            <button
              type="button"
              onClick={() => setNavMode("admin")}
              className="w-full rounded-lg border border-dashed border-[#25324f] px-2.5 py-2 text-left text-[11px] text-[#64748b] hover:border-[#3b82f6]/40 hover:text-[#93c5fd] cursor-pointer"
            >
              + Admin Tools (5)
            </button>
          )}
        </nav>

        {/* Quiet health & quick setup footer (moved out of crowded top bar) */}
        {!collapsed && (
          <div className="border-t border-[#1e2942] p-3 space-y-2 text-[11px]">
            <button
              type="button"
              onClick={() => setOnboardingOpen(true)}
              className="flex w-full items-center justify-center gap-1.5 rounded-lg border border-[#7c3aed]/35 bg-[#1a1333] px-2.5 py-1.5 text-[11px] font-medium text-[#c4b5fd] hover:bg-[#231945] cursor-pointer"
            >
              <Rocket className="h-3.5 w-3.5" aria-hidden="true" />
              Quick Setup Wizard
            </button>
            <button
              type="button"
              onClick={async () => {
                await refreshBackend();
                pushToast("Checked backend status", "info");
              }}
              title="Click to refresh API connection status"
              className="flex w-full items-center gap-1.5 text-left text-[#94a3b8] hover:text-[#f1f5f9] cursor-pointer"
            >
              <span
                className={cn(
                  "h-2 w-2 rounded-full shrink-0",
                  backendState === "live"
                    ? "bg-[#34d399]"
                    : backendState === "checking"
                    ? "bg-[#60a5fa] animate-pulse"
                    : "bg-[#fbbf24]"
                )}
              />
              <span className="truncate flex-1">
                {backendState === "live"
                  ? health?.source_mode === "mock"
                    ? "Connected · sample sources"
                    : "Connected · live sources"
                  : backendState === "checking"
                  ? "Connecting…"
                  : "Offline preview"}
              </span>
              <RefreshCw className="h-3 w-3 shrink-0 text-[#64748b]" aria-hidden="true" />
            </button>
          </div>
        )}
      </aside>

      {/* Mobile Nav Drawer (full parity: switcher, Simple/Admin, theme, Quick Setup, focus trap) */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div className="fixed inset-0 bg-black/70" aria-hidden="true" onClick={() => setMobileOpen(false)} />
          <aside
            ref={mobileDrawerRef}
            role="dialog"
            aria-modal="true"
            aria-label="Navigation menu"
            className="relative z-10 flex w-72 flex-col bg-[#0a0f1d] border-r border-[#1e2942]"
          >
            <div className="flex h-14 items-center justify-between border-b border-[#1e2942] px-4">
              <span className="text-sm font-semibold tracking-[0.18em]">APILA</span>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="p-1 text-[#94a3b8] hover:text-[#f1f5f9] cursor-pointer"
              >
                <X className="h-5 w-5" aria-hidden="true" />
              </button>
            </div>
            <div className="border-b border-[#1e2942] p-3 space-y-2.5">
              <select
                aria-label="Active Product"
                value={selectedProductCode}
                onChange={(e) => {
                  setSelectedProductCode(e.target.value);
                  pushToast(`Switched to ${e.target.value}`, "info");
                }}
                className="w-full rounded-lg border border-[#25324f] bg-[#0f1627] px-2.5 py-2 text-xs text-[#f1f5f9]"
              >
                {productOptions.map((p) => (
                  <option key={p.code} value={p.code} className="bg-[#0a0f1d]">
                    {p.code} — {p.name}
                  </option>
                ))}
              </select>
              <div className="grid grid-cols-2 rounded-lg border border-[#1e2942] bg-[#060911] p-0.5 text-[10px] font-semibold">
                <button
                  type="button"
                  aria-pressed={navMode === "simple"}
                  onClick={() => setNavMode("simple")}
                  className={cn(
                    "rounded-md py-1",
                    navMode === "simple" ? "bg-[#172544] text-[#93c5fd]" : "text-[#64748b]"
                  )}
                >
                  Workspace
                </button>
                <button
                  type="button"
                  aria-pressed={navMode === "admin"}
                  onClick={() => setNavMode("admin")}
                  className={cn(
                    "rounded-md py-1",
                    navMode === "admin" ? "bg-[#251842] text-[#c4b5fd]" : "text-[#64748b]"
                  )}
                >
                  Admin
                </button>
              </div>
            </div>
            <nav aria-label="Mobile navigation" className="flex-1 overflow-y-auto p-3 space-y-4">
              {visibleNavGroups.map((g) => (
                <div key={g.label}>
                  <p className="px-2 mb-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-[#475569]">
                    {g.label}
                  </p>
                  {g.items.map((item) => {
                    const badge = getBadge(item);
                    const isActive =
                      item.href === "/"
                        ? pathname === "/"
                        : item.href === "/studio/latest"
                        ? pathname.startsWith("/studio/")
                        : pathname.startsWith(`/${item.href.split("/")[1]}`);
                    return (
                      <Link
                        key={item.href}
                        href={resolveHref(item.href)}
                        onClick={() => setMobileOpen(false)}
                        aria-current={isActive ? "page" : undefined}
                        className={cn(
                          "flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs font-medium",
                          isActive ? "bg-[#172544] text-[#93c5fd]" : "text-[#94a3b8]"
                        )}
                      >
                        {item.icon}
                        <span className="flex-1">{item.label}</span>
                        {badge && (
                          <span className="rounded bg-[#1e2942] px-1.5 py-0.5 text-[10px] font-semibold text-[#cbd5e1]">
                            {badge.text}
                          </span>
                        )}
                      </Link>
                    );
                  })}
                </div>
              ))}
            </nav>
            <div className="border-t border-[#1e2942] p-3 flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => {
                  setMobileOpen(false);
                  setOnboardingOpen(true);
                }}
                className="flex-1 rounded-lg border border-[#7c3aed]/35 bg-[#1a1333] px-2.5 py-1.5 text-xs font-medium text-[#c4b5fd]"
              >
                Quick Setup
              </button>
              <button
                type="button"
                onClick={toggleTheme}
                aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#1e2942] bg-[#0f1627] text-[#94a3b8]"
              >
                {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
              </button>
            </div>
          </aside>
        </div>
      )}

      {/* Main Column */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Calm, Decluttered Top Bar */}
        <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center justify-between gap-3 border-b border-[#1e2942] bg-[#0a0f1d]/90 px-4 backdrop-blur-md">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="lg:hidden rounded-lg p-1.5 text-[#94a3b8] hover:bg-[#141c30]"
            >
              <Menu className="h-5 w-5" aria-hidden="true" />
            </button>

            {/* Primary Global Product Switcher with Code + Name */}
            <div className="flex items-center gap-2 rounded-lg border border-[#25324f] bg-[#0f1627] px-2.5 py-1.5 min-w-0">
              <Compass className="h-3.5 w-3.5 text-[#60a5fa] shrink-0" aria-hidden="true" />
              <select
                aria-label="Active Product"
                value={selectedProductCode}
                onChange={(e) => {
                  setSelectedProductCode(e.target.value);
                  pushToast(`Scoped workspace to ${e.target.value}`, "info");
                }}
                className="bg-transparent text-xs font-medium text-[#f1f5f9] focus:outline-none cursor-pointer max-w-[180px] sm:max-w-[260px] truncate"
              >
                {productOptions.map((p) => (
                  <option
                    key={p.code}
                    value={p.code}
                    className="bg-[#0a0f1d] text-[#f1f5f9]"
                  >
                    {p.code} — {p.name}
                  </option>
                ))}
              </select>
            </div>

            <div className="hidden lg:flex items-center gap-1.5 text-xs text-[#64748b] truncate">
              <span>{breadcrumb.group}</span>
              <span>/</span>
              <span className="font-medium text-[#e2e8f0] truncate">{breadcrumb.label}</span>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={() => setCommandOpen(true)}
              aria-label="Open command palette"
              className="flex items-center gap-2 rounded-lg border border-[#1e2942] bg-[#0f1627] px-2.5 py-1.5 text-xs text-[#94a3b8] hover:border-[#3b82f6]/50 hover:text-[#e2e8f0] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#3b82f6] cursor-pointer"
            >
              <Search className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">Search…</span>
              <kbd className="hidden md:inline rounded border border-[#2c3b5e] bg-[#090e1a] px-1 text-[10px] font-mono text-[#64748b]">
                ⌘K
              </kbd>
            </button>

            <button
              type="button"
              onClick={toggleTheme}
              aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
              title={theme === "dark" ? "Light theme" : "Dark theme"}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-[#1e2942] bg-[#0f1627] text-[#94a3b8] hover:border-[#3b82f6]/50 hover:text-[#e2e8f0] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#3b82f6] cursor-pointer"
            >
              {theme === "dark" ? <Sun className="h-3.5 w-3.5" aria-hidden="true" /> : <Moon className="h-3.5 w-3.5" aria-hidden="true" />}
            </button>

            {/* Real Account Menu wired to GET /api/v1/me */}
            <div ref={accountRef} className="relative">
              <button
                type="button"
                onClick={() => setAccountOpen((v) => !v)}
                aria-haspopup="menu"
                aria-expanded={accountOpen}
                aria-label={`Account menu for ${displayName}`}
                className="flex h-8 w-8 items-center justify-center rounded-full border border-[#2c3b5e] bg-[#141c30] text-[11px] font-semibold text-[#93c5fd] hover:border-[#3b82f6] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#3b82f6] cursor-pointer"
              >
                {initialsOf(displayName)}
              </button>
              {accountOpen && (
                <div
                  role="menu"
                  className="absolute right-0 mt-2 w-64 rounded-xl border border-[#2c3b5e] bg-[#0d1322] p-3 shadow-2xl space-y-3 text-xs z-50"
                >
                  <div className="space-y-1">
                    <div className="flex items-center gap-2 font-semibold text-[#f1f5f9]">
                      <UserCheck className="h-3.5 w-3.5 text-[#34d399]" aria-hidden="true" />
                      <span className="truncate">{displayName}</span>
                    </div>
                    {currentUser?.email && (
                      <p className="text-[11px] text-[#64748b] truncate">{currentUser.email}</p>
                    )}
                    <div className="flex flex-wrap gap-1 pt-1">
                      <Pill tone="blue">{roleLabel}</Pill>
                      {currentUser?.tenant_id && (
                        <Pill tone="slate">{currentUser.tenant_id}</Pill>
                      )}
                    </div>
                  </div>
                  <div className="border-t border-[#1e2942] pt-2 space-y-1">
                    <button
                      type="button"
                      role="menuitem"
                      onClick={async () => {
                        setAccountOpen(false);
                        await refreshBackend();
                        pushToast("Refreshed workspace status", "info");
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[#cbd5e1] hover:bg-[#172544] cursor-pointer"
                    >
                      <ShieldCheck className="h-3.5 w-3.5 text-[#60a5fa]" aria-hidden="true" />
                      Check API Health
                    </button>
                    <Link
                      href="/settings"
                      role="menuitem"
                      onClick={() => setAccountOpen(false)}
                      className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[#cbd5e1] hover:bg-[#172544]"
                    >
                      <Settings className="h-3.5 w-3.5 text-[#94a3b8]" aria-hidden="true" />
                      System Settings
                    </Link>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={async () => {
                        setAccountOpen(false);
                        await resetSession();
                        pushToast("Session refreshed", "success");
                      }}
                      className="flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left text-[#cbd5e1] hover:bg-[#172544] cursor-pointer"
                    >
                      <LogOut className="h-3.5 w-3.5 text-[#fbbf24]" aria-hidden="true" />
                      Refresh Session Token
                    </button>
                  </div>
                </div>
              )}
            </div>
          </div>
        </header>

        {/* Central Canvas + Contextual Panel */}
        <div className="flex min-w-0 flex-1">
          <main id="main-content" tabIndex={-1} className="min-w-0 flex-1 px-4 py-6 sm:px-6 lg:px-8 max-w-[1600px] focus:outline-none">
            {children}
          </main>

          {intel && (
            <aside
              aria-label="Details panel"
              className="hidden xl:block w-[368px] shrink-0 border-l border-[#1e2942] bg-[#0b1120] sticky top-14 h-[calc(100vh-3.5rem)]"
            >
              <IntelDrawerContent />
            </aside>
          )}
        </div>
      </div>

      {/* Overlay drawer for smaller screens when intel panel is active */}
      {intel && (
        <div className="fixed inset-0 z-50 flex justify-end xl:hidden">
          <div className="fixed inset-0 bg-black/65" aria-hidden="true" onClick={() => openIntel(null)} />
          <aside
            ref={intelDrawerRef}
            role="dialog"
            aria-modal="true"
            aria-label="Details panel"
            className="relative z-10 h-full w-full max-w-[380px] border-l border-[#1e2942] bg-[#0b1120] shadow-2xl"
          >
            <IntelDrawerContent />
          </aside>
        </div>
      )}

      {/* Command Palette (⌘K) with live findings search */}
      {commandOpen && (
        <div className="fixed inset-0 z-50 flex items-start justify-center pt-20 px-4">
          <div className="fixed inset-0 bg-black/70 backdrop-blur-sm" aria-hidden="true" onClick={() => setCommandOpen(false)} />
          <div
            ref={commandPaletteRef}
            role="dialog"
            aria-modal="true"
            aria-label="Command palette"
            className="relative z-10 w-full max-w-xl overflow-hidden rounded-xl border border-[#2c3b5e] bg-[#0d1322] shadow-2xl"
          >
            <div className="flex items-center gap-2.5 border-b border-[#1e2942] px-4 py-3">
              <Search className="h-4 w-4 text-[#64748b]" aria-hidden="true" />
              <input
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={`Jump to screen, product, or finding in ${selectedProductCode}…`}
                className="w-full bg-transparent text-sm text-[#f1f5f9] placeholder:text-[#64748b] focus:outline-none"
              />
              <kbd className="rounded border border-[#2c3b5e] px-1.5 py-0.5 text-[10px] font-mono text-[#64748b]">ESC</kbd>
            </div>
            <div className="max-h-80 overflow-y-auto p-2 space-y-2">
              {query.trim() === "" && (
                <div>
                  <p className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-[#475569]">
                    Quick Actions
                  </p>
                  {[
                    {
                      label: "Quick Setup Wizard",
                      hint: "Guided 3 steps",
                      action: () => {
                        setOnboardingOpen(true);
                        setCommandOpen(false);
                        setQuery("");
                      },
                    },
                    {
                      label: `Configure Sources for ${selectedProductCode}`,
                      hint: "Spaces & Repos",
                      href: `/products/${encodeURIComponent(selectedProductCode)}/sources`,
                    },
                    {
                      label: "Start Research Run",
                      hint: "Workspace",
                      href: "/workspace",
                    },
                    {
                      label: `Open ${selectedProductCode} Dossier`,
                      hint: "Document Studio",
                      href: latestDossierId ? `/studio/${latestDossierId}` : "/studio/latest",
                    },
                    {
                      label: "Configure AI Models",
                      hint: "8 providers",
                      href: "/models",
                    },
                  ].map((qa) => (
                    <button
                      key={qa.label}
                      type="button"
                      onClick={() => {
                        if ("action" in qa && qa.action) {
                          qa.action();
                        } else if ("href" in qa && qa.href) {
                          router.push(qa.href);
                          setCommandOpen(false);
                          setQuery("");
                        }
                      }}
                      className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs text-[#e2e8f0] hover:bg-[#172544] cursor-pointer"
                    >
                      <Zap className="h-3.5 w-3.5 text-[#a78bfa]" aria-hidden="true" />
                      <span className="flex-1 text-left font-medium">{qa.label}</span>
                      <span className="text-[10px] text-[#64748b]">{qa.hint}</span>
                    </button>
                  ))}
                </div>
              )}
              <div>
                <p className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-[#475569]">Screens</p>
                {filteredRoutes.map((item) => (
                  <button
                    key={`${item.group}-${item.label}`}
                    type="button"
                    onClick={() => {
                      router.push(item.href);
                      setCommandOpen(false);
                      setQuery("");
                    }}
                    className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs text-[#cbd5e1] hover:bg-[#172544] hover:text-white cursor-pointer"
                  >
                    {item.icon}
                    <span className="flex-1 text-left">{item.label}</span>
                    <span className="text-[10px] text-[#64748b]">{item.group}</span>
                  </button>
                ))}
              </div>
              {matchingFindings.length > 0 && (
                <div>
                  <p className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-[#475569]">
                    Findings in {selectedProductCode}
                  </p>
                  {matchingFindings.map((f) => (
                    <button
                      key={f.id}
                      type="button"
                      onClick={() => {
                        router.push(`/evidence?q=${encodeURIComponent(f.code)}`);
                        setCommandOpen(false);
                        setQuery("");
                      }}
                      className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs text-[#cbd5e1] hover:bg-[#172544] text-left cursor-pointer"
                    >
                      <span className="font-mono text-[#60a5fa] shrink-0">{f.code}</span>
                      <span className="truncate flex-1">{f.claim}</span>
                    </button>
                  ))}
                </div>
              )}
              {query.trim() === "" && (
                <div>
                  <p className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-[#475569]">
                    Switch Product
                  </p>
                  {productOptions.map((p) => (
                    <button
                      key={p.code}
                      type="button"
                      onClick={() => {
                        setSelectedProductCode(p.code);
                        pushToast(`Scoped workspace to ${p.code}`, "info");
                        setCommandOpen(false);
                      }}
                      className="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-xs text-[#cbd5e1] hover:bg-[#172544] cursor-pointer"
                    >
                      <span className="font-mono text-[#a78bfa]">{p.code}</span>
                      <span className="flex-1 text-left truncate">{p.name}</span>
                      {p.code === selectedProductCode && (
                        <span className="text-[10px] text-[#34d399]">active</span>
                      )}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Quick Setup Wizard */}
      <OnboardingWizard />

      {/* Toasts */}
      <div
        role="status"
        aria-live="polite"
        aria-atomic="true"
        className="fixed bottom-4 right-4 z-50 flex flex-col gap-2 pointer-events-none"
      >
        {toasts.map((t) => (
          <div
            key={t.id}
            role={t.tone === "error" ? "alert" : "status"}
            className={cn(
              "rounded-lg border px-3.5 py-2.5 text-xs font-medium shadow-xl backdrop-blur-md",
              t.tone === "success" && "border-[#10b981]/40 bg-[#0d241c]/95 text-[#a7f3d0]",
              t.tone === "warning" && "border-[#f59e0b]/40 bg-[#261b0a]/95 text-[#fde68a]",
              t.tone === "error" && "border-[#ef4444]/40 bg-[#270e12]/95 text-[#fecaca]",
              t.tone === "info" && "border-[#3b82f6]/40 bg-[#0e1b33]/95 text-[#bfdbfe]"
            )}
          >
            {t.title}
          </div>
        ))}
      </div>
    </div>
  );
}
