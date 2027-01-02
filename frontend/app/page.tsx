"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, Incident } from "./lib/api";
import { useWakingLabel } from "./lib/useWakingLabel";

const STATUS_COLOR: Record<string, { bg: string; fg: string }> = {
  open: { bg: "var(--danger-light)", fg: "var(--danger)" },
  investigating: { bg: "var(--warning-light)", fg: "var(--warning)" },
  awaiting_approval: { bg: "var(--accent-light)", fg: "var(--accent)" },
  resolved: { bg: "var(--success-light)", fg: "var(--success)" },
  dismissed: { bg: "var(--border)", fg: "var(--muted)" },
};

const TYPE_LABEL: Record<string, string> = {
  stuck_order: "Stuck Order",
  payment_failed: "Payment Failed",
  delivery_problem: "Delivery Problem",
  customer_inquiry: "Customer Inquiry",
  duplicate_charge: "Duplicate Charge",
};

export function Badge({ status }: { status: string }) {
  const c = STATUS_COLOR[status] ?? { bg: "var(--border)", fg: "var(--muted)" };
  return (
    <span
      className="px-2 py-0.5 rounded-full text-xs font-medium inline-block"
      style={{ background: c.bg, color: c.fg }}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
}

export function ago(iso: string) {
  const ms = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(ms / 60000);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

export default function IncidentsPage() {
  const [incidents, setIncidents] = useState<Incident[]>([]);
  const [filter, setFilter] = useState<string>("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const waitingLabel = useWakingLabel(loading);

  useEffect(() => {
    setLoading(true);
    api
      .incidents(filter === "all" ? undefined : filter)
      .then(setIncidents)
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  }, [filter]);

  return (
    <div className="max-w-5xl mx-auto">
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">Live Incidents</h1>
        <div className="flex gap-2 flex-wrap">
          {["all", "open", "investigating", "awaiting_approval", "resolved"].map((f) => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className="px-3 py-1 rounded-full text-xs font-medium transition-colors cursor-pointer"
              style={{
                background: filter === f ? "var(--accent)" : "var(--border)",
                color: filter === f ? "#fff" : "var(--muted)",
              }}
            >
              {f === "all" ? "All" : f.replace(/_/g, " ")}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-lg mb-4" style={{ background: "var(--danger-light)", color: "var(--danger)" }}>
          {error}
        </div>
      )}

      {loading ? (
        <div className="text-center py-16" style={{ color: "var(--muted)" }}>{waitingLabel}</div>
      ) : incidents.length === 0 ? (
        <div className="text-center py-16" style={{ color: "var(--muted)" }}>No incidents found</div>
      ) : (
        <div className="flex flex-col gap-3">
          {incidents.map((inc) => (
            <Link
              key={inc.id}
              href={`/incidents/${inc.id}`}
              className="flex items-center justify-between p-4 rounded-lg border transition-colors hover:border-[var(--accent)]"
              style={{ background: "var(--card)", borderColor: "var(--border)" }}
            >
              <div className="flex items-center gap-4 min-w-0">
                <Badge status={inc.status} />
                <div className="min-w-0">
                  <span className="font-medium">{TYPE_LABEL[inc.incident_type] ?? inc.incident_type}</span>
                  <p className="text-sm mt-0.5 truncate" style={{ color: "var(--muted)" }}>
                    {inc.summary}
                  </p>
                </div>
              </div>
              <span className="text-xs whitespace-nowrap ml-4" style={{ color: "var(--muted)" }}>
                {ago(inc.created_at)}
              </span>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
