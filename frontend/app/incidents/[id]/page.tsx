"use client";

import { Suspense, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { api, Incident, AgentRun, ToolCall } from "../../lib/api";
import { getAdminKey, setAdminKey } from "../../lib/admin-key";
import { useWakingLabel } from "../../lib/useWakingLabel";
import { Badge, ago } from "../../page";

const ACTION_LABEL: Record<string, string> = {
  open_ticket: "Open Ticket",
  draft_customer_message: "Draft Message",
  flag_refund_for_review: "Flag Refund",
  retry_payment_link_draft: "Retry Payment Link",
  no_action: "No Action",
};

function Card({ title, children, className = "" }: { title: string; children: React.ReactNode; className?: string }) {
  return (
    <div
      className={`rounded-lg border p-4 ${className}`}
      style={{ background: "var(--card)", borderColor: "var(--border)" }}
    >
      <h3 className="text-xs font-semibold uppercase tracking-wider mb-3" style={{ color: "var(--muted)" }}>
        {title}
      </h3>
      {children}
    </div>
  );
}

function ToolCallStep({ tc, index }: { tc: ToolCall; index: number }) {
  const [expanded, setExpanded] = useState(false);
  return (
    <div className="border-l-2 pl-4 pb-4" style={{ borderColor: "var(--accent)" }}>
      <button
        onClick={() => setExpanded(!expanded)}
        className="flex items-center gap-2 cursor-pointer w-full text-left"
      >
        <span
          className="w-6 h-6 rounded-full flex items-center justify-center text-xs font-bold shrink-0"
          style={{ background: "var(--accent)", color: "#fff" }}
        >
          {index + 1}
        </span>
        <span className="font-mono text-sm font-medium">{tc.name}</span>
        <span className="text-xs ml-auto" style={{ color: "var(--muted)" }}>{tc.duration_ms}ms</span>
        <span className="text-xs" style={{ color: "var(--muted)" }}>{expanded ? "▾" : "▸"}</span>
      </button>
      {expanded && (
        <div className="mt-2 grid grid-cols-1 md:grid-cols-2 gap-3">
          <div>
            <p className="text-xs font-semibold mb-1" style={{ color: "var(--muted)" }}>Input</p>
            <pre
              className="text-xs p-2 rounded overflow-x-auto"
              style={{ background: "var(--background)" }}
            >
              {JSON.stringify(tc.input, null, 2)}
            </pre>
          </div>
          <div>
            <p className="text-xs font-semibold mb-1" style={{ color: "var(--muted)" }}>Output</p>
            <pre
              className="text-xs p-2 rounded overflow-x-auto max-h-64 overflow-y-auto"
              style={{ background: "var(--background)" }}
            >
              {typeof tc.output === "string" ? tc.output : JSON.stringify(tc.output, null, 2)}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}

function ChunkCard({ chunk }: { chunk: { chunk_id: string; source_file: string; heading: string; content: string } }) {
  const [expanded, setExpanded] = useState(false);
  return (
    <div className="rounded border p-3" style={{ borderColor: "var(--border)" }}>
      <button onClick={() => setExpanded(!expanded)} className="cursor-pointer w-full text-left">
        <div className="flex items-center gap-2">
          <span className="text-xs font-mono px-1.5 py-0.5 rounded" style={{ background: "var(--accent-light)", color: "var(--accent)" }}>
            {chunk.source_file}
          </span>
          <span className="text-sm font-medium">{chunk.heading}</span>
          <span className="text-xs ml-auto" style={{ color: "var(--muted)" }}>{expanded ? "▾" : "▸"}</span>
        </div>
      </button>
      {expanded && (
        <pre className="text-xs mt-2 p-2 rounded whitespace-pre-wrap" style={{ background: "var(--background)" }}>
          {chunk.content}
        </pre>
      )}
    </div>
  );
}

function GuardResult({ run }: { run: AgentRun }) {
  const passed = run.guard_passed;
  return (
    <div
      className="rounded-lg border p-4"
      style={{
        borderColor: passed === null ? "var(--border)" : passed ? "var(--success)" : "var(--danger)",
        background: passed === null ? "var(--card)" : passed ? "var(--success-light)" : "var(--danger-light)",
      }}
    >
      <div className="flex items-center gap-2 mb-2">
        <span className="text-lg">{passed === null ? "⏳" : passed ? "✓" : "✗"}</span>
        <span className="font-semibold text-sm">
          Guard {passed === null ? "Pending" : passed ? "Passed" : "Failed"}
        </span>
        {run.is_retry && (
          <span className="text-xs px-2 py-0.5 rounded-full" style={{ background: "var(--warning-light)", color: "var(--warning)" }}>
            retry
          </span>
        )}
      </div>
      {run.guard_reason && (
        <p className="text-sm font-mono" style={{ color: passed ? "var(--success)" : "var(--danger)" }}>
          {run.guard_reason}
        </p>
      )}
    </div>
  );
}

function RunTrace({ run }: { run: AgentRun }) {
  return (
    <div
      className="rounded-lg border p-5 mb-4"
      style={{ background: "var(--card)", borderColor: "var(--border)" }}
    >
      {/* Header */}
      <div className="flex items-center justify-between mb-4 flex-wrap gap-2">
        <div className="flex items-center gap-3">
          <h3 className="font-semibold">Run Trace</h3>
          {run.is_retry && (
            <span className="text-xs px-2 py-0.5 rounded-full font-medium" style={{ background: "var(--warning-light)", color: "var(--warning)" }}>
              Guard Retry
            </span>
          )}
        </div>
        <div className="flex items-center gap-4 text-xs" style={{ color: "var(--muted)" }}>
          <span>{run.input_tokens + run.output_tokens} tokens</span>
          <span>${run.cost_usd.toFixed(4)}</span>
          <span>{run.latency_ms}ms</span>
          <span>{ago(run.created_at)}</span>
        </div>
      </div>

      {/* Two-column layout: left = timeline, right = context */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* LEFT: Tool calls timeline */}
        <div>
          <h4 className="text-xs font-semibold uppercase tracking-wider mb-3" style={{ color: "var(--muted)" }}>
            Tool Calls
          </h4>
          {run.tool_calls.length === 0 ? (
            <p className="text-sm" style={{ color: "var(--muted)" }}>No tool calls</p>
          ) : (
            <div className="flex flex-col">
              {run.tool_calls.map((tc, i) => (
                <ToolCallStep key={i} tc={tc} index={i} />
              ))}
            </div>
          )}

          {/* Model decision */}
          <Card title="Decision" className="mt-4">
            <div className="flex items-center gap-2 mb-2">
              <span className="font-mono text-sm font-semibold" style={{ color: "var(--accent)" }}>
                {ACTION_LABEL[run.action] ?? run.action}
              </span>
            </div>
            {run.action_payload && Object.keys(run.action_payload).length > 0 && (
              <pre className="text-xs p-2 rounded overflow-x-auto" style={{ background: "var(--background)" }}>
                {JSON.stringify(run.action_payload, null, 2)}
              </pre>
            )}
          </Card>
        </div>

        {/* RIGHT: Retrieved chunks + guard */}
        <div className="flex flex-col gap-4">
          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wider mb-3" style={{ color: "var(--muted)" }}>
              Retrieved Policy Chunks ({run.retrieved_chunks.length})
            </h4>
            {run.retrieved_chunks.length === 0 ? (
              <p className="text-sm" style={{ color: "var(--muted)" }}>No chunks retrieved (open_ticket only)</p>
            ) : (
              <div className="flex flex-col gap-2">
                {run.retrieved_chunks.map((ch, i) => (
                  <ChunkCard key={i} chunk={ch} />
                ))}
              </div>
            )}
          </div>

          <GuardResult run={run} />

          {/* Model raw output */}
          <Card title="Raw Model Output">
            <pre className="text-xs whitespace-pre-wrap max-h-48 overflow-y-auto" style={{ color: "var(--foreground)" }}>
              {run.model_output || "(empty)"}
            </pre>
          </Card>
        </div>
      </div>
    </div>
  );
}

export default function IncidentDetailPage() {
  return (
    <Suspense fallback={<div className="text-center py-16" style={{ color: "var(--muted)" }}>Loading...</div>}>
      <IncidentDetailInner />
    </Suspense>
  );
}

function IncidentDetailInner() {
  const { id } = useParams<{ id: string }>();
  const [incident, setIncident] = useState<Incident | null>(null);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [adminKey, setKey] = useState("");
  const waitingLabel = useWakingLabel(loading);

  const load = () => {
    Promise.all([api.incident(id), api.runs(id)])
      .then(([inc, r]) => {
        setIncident(inc);
        setRuns(r);
      })
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
  };

  useEffect(() => { setKey(getAdminKey()); }, []);
  useEffect(() => { load(); }, [id]);

  const triggerRun = () => {
    setRunning(true);
    api
      .runAgent(id, adminKey)
      .then(() => { load(); })
      .catch((e: Error) => setError(e.message))
      .finally(() => setRunning(false));
  };

  if (loading) return <div className="text-center py-16" style={{ color: "var(--muted)" }}>{waitingLabel}</div>;
  if (!incident) return <div className="text-center py-16" style={{ color: "var(--danger)" }}>Incident not found</div>;

  return (
    <div className="max-w-6xl mx-auto">
      {/* Incident header */}
      <div className="flex items-start justify-between mb-6 flex-wrap gap-4">
        <div>
          <div className="flex items-center gap-3 mb-1">
            <Badge status={incident.status} />
            <span className="text-xs font-mono" style={{ color: "var(--muted)" }}>{incident.id.slice(0, 8)}</span>
          </div>
          <h1 className="text-2xl font-bold">{incident.incident_type.replace(/_/g, " ")}</h1>
          <p className="mt-1" style={{ color: "var(--muted)" }}>{incident.summary}</p>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="password"
            value={adminKey}
            onChange={(e) => { setKey(e.target.value); setAdminKey(e.target.value); }}
            placeholder="Admin key"
            className="rounded border px-2 py-1.5 text-sm w-36"
            style={{ borderColor: "var(--border)", background: "var(--background)" }}
          />
          <button
            onClick={triggerRun}
            disabled={running || !adminKey}
            className="px-4 py-2 rounded-lg text-sm font-medium cursor-pointer disabled:opacity-50"
            style={{ background: "var(--accent)", color: "#fff" }}
          >
            {running ? "Running..." : "Run Agent"}
          </button>
        </div>
      </div>

      {error && (
        <div className="p-4 rounded-lg mb-4" style={{ background: "var(--danger-light)", color: "var(--danger)" }}>
          {error}
        </div>
      )}

      {/* Run traces — the star */}
      {runs.length === 0 ? (
        <div className="text-center py-16 rounded-lg border" style={{ borderColor: "var(--border)", background: "var(--card)" }}>
          <p style={{ color: "var(--muted)" }}>No agent runs yet. Click &ldquo;Run Agent&rdquo; to start.</p>
        </div>
      ) : (
        <div>
          <h2 className="text-lg font-semibold mb-4">
            Agent Runs ({runs.length})
          </h2>
          {runs.map((run) => (
            <RunTrace key={run.id} run={run} />
          ))}
        </div>
      )}
    </div>
  );
}
