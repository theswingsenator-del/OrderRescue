"use client";

import { useEffect, useState } from "react";
import { api, Metrics } from "../lib/api";
import { useWakingLabel } from "../lib/useWakingLabel";

function StatCard({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div
      className="rounded-lg border p-5 flex flex-col"
      style={{ background: "var(--card)", borderColor: "var(--border)" }}
    >
      <span className="text-xs font-semibold uppercase tracking-wider" style={{ color: "var(--muted)" }}>
        {label}
      </span>
      <span className="text-3xl font-bold mt-1">{value}</span>
      {sub && <span className="text-xs mt-1" style={{ color: "var(--muted)" }}>{sub}</span>}
    </div>
  );
}

export default function MetricsPage() {
  const [metrics, setMetrics] = useState<Metrics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const waitingLabel = useWakingLabel(loading);

  useEffect(() => {
    api
      .metrics()
      .then(setMetrics)
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <div className="text-center py-16" style={{ color: "var(--muted)" }}>{waitingLabel}</div>;
  if (error) return <div className="p-4 rounded-lg" style={{ background: "var(--danger-light)", color: "var(--danger)" }}>{error}</div>;
  if (!metrics) return null;

  return (
    <div className="max-w-5xl mx-auto">
      <h1 className="text-2xl font-bold mb-6">Metrics</h1>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 mb-8">
        <StatCard label="Open Incidents" value={String(metrics.open_incidents)} />
        <StatCard label="Resolved" value={String(metrics.resolved_incidents)} />
        <StatCard label="Total Runs" value={String(metrics.total_runs)} />
        <StatCard label="Total Cost" value={`$${metrics.total_cost_usd.toFixed(2)}`} />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <StatCard
          label="Guard Rejection Rate"
          value={`${metrics.guard_rejection_rate.toFixed(1)}%`}
          sub="Percentage of runs where guard blocked the action"
        />
        <StatCard
          label="Approval Rate"
          value={`${metrics.approval_rate.toFixed(1)}%`}
          sub={`${metrics.total_approvals} total approvals`}
        />
        <StatCard
          label="Edits Before Approval"
          value={String(metrics.edits_before_approval)}
          sub="Times a human edited the draft before approving"
        />
        <StatCard
          label="Cost per Resolved"
          value={`$${metrics.cost_per_resolved.toFixed(4)}`}
          sub="Average LLM cost to resolve one incident"
        />
      </div>
    </div>
  );
}
