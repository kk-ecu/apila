"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { Cpu, RotateCcw, Save, ShieldCheck } from "lucide-react";
import { Button, Card, ConfirmDialog, ErrorState, PageHeader, Pill } from "@/components/ui/primitives";
import { QUALITY_DIMENSIONS } from "@/lib/mock-data/apila-data";
import { useIntel } from "@/components/shell/intel-context";
import {
  fetchGovernancePolicies,
  fetchQualityProfiles,
  QualityProfile,
  updateGovernancePolicies,
  updateQualityProfile,
} from "@/lib/api-client";

export default function SystemSettingsPage() {
  const { pushToast, backendState, authReady } = useIntel();
  const [profile, setProfile] = useState<QualityProfile | null>(null);
  const [weights, setWeights] = useState<Record<string, number>>(
    Object.fromEntries(QUALITY_DIMENSIONS.map((d) => [d.key, d.weight]))
  );
  const [thresholds, setThresholds] = useState<Record<string, number>>(
    Object.fromEntries(QUALITY_DIMENSIONS.map((d) => [d.key, 80]))
  );
  const [saving, setSaving] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [confirmReset, setConfirmReset] = useState(false);

  // DB-persisted governance & EscalationPolicy settings (closes final /settings gap)
  const [retentionDays, setRetentionDays] = useState(365);
  const [maxRework, setMaxRework] = useState(2);
  const [blockOnAclFail, setBlockOnAclFail] = useState(true);
  const [isolateUntrusted, setIsolateUntrusted] = useState(true);
  const [escConflicts, setEscConflicts] = useState(2);
  const [escGaps, setEscGaps] = useState(2);
  const [escCoverage, setEscCoverage] = useState(75);
  const [govSynced, setGovSynced] = useState(false);

  const loadAll = async () => {
    setErrorMsg(null);
    try {
      const [profiles, gov] = await Promise.all([
        fetchQualityProfiles(),
        fetchGovernancePolicies(),
      ]);
      const target = profiles.find((p) => p.name === "default") ?? profiles[0];
      if (target) {
        setProfile(target);
        setWeights(
          Object.fromEntries(
            Object.entries(target.dimensions).map(([k, v]) => [k, v.weight])
          )
        );
        setThresholds(
          Object.fromEntries(
            Object.entries(target.dimensions).map(([k, v]) => [k, v.threshold])
          )
        );
      }
      setRetentionDays(gov.retention_days);
      setMaxRework(gov.max_rework_loops);
      setBlockOnAclFail(gov.fail_closed_acl);
      setIsolateUntrusted(gov.isolate_untrusted_data);
      setEscConflicts(gov.escalate_on_conflicts);
      setEscGaps(gov.escalate_on_gaps);
      setEscCoverage(gov.escalate_below_coverage_pct);
      setGovSynced(true);
    } catch (err) {
      setGovSynced(false);
      setErrorMsg(err instanceof Error ? err.message : "Failed to load governance policies.");
    }
  };

  useEffect(() => {
    if (backendState !== "live" || !authReady) return;
    const id = window.setTimeout(() => { void loadAll(); }, 0);
    return () => window.clearTimeout(id);
  }, [backendState, authReady]);

  const total = Object.values(weights).reduce((a, b) => a + b, 0);

  const handleSave = async () => {
    if (total !== 100) return;
    if (backendState !== "live" || !profile) {
      pushToast("Settings validated locally (demo mode)", "info");
      return;
    }
    setSaving(true);
    try {
      const dimensions = Object.fromEntries(
        Object.entries(profile.dimensions).map(([k, meta]) => [
          k,
          {
            label: meta.label,
            weight: weights[k] ?? meta.weight,
            threshold: thresholds[k] ?? meta.threshold,
          },
        ])
      );
      const [updatedProfile] = await Promise.all([
        updateQualityProfile(profile.name, {
          description: profile.description,
          dimensions,
          mandatory_gates: profile.mandatory_gates,
        }),
        updateGovernancePolicies({
          retention_days: retentionDays,
          max_rework_loops: maxRework,
          fail_closed_acl: blockOnAclFail,
          isolate_untrusted_data: isolateUntrusted,
          escalate_on_conflicts: escConflicts,
          escalate_on_gaps: escGaps,
          escalate_below_coverage_pct: escCoverage,
          parallel_stage_steps: false,
        }),
      ]);
      setProfile(updatedProfile);
      setGovSynced(true);
      pushToast("Quality profile & governance policies saved to PostgreSQL", "success");
    } catch (err) {
      pushToast(`Save failed: ${(err as Error).message}`, "error");
    } finally {
      setSaving(false);
    }
  };

  const rows = profile
    ? Object.entries(profile.dimensions).map(([key, meta]) => ({
        key,
        label: meta.label,
      }))
    : QUALITY_DIMENSIONS.map((d) => ({ key: d.key, label: d.label }));

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Platform Governance · 100% PostgreSQL Persisted"
        title="System Settings"
        description="Configure DB-persisted quality-profile weights and thresholds, retention windows, rework caps, security policies, and Hybrid EscalationPolicy thresholds. Weights must total exactly 100%."
        actions={
          <>
            <Link href="/models">
              <Button variant="secondary">
                <Cpu className="h-3.5 w-3.5" /> Models & Providers
              </Button>
            </Link>
            <Button
              variant="outline"
              onClick={() => setConfirmReset(true)}
              disabled={backendState !== "live"}
            >
              <RotateCcw className="h-3.5 w-3.5" /> Reset
            </Button>
            <Button disabled={total !== 100 || saving} onClick={() => void handleSave()}>
              <Save className="h-3.5 w-3.5" /> {saving ? "Saving…" : "Save All Settings"}
            </Button>
          </>
        }
      />

      {errorMsg && (
        <ErrorState
          title="Could not load settings from PostgreSQL"
          message={errorMsg}
          onRetry={() => void loadAll()}
        />
      )}

      <ConfirmDialog
        open={confirmReset}
        title="Discard unsaved settings changes?"
        description="This will reload the last saved quality weights and governance policies from PostgreSQL, overwriting any unsaved edits on this page."
        confirmLabel="Reset Changes"
        danger
        onCancel={() => setConfirmReset(false)}
        onConfirm={() => {
          setConfirmReset(false);
          void loadAll();
          pushToast("Reloaded saved settings from PostgreSQL", "info");
        }}
      />

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
        <Card className="space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-[#f1f5f9]">
                Quality Dimension Weights ({profile?.name ?? "default"})
              </h2>
              <p className="text-[11px] text-[#64748b]">
                {profile
                  ? "Synced with PostgreSQL quality_profiles table"
                  : "Local preview defaults"}
              </p>
            </div>
            <Pill tone={total === 100 ? "emerald" : "red"}>Total: {total}%</Pill>
          </div>
          <div className="space-y-2.5">
            {rows.map((d) => (
              <div
                key={d.key}
                className="flex items-center justify-between gap-3 rounded-lg border border-[#1a243b] bg-[#0a0f1c] px-3 py-2"
              >
                <label className="text-xs text-[#cbd5e1] flex-1">{d.label}</label>
                <div className="flex items-center gap-3 text-[11px]">
                  <div className="flex items-center gap-1.5">
                    <span className="text-[#64748b]">Weight</span>
                    <input
                      type="number"
                      min={0}
                      max={50}
                      value={weights[d.key] ?? 0}
                      onChange={(e) =>
                        setWeights((prev) => ({
                          ...prev,
                          [d.key]: Number(e.target.value) || 0,
                        }))
                      }
                      className="w-16 rounded-lg border border-[#2c3b5e] bg-[#10182b] px-2 py-1 text-right font-mono text-xs text-[#f1f5f9] focus:border-[#3b82f6] focus:outline-none"
                    />
                    <span className="text-[#64748b]">%</span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <span className="text-[#64748b]">Min</span>
                    <input
                      type="number"
                      min={0}
                      max={100}
                      value={thresholds[d.key] ?? 80}
                      onChange={(e) =>
                        setThresholds((prev) => ({
                          ...prev,
                          [d.key]: Number(e.target.value) || 0,
                        }))
                      }
                      className="w-16 rounded-lg border border-[#2c3b5e] bg-[#10182b] px-2 py-1 text-right font-mono text-xs text-[#93c5fd] focus:border-[#3b82f6] focus:outline-none"
                    />
                  </div>
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card className="space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-[#34d399]" />
              <h2 className="text-sm font-semibold text-[#f1f5f9]">
                Governance & Escalation Policies
              </h2>
            </div>
            <Pill tone={govSynced ? "emerald" : "slate"}>
              {govSynced ? "Live DB" : "Preview"}
            </Pill>
          </div>

          <div className="space-y-2.5 text-xs">
            <div className="flex items-center justify-between gap-3 rounded-lg border border-[#1a243b] bg-[#0a0f1c] p-3">
              <div>
                <div className="font-medium text-[#f1f5f9]">Audit & Snapshot Retention (days)</div>
                <div className="text-[#64748b]">Immutable raw snapshots & hash-chained audit logs</div>
              </div>
              <input
                type="number"
                value={retentionDays}
                onChange={(e) => setRetentionDays(Number(e.target.value) || 30)}
                className="w-24 rounded-lg border border-[#2c3b5e] bg-[#10182b] px-2.5 py-1.5 text-right font-mono text-[#f1f5f9]"
              />
            </div>

            <div className="flex items-center justify-between gap-3 rounded-lg border border-[#1a243b] bg-[#0a0f1c] p-3">
              <div>
                <div className="font-medium text-[#f1f5f9]">Max Rework Loops per Run</div>
                <div className="text-[#64748b]">Prevents runaway token spend on stubborn gates</div>
              </div>
              <input
                type="number"
                min={0}
                max={10}
                value={maxRework}
                onChange={(e) => setMaxRework(Number(e.target.value) || 0)}
                className="w-24 rounded-lg border border-[#2c3b5e] bg-[#10182b] px-2.5 py-1.5 text-right font-mono text-[#f1f5f9]"
              />
            </div>

            <div className="rounded-lg border border-[#7c3aed]/30 bg-[#141028] p-3 space-y-2">
              <div className="font-medium text-[#ddd6fe]">
                Hybrid EscalationPolicy Thresholds
              </div>
              <div className="grid grid-cols-3 gap-2">
                <label className="space-y-1">
                  <span className="text-[10px] text-[#94a3b8]">Conflicts ≥</span>
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={escConflicts}
                    onChange={(e) => setEscConflicts(Number(e.target.value) || 1)}
                    className="w-full rounded-lg border border-[#2c3b5e] bg-[#0d1322] px-2 py-1 text-right font-mono text-[#f1f5f9]"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-[10px] text-[#94a3b8]">Gaps ≥</span>
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={escGaps}
                    onChange={(e) => setEscGaps(Number(e.target.value) || 1)}
                    className="w-full rounded-lg border border-[#2c3b5e] bg-[#0d1322] px-2 py-1 text-right font-mono text-[#f1f5f9]"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-[10px] text-[#94a3b8]">Coverage &lt; %</span>
                  <input
                    type="number"
                    min={0}
                    max={100}
                    value={escCoverage}
                    onChange={(e) => setEscCoverage(Number(e.target.value) || 0)}
                    className="w-full rounded-lg border border-[#2c3b5e] bg-[#0d1322] px-2 py-1 text-right font-mono text-[#f1f5f9]"
                  />
                </label>
              </div>
            </div>

            <label className="flex items-center justify-between gap-3 rounded-lg border border-[#1a243b] bg-[#0a0f1c] p-3 cursor-pointer">
              <div>
                <div className="font-medium text-[#f1f5f9]">Fail Closed on Restricted ACL Error</div>
                <div className="text-[#64748b]">Never ingest or quote docs returning 403 Forbidden</div>
              </div>
              <input
                type="checkbox"
                checked={blockOnAclFail}
                onChange={(e) => setBlockOnAclFail(e.target.checked)}
                className="h-4 w-4 accent-[#3b82f6]"
              />
            </label>

            <label className="flex items-center justify-between gap-3 rounded-lg border border-[#1a243b] bg-[#0a0f1c] p-3 cursor-pointer">
              <div>
                <div className="font-medium text-[#f1f5f9]">Prompt-Injection Delimiter Isolation</div>
                <div className="text-[#64748b]">Wrap all source text in untrusted data blocks</div>
              </div>
              <input
                type="checkbox"
                checked={isolateUntrusted}
                onChange={(e) => setIsolateUntrusted(e.target.checked)}
                className="h-4 w-4 accent-[#3b82f6]"
              />
            </label>

            {profile && profile.mandatory_gates.length > 0 && (
              <div className="rounded-lg border border-[#1e2942] bg-[#090f1d] p-3 space-y-2">
                <div className="text-[11px] font-semibold text-[#cbd5e1]">
                  Mandatory Quality Gates ({profile.mandatory_gates.length})
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {profile.mandatory_gates.map((g) => (
                    <Pill key={g.key} tone={g.is_critical ? "red" : "blue"}>
                      {g.label}
                    </Pill>
                  ))}
                </div>
              </div>
            )}
          </div>
        </Card>
      </div>
    </div>
  );
}
