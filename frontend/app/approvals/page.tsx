"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { api, Approval } from "../lib/api";
import { getAdminKey, setAdminKey } from "../lib/admin-key";
import { useWakingLabel } from "../lib/useWakingLabel";
import { Badge, ago } from "../page";

const ACTION_LABEL: Record<string, string> = {
  open_ticket: "Open Ticket",
  draft_customer_message: "Draft Message",
  flag_refund_for_review: "Flag Refund",
  retry_payment_link_draft: "Retry Payment Link",
};

export default function ApprovalsPage() {
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [filter, setFilter] = useState<string>("pending");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<string | null>(null);
  const waitingLabel = useWakingLabel(loading);
  const [editDraft, setEditDraft] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [adminKey, setKey] = useState("");

  const load = () => {
    setLoading(true);
    api
      .approvals(filter === "all" ? undefined : filter)
      .then(setApprovals)
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => { setKey(getAdminKey()); }, []);
  useEffect(() => { load(); }, [filter]);

  const review = async (id: string, status: string, edited?: string) => {
    setSubmitting(true);
    try {
      await api.reviewApproval(id, { status, edited_draft: edited }, adminKey);
      setEditing(null);
      load();
    } catch (e: unknown) {
      setError((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="max-w-4xl mx-auto">
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-bold">Approval Queue</h1>
        <div className="flex gap-2">
          {["pending", "approved", "edited", "rejected", "all"].map((f) => (
            <button
              key={f}
              onClick={() => setFilter(f)}
              className="px-3 py-1 rounded-full text-xs font-medium transition-colors cursor-pointer"
              style={{
                background: filter === f ? "var(--accent)" : "var(--border)",
                color: filter === f ? "#fff" : "var(--muted)",
              }}
            >
              {f}
            </button>
          ))}
        </div>
      </div>

      <div className="mb-4">
        <input
          type="password"
          value={adminKey}
          onChange={(e) => { setKey(e.target.value); setAdminKey(e.target.value); }}
          placeholder="Admin key required to approve/reject"
          className="w-full max-w-xs rounded border px-3 py-1.5 text-sm"
          style={{ borderColor: "var(--border)", background: "var(--background)" }}
        />
      </div>

      {error && (
        <div className="p-4 rounded-lg mb-4" style={{ background: "var(--danger-light)", color: "var(--danger)" }}>
          {error}
        </div>
      )}

      {loading ? (
        <div className="text-center py-16" style={{ color: "var(--muted)" }}>{waitingLabel}</div>
      ) : approvals.length === 0 ? (
        <div className="text-center py-16" style={{ color: "var(--muted)" }}>No approvals found</div>
      ) : (
        <div className="flex flex-col gap-4">
          {approvals.map((item) => (
            <div
              key={item.id}
              className="rounded-lg border p-5"
              style={{ background: "var(--card)", borderColor: "var(--border)" }}
            >
              <div className="flex items-center justify-between mb-3 flex-wrap gap-2">
                <div className="flex items-center gap-3">
                  <Badge status={item.status} />
                  <span className="font-medium text-sm">
                    {ACTION_LABEL[item.action] ?? item.action}
                  </span>
                </div>
                <div className="flex items-center gap-3 text-xs" style={{ color: "var(--muted)" }}>
                  <Link href={`/incidents/${item.incident_id}`} className="underline">
                    View incident
                  </Link>
                  <span>{ago(item.created_at)}</span>
                </div>
              </div>

              {/* Draft content */}
              <div className="rounded p-3 mb-3" style={{ background: "var(--background)" }}>
                <p className="text-xs font-semibold mb-1" style={{ color: "var(--muted)" }}>
                  {item.edited_draft ? "Edited Draft" : "Agent Draft"}
                </p>
                <p className="text-sm whitespace-pre-wrap">{item.edited_draft || item.draft}</p>
              </div>

              {/* Actions for pending items */}
              {item.status === "pending" && (
                <div className="flex items-center gap-2 flex-wrap">
                  <button
                    onClick={() => review(item.id, "approved")}
                    disabled={submitting}
                    className="px-4 py-1.5 rounded text-sm font-medium cursor-pointer disabled:opacity-50"
                    style={{ background: "var(--success)", color: "#fff" }}
                  >
                    Approve
                  </button>
                  <button
                    onClick={() => {
                      setEditing(item.id);
                      setEditDraft(item.draft);
                    }}
                    disabled={submitting}
                    className="px-4 py-1.5 rounded text-sm font-medium cursor-pointer disabled:opacity-50"
                    style={{ background: "var(--warning)", color: "#fff" }}
                  >
                    Edit & Approve
                  </button>
                  <button
                    onClick={() => review(item.id, "rejected")}
                    disabled={submitting}
                    className="px-4 py-1.5 rounded text-sm font-medium cursor-pointer disabled:opacity-50"
                    style={{ background: "var(--danger)", color: "#fff" }}
                  >
                    Reject
                  </button>
                </div>
              )}

              {/* Inline editor */}
              {editing === item.id && (
                <div className="mt-3">
                  <textarea
                    value={editDraft}
                    onChange={(e) => setEditDraft(e.target.value)}
                    className="w-full rounded border p-3 text-sm min-h-32 resize-y"
                    style={{ borderColor: "var(--border)", background: "var(--background)" }}
                  />
                  <div className="flex gap-2 mt-2">
                    <button
                      onClick={() => review(item.id, "edited", editDraft)}
                      disabled={submitting}
                      className="px-4 py-1.5 rounded text-sm font-medium cursor-pointer disabled:opacity-50"
                      style={{ background: "var(--success)", color: "#fff" }}
                    >
                      Save & Approve
                    </button>
                    <button
                      onClick={() => setEditing(null)}
                      className="px-4 py-1.5 rounded text-sm font-medium cursor-pointer"
                      style={{ background: "var(--border)", color: "var(--foreground)" }}
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
