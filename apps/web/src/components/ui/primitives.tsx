"use client";

import React, { useEffect, useRef } from "react";
import Link from "next/link";
import { cn } from "@/lib/utils";
import {
  AuthorityClass,
  EvidenceStatus,
  RunStatus,
  Severity,
  SourceType,
} from "@/types/apila";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Clock,
  FileCode2,
  FileSpreadsheet,
  FileText,
  GitBranch,
  PauseCircle,
  PlayCircle,
  ShieldAlert,
  Sparkles,
  XCircle,
} from "lucide-react";

export function Card({
  className,
  interactive = false,
  children,
}: {
  className?: string;
  interactive?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div
      className={cn(
        "apila-card rounded-xl p-5",
        interactive && "apila-card-interactive",
        className
      )}
    >
      {children}
    </div>
  );
}

export function PageHeader({
  title,
  description,
  eyebrow,
  actions,
}: {
  title: string;
  description: string;
  eyebrow?: string;
  actions?: React.ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        {eyebrow && (
          <p className="mb-1 text-[11px] font-medium uppercase tracking-[0.14em] text-[#60a5fa]">
            {eyebrow}
          </p>
        )}
        <h1 className="text-2xl font-semibold tracking-[-0.02em] text-[#f1f5f9]">
          {title}
        </h1>
        <p className="mt-1 max-w-3xl text-sm text-[#94a3b8]">{description}</p>
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
    </div>
  );
}

export function MetricCard({
  label,
  value,
  sublabel,
  tone = "default",
  icon,
}: {
  label: string;
  value: string | number;
  sublabel?: string;
  tone?: "default" | "blue" | "violet" | "emerald" | "amber" | "red";
  icon?: React.ReactNode;
}) {
  const toneText: Record<string, string> = {
    default: "text-[#f1f5f9]",
    blue: "text-[#60a5fa]",
    violet: "text-[#a78bfa]",
    emerald: "text-[#34d399]",
    amber: "text-[#fbbf24]",
    red: "text-[#f87171]",
  };
  return (
    <Card className="p-4">
      <div className="flex items-start justify-between gap-2">
        <span className="text-xs font-medium text-[#94a3b8]">{label}</span>
        {icon && <span className="text-[#64748b]">{icon}</span>}
      </div>
      <div className={cn("mt-2 text-2xl font-semibold tracking-[-0.02em] tabular-nums", toneText[tone])}>
        {value}
      </div>
      {sublabel && <p className="mt-1 text-xs text-[#64748b]">{sublabel}</p>}
    </Card>
  );
}

export function Button({
  className,
  variant = "primary",
  size = "md",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger" | "outline";
  size?: "sm" | "md";
}) {
  const styles = {
    primary:
      "bg-[#2563eb] text-white hover:bg-[#3b82f6] border border-[#3b82f6]/60 shadow-sm",
    secondary:
      "bg-[#141c30] text-[#e2e8f0] hover:bg-[#1e2942] border border-[#2c3b5e]",
    outline:
      "bg-transparent text-[#cbd5e1] hover:bg-[#141c30] border border-[#25324f]",
    ghost: "bg-transparent text-[#94a3b8] hover:text-[#f1f5f9] hover:bg-[#141c30] border border-transparent",
    danger:
      "bg-[#ef4444]/15 text-[#fca5a5] hover:bg-[#ef4444]/25 border border-[#ef4444]/40",
  };
  const sizes = {
    sm: "px-2.5 py-1.5 text-xs rounded-lg gap-1.5",
    md: "px-3.5 py-2 text-xs font-medium rounded-lg gap-2",
  };
  return (
    <button
      className={cn(
        "inline-flex items-center justify-center whitespace-nowrap transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-[#3b82f6] disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer",
        styles[variant],
        sizes[size],
        className
      )}
      {...props}
    />
  );
}

export function Pill({
  children,
  tone = "slate",
  className,
}: {
  children: React.ReactNode;
  tone?: "slate" | "blue" | "violet" | "emerald" | "amber" | "red" | "indigo";
  className?: string;
}) {
  const tones = {
    slate: "bg-[#1e293b]/80 text-[#cbd5e1] border-[#334155]/80",
    blue: "bg-[#3b82f6]/12 text-[#93c5fd] border-[#3b82f6]/30",
    violet: "bg-[#7c3aed]/15 text-[#c4b5fd] border-[#7c3aed]/35",
    emerald: "bg-[#10b981]/12 text-[#6ee7b7] border-[#10b981]/30",
    amber: "bg-[#f59e0b]/12 text-[#fcd34d] border-[#f59e0b]/35",
    red: "bg-[#ef4444]/12 text-[#fca5a5] border-[#ef4444]/35",
    indigo: "bg-[#6366f1]/15 text-[#a5b4fc] border-[#6366f1]/35",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap",
        tones[tone],
        className
      )}
    >
      {children}
    </span>
  );
}

export function SeverityPill({ severity }: { severity: Severity }) {
  const map: Record<Severity, { tone: "red" | "amber" | "blue" | "slate"; label: string }> = {
    critical: { tone: "red", label: "Critical" },
    high: { tone: "amber", label: "High" },
    medium: { tone: "blue", label: "Medium" },
    low: { tone: "slate", label: "Low" },
  };
  const cfg = map[severity];
  return (
    <Pill tone={cfg.tone}>
      {severity === "critical" ? <ShieldAlert className="h-3 w-3" /> : <AlertTriangle className="h-3 w-3" />}
      {cfg.label}
    </Pill>
  );
}

export function EvidenceStatusPill({ status }: { status: EvidenceStatus }) {
  const cfg: Record<
    EvidenceStatus,
    { tone: "emerald" | "amber" | "red" | "indigo" | "violet" | "slate"; label: string; icon: React.ReactNode }
  > = {
    verified: { tone: "emerald", label: "Verified", icon: <CheckCircle2 className="h-3 w-3" /> },
    partially_verified: { tone: "amber", label: "Partially verified", icon: <Clock className="h-3 w-3" /> },
    inferred: { tone: "violet", label: "Inference", icon: <Sparkles className="h-3 w-3" /> },
    historical: { tone: "indigo", label: "Historical", icon: <GitBranch className="h-3 w-3" /> },
    conflicting: { tone: "red", label: "Conflicting", icon: <AlertTriangle className="h-3 w-3" /> },
    unsupported: { tone: "red", label: "Unsupported", icon: <XCircle className="h-3 w-3" /> },
    needs_human_validation: { tone: "amber", label: "Needs validation", icon: <Clock className="h-3 w-3" /> },
  };
  const item = cfg[status];
  return (
    <Pill tone={item.tone}>
      {item.icon}
      {item.label}
    </Pill>
  );
}

export function AuthorityPill({ authority }: { authority: AuthorityClass }) {
  const cfg: Record<AuthorityClass, { tone: "emerald" | "amber" | "red" | "indigo" | "blue" | "slate"; label: string }> = {
    current_approved: { tone: "emerald", label: "Current Approved" },
    implemented_undocumented: { tone: "amber", label: "Undocumented Impl" },
    proposed_change: { tone: "blue", label: "Proposed Change" },
    historical: { tone: "indigo", label: "Historical" },
    unresolved_contradiction: { tone: "red", label: "Contradiction" },
    unresolved: { tone: "slate", label: "Unresolved" },
  };
  return <Pill tone={cfg[authority].tone}>{cfg[authority].label}</Pill>;
}

export function RunStatusPill({ status }: { status: RunStatus }) {
  const cfg: Record<
    RunStatus,
    { tone: "blue" | "emerald" | "amber" | "red" | "slate" | "violet"; label: string; icon: React.ReactNode }
  > = {
    pending: { tone: "slate", label: "Pending", icon: <Clock className="h-3 w-3" /> },
    running: { tone: "blue", label: "Running", icon: <PlayCircle className="h-3 w-3" /> },
    paused: { tone: "amber", label: "Paused", icon: <PauseCircle className="h-3 w-3" /> },
    awaiting_approval: { tone: "violet", label: "Awaiting Approval", icon: <ShieldAlert className="h-3 w-3" /> },
    completed: { tone: "emerald", label: "Completed", icon: <CheckCircle2 className="h-3 w-3" /> },
    completed_with_warnings: { tone: "amber", label: "Completed w/ Warnings", icon: <AlertTriangle className="h-3 w-3" /> },
    failed: { tone: "red", label: "Failed", icon: <XCircle className="h-3 w-3" /> },
    cancelled: { tone: "slate", label: "Cancelled", icon: <XCircle className="h-3 w-3" /> },
  };
  const item = cfg[status];
  return (
    <Pill tone={item.tone}>
      {item.icon}
      {item.label}
    </Pill>
  );
}

export function SourceBadge({ type }: { type: SourceType }) {
  const map: Record<SourceType, { label: string; icon: React.ReactNode; tone: "blue" | "indigo" | "emerald" | "slate" | "violet" }> = {
    confluence: { label: "Confluence", icon: <BookOpen className="h-3 w-3" />, tone: "blue" },
    jira: { label: "Jira", icon: <GitBranch className="h-3 w-3" />, tone: "indigo" },
    sharepoint: { label: "SharePoint", icon: <FileSpreadsheet className="h-3 w-3" />, tone: "emerald" },
    github: { label: "GitHub", icon: <GitBranch className="h-3 w-3" />, tone: "slate" },
    upload: { label: "Upload", icon: <FileText className="h-3 w-3" />, tone: "slate" },
    api: { label: "OpenAPI", icon: <FileCode2 className="h-3 w-3" />, tone: "violet" },
  };
  const item = map[type];
  return (
    <Pill tone={item.tone}>
      {item.icon}
      {item.label}
    </Pill>
  );
}

export function ErrorState({
  title = "Unable to load live data",
  message,
  onRetry,
  className,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
  className?: string;
}) {
  return (
    <div
      role="alert"
      aria-live="assertive"
      className={cn(
        "rounded-xl border border-[#ef4444]/35 bg-[#ef4444]/10 p-5 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4",
        className
      )}
    >
      <div className="flex items-start gap-3">
        <ShieldAlert className="h-5 w-5 text-[#f87171] shrink-0 mt-0.5" aria-hidden="true" />
        <div>
          <p className="text-sm font-semibold text-[#f1f5f9]">{title}</p>
          <p className="mt-1 text-xs text-[#fca5a5]">{message}</p>
        </div>
      </div>
      {onRetry && (
        <Button size="sm" variant="secondary" onClick={onRetry} className="shrink-0">
          Retry
        </Button>
      )}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
  className,
}: {
  icon?: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "rounded-xl border border-dashed border-[#2c3b5e] bg-[#0a0f1c] px-6 py-10 text-center flex flex-col items-center gap-2.5",
        className
      )}
    >
      {icon && <div className="text-[#64748b]" aria-hidden="true">{icon}</div>}
      <p className="text-sm font-semibold text-[#f1f5f9]">{title}</p>
      <p className="max-w-md text-xs text-[#94a3b8]">{description}</p>
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function LoadingSkeleton({
  rows = 3,
  className,
  label = "Loading content",
}: {
  rows?: number;
  className?: string;
  label?: string;
}) {
  return (
    <div role="status" aria-busy="true" aria-label={label} className={cn("space-y-3", className)}>
      <span className="sr-only">{label}…</span>
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="h-16 w-full animate-pulse rounded-xl border border-[#1e2942] bg-[#0d1322]"
        />
      ))}
    </div>
  );
}

export function useFocusTrap<T extends HTMLElement>(active: boolean) {
  const containerRef = useRef<T | null>(null);

  useEffect(() => {
    if (!active) return;
    const prev = document.activeElement as HTMLElement | null;
    const root = containerRef.current;
    if (!root) return;

    const getFocusable = () =>
      Array.from(
        root.querySelectorAll<HTMLElement>(
          'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'
        )
      ).filter((el) => el.offsetParent !== null || el === document.activeElement);

    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Tab") return;
      const focusable = getFocusable();
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const current = document.activeElement as HTMLElement | null;
      if (e.shiftKey) {
        if (!current || current === first || !root.contains(current)) {
          e.preventDefault();
          last.focus();
        }
      } else {
        if (!current || current === last || !root.contains(current)) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      if (prev && typeof prev.focus === "function") {
        prev.focus();
      }
    };
  }, [active]);

  return containerRef;
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  danger = false,
  busy = false,
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const dialogRef = useFocusTrap<HTMLDivElement>(open);
  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      onKeyDown={(e) => {
        if (e.key === "Escape" && !busy) onCancel();
      }}
    >
      <div
        className="fixed inset-0 bg-black/65 backdrop-blur-xs"
        aria-hidden="true"
        onClick={() => !busy && onCancel()}
      />
      <div
        ref={dialogRef}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="apila-confirm-title"
        aria-describedby="apila-confirm-desc"
        className="relative z-10 w-full max-w-md rounded-xl border border-[#2c3b5e] bg-[#0d1322] p-5 shadow-2xl space-y-4"
      >
        <div className="flex items-start gap-3">
          {danger ? (
            <AlertTriangle className="h-5 w-5 text-[#f87171] shrink-0 mt-0.5" aria-hidden="true" />
          ) : (
            <ShieldAlert className="h-5 w-5 text-[#60a5fa] shrink-0 mt-0.5" aria-hidden="true" />
          )}
          <div className="min-w-0">
            <h2 id="apila-confirm-title" className="text-sm font-semibold text-[#f1f5f9]">
              {title}
            </h2>
            <p id="apila-confirm-desc" className="mt-1.5 text-xs leading-relaxed text-[#94a3b8]">
              {description}
            </p>
          </div>
        </div>
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="outline" size="sm" autoFocus disabled={busy} onClick={onCancel}>
            {cancelLabel}
          </Button>
          <Button
            variant={danger ? "danger" : "primary"}
            size="sm"
            disabled={busy}
            onClick={onConfirm}
          >
            {busy ? "Working…" : confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}

export function SubTabs({
  tabs,
  label = "Section views",
}: {
  tabs: { label: string; href: string; active: boolean; badge?: string | number }[];
  label?: string;
}) {
  return (
    <nav
      aria-label={label}
      className="inline-flex flex-wrap items-center gap-1 rounded-xl border border-[#1e2942] bg-[#0a0f1c] p-1"
    >
      {tabs.map((t) => (
        <Link
          key={t.href}
          href={t.href}
          aria-current={t.active ? "page" : undefined}
          className={cn(
            "inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap",
            t.active
              ? "bg-[#172544] text-[#93c5fd] border border-[#3b82f6]/35"
              : "text-[#94a3b8] border border-transparent hover:text-[#e2e8f0] hover:bg-[#11192d]"
          )}
        >
          <span>{t.label}</span>
          {t.badge !== undefined && t.badge !== "" && (
            <span className="rounded bg-[#1e2942] px-1.5 py-0.5 font-mono text-[10px] text-[#cbd5e1]">
              {t.badge}
            </span>
          )}
        </Link>
      ))}
    </nav>
  );
}
