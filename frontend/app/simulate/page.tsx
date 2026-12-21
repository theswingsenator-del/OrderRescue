"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "../lib/api";
import { getAdminKey, setAdminKey as saveAdminKey } from "../lib/admin-key";

const PROBLEM_TYPES = [
  { value: "stuck_order", label: "Stuck Order", desc: "Paid 48+ hours ago, never shipped" },
  { value: "payment_failed", label: "Payment Failed", desc: "Charge failed or abandoned at checkout" },
  { value: "delivery_problem", label: "Delivery Problem", desc: "Courier marks delivery late or failed" },
  { value: "customer_inquiry", label: "Customer Inquiry", desc: "Customer emails asking about their order" },
  { value: "duplicate_charge", label: "Duplicate Charge", desc: "Two successful charges for one cart" },
];

type Step = "idle" | "injecting" | "checking" | "running" | "done";

const STEP_LABEL: Record<Step, string> = {
  idle: "Ready",
  injecting: "Injecting problem...",
  checking: "Running checkers...",
  running: "Agent investigating...",
  done: "Complete — incident created and processed",
};

export default function SimulatePage() {
  const router = useRouter();
  const [type, setType] = useState("stuck_order");
  const [adminKey, setAdminKeyState] = useState("");
  const [step, setStep] = useState<Step>("idle");
  const [incidentId, setIncidentId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [log, setLog] = useState<string[]>([]);

  useEffect(() => { setAdminKeyState(getAdminKey()); }, []);
  const handleKeyChange = (v: string) => { setAdminKeyState(v); saveAdminKey(v); };
  const addLog = (msg: string) => setLog((prev) => [...prev, `${new Date().toLocaleTimeString()} — ${msg}`]);

  const simulate = async () => {
    if (!adminKey) { setError("Admin key required"); return; }
    setError("");
    setLog([]);
    setIncidentId(null);

    try {
      setStep("injecting");
      addLog(`Injecting ${type.replace(/_/g, " ")} problem...`);
      const { incident_id } = await api.simulate(type, adminKey);
      setIncidentId(incident_id);
      addLog(`Incident created: ${incident_id.slice(0, 8)}...`);

      setStep("checking");
      addLog("Running scheduled checkers...");
      await api.triggerCheck();
      addLog("Checkers complete.");

      setStep("running");
      addLog("Running agent on incident...");
      await api.runAgent(incident_id, adminKey);
      addLog("Agent run complete. Check trace viewer for details.");

      setStep("done");
      addLog("Simulation finished. Incident is now awaiting approval or resolved.");
    } catch (e: unknown) {
      setError((e as Error).message);
      setStep("idle");
    }
  };

  return (
    <div className="max-w-2xl mx-auto">
      <h1 className="text-2xl font-bold mb-2">Simulate</h1>
      <p className="mb-6" style={{ color: "var(--muted)" }}>
        Inject a problem into the store and watch the agent detect, investigate, and propose a fix.
      </p>

      {/* Problem type selector */}
      <div className="flex flex-col gap-2 mb-4">
        {PROBLEM_TYPES.map((pt) => (
          <label
            key={pt.value}
            className="flex items-center gap-3 p-3 rounded-lg border cursor-pointer transition-colors"
            style={{
              borderColor: type === pt.value ? "var(--accent)" : "var(--border)",
              background: type === pt.value ? "var(--accent-light)" : "var(--card)",
            }}
          >
            <input
              type="radio"
              name="type"
              value={pt.value}
              checked={type === pt.value}
              onChange={() => setType(pt.value)}
              className="accent-[var(--accent)]"
            />
            <div>
              <span className="font-medium text-sm">{pt.label}</span>
              <p className="text-xs" style={{ color: "var(--muted)" }}>{pt.desc}</p>
            </div>
          </label>
        ))}
      </div>

      {/* Admin key */}
      <div className="mb-4">
        <label className="text-xs font-semibold uppercase tracking-wider block mb-1" style={{ color: "var(--muted)" }}>
          Admin Key
        </label>
        <input
          type="password"
          value={adminKey}
          onChange={(e) => handleKeyChange(e.target.value)}
          placeholder="Enter admin key"
          className="w-full rounded border px-3 py-2 text-sm"
          style={{ borderColor: "var(--border)", background: "var(--background)" }}
        />
      </div>

      {error && (
        <div className="p-3 rounded-lg mb-4 text-sm" style={{ background: "var(--danger-light)", color: "var(--danger)" }}>
          {error}
        </div>
      )}

      {/* Launch button */}
      <button
        onClick={simulate}
        disabled={step !== "idle" && step !== "done"}
        className="w-full py-3 rounded-lg font-medium cursor-pointer disabled:opacity-50 mb-6"
        style={{ background: "var(--accent)", color: "#fff" }}
      >
        {step === "idle" || step === "done" ? "Simulate Problem" : STEP_LABEL[step]}
      </button>

      {/* Progress log */}
      {log.length > 0 && (
        <div
          className="rounded-lg border p-4"
          style={{ background: "var(--card)", borderColor: "var(--border)" }}
        >
          <h3 className="text-xs font-semibold uppercase tracking-wider mb-3" style={{ color: "var(--muted)" }}>
            Progress
          </h3>

          {/* Step indicators */}
          <div className="flex items-center gap-2 mb-4">
            {(["injecting", "checking", "running", "done"] as Step[]).map((s, i) => {
              const active = ["injecting", "checking", "running", "done"].indexOf(step) >= i;
              return (
                <div key={s} className="flex items-center gap-2">
                  <div
                    className="w-3 h-3 rounded-full transition-colors"
                    style={{ background: active ? "var(--accent)" : "var(--border)" }}
                  />
                  {i < 3 && (
                    <div
                      className="w-8 h-0.5"
                      style={{ background: active ? "var(--accent)" : "var(--border)" }}
                    />
                  )}
                </div>
              );
            })}
          </div>

          {/* Log lines */}
          <div className="font-mono text-xs flex flex-col gap-1" style={{ color: "var(--muted)" }}>
            {log.map((line, i) => (
              <div key={i}>{line}</div>
            ))}
          </div>

          {/* Link to trace viewer */}
          {incidentId && step === "done" && (
            <button
              onClick={() => router.push(`/incidents/${incidentId}`)}
              className="mt-4 px-4 py-2 rounded-lg text-sm font-medium cursor-pointer"
              style={{ background: "var(--accent)", color: "#fff" }}
            >
              View Trace →
            </button>
          )}
        </div>
      )}
    </div>
  );
}
