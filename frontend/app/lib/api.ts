const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api";

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!res.ok) throw new Error(`${res.status}: ${await res.text()}`);
  return res.json();
}

export interface Order {
  id: string;
  reference: string;
  customer_name: string;
  customer_email: string;
  items: { name: string; qty: number; price_kobo: number }[];
  total_kobo: number;
  status: string;
  created_at: string;
}

export interface Incident {
  id: string;
  order_id: string;
  incident_type: string;
  status: string;
  summary: string;
  created_at: string;
  resolved_at: string | null;
}

export interface ToolCall {
  name: string;
  input: Record<string, unknown>;
  output: unknown;
  duration_ms: number;
}

export interface AgentRun {
  id: string;
  incident_id: string;
  trigger: string;
  tool_calls: ToolCall[];
  retrieved_chunks: { chunk_id: string; source_file: string; heading: string; content: string }[];
  model_input: string;
  model_output: string;
  action: string;
  action_payload: Record<string, unknown>;
  guard_passed: boolean;
  guard_reason: string;
  is_retry: boolean;
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  latency_ms: number;
  created_at: string;
}

export interface Approval {
  id: string;
  incident_id: string;
  agent_run_id: string;
  action: string;
  draft: string;
  edited_draft: string | null;
  status: string;
  reviewed_at: string | null;
  created_at: string;
}

export interface Metrics {
  total_runs: number;
  guard_rejection_rate: number;
  total_approvals: number;
  approval_rate: number;
  edits_before_approval: number;
  total_cost_usd: number;
  cost_per_resolved: number;
  open_incidents: number;
  resolved_incidents: number;
}

export const api = {
  orders: () => apiFetch<Order[]>("/orders"),
  incidents: (status?: string) => apiFetch<Incident[]>(status ? `/incidents?status=${status}` : "/incidents"),
  incident: (id: string) => apiFetch<Incident>(`/incidents/${id}`),
  runs: (incidentId: string) => apiFetch<AgentRun[]>(`/incidents/${incidentId}/runs`),
  run: (id: string) => apiFetch<AgentRun>(`/runs/${id}`),
  approvals: (status?: string) => apiFetch<Approval[]>(status ? `/approvals?status=${status}` : "/approvals"),
  reviewApproval: (id: string, body: { status: string; edited_draft?: string }, adminKey: string) =>
    apiFetch<Approval>(`/approvals/${id}/review`, {
      method: "POST",
      body: JSON.stringify(body),
      headers: { "X-Admin-Key": adminKey },
    }),
  metrics: () => apiFetch<Metrics>("/metrics"),
  triggerCheck: () => apiFetch<unknown>("/check", { method: "POST" }),
  runAgent: (incidentId: string, adminKey: string) =>
    apiFetch<AgentRun>(`/agent/run/${incidentId}`, {
      method: "POST",
      headers: { "X-Admin-Key": adminKey },
    }),
  processAll: (adminKey: string) =>
    apiFetch<unknown>("/agent/process", {
      method: "POST",
      headers: { "X-Admin-Key": adminKey },
    }),
  simulate: (type: string, adminKey: string) =>
    apiFetch<{ incident_id: string }>("/simulate", {
      method: "POST",
      headers: { "X-Admin-Key": adminKey, "Content-Type": "application/json" },
      body: JSON.stringify({ problem_type: type }),
    }),
};
