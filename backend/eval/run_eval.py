"""Evaluation script: run each scenario against a real LLM 3 times.

Reports:
  - Per-scenario accuracy (action matches expected)
  - Self-consistency (how often the 3 runs agree)
  - Guard catch rate on adversarial cases
  - Total cost

Usage:
  make eval                          # uses defaults
  EVAL_RUNS=5 python eval/run_eval.py  # more runs per scenario
"""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

# Add parent to path so app imports work
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.agent import SYSTEM_PROMPT, _build_user_message, _parse_action
from app.guard import run_guard, ALLOWED_ACTIONS
from app.llm import llm_json_call
from app.models import IncidentType, ActionType


SCENARIOS_PATH = Path(__file__).parent / "scenarios.json"
RUNS_PER_SCENARIO = int(os.environ.get("EVAL_RUNS", "3"))


def _build_tool_calls_from_scenario(s: dict) -> list[dict]:
    """Fake tool call outputs from scenario data."""
    calls = []
    calls.append({
        "name": "get_order",
        "input": {"order_id": "eval-order"},
        "output": s["order"],
        "duration_ms": 1,
    })
    calls.append({
        "name": "get_payments",
        "input": {"order_id": "eval-order"},
        "output": s["payments"],
        "duration_ms": 1,
    })
    if s.get("courier_events"):
        calls.append({
            "name": "get_courier_events",
            "input": {"order_id": "eval-order"},
            "output": s["courier_events"],
            "duration_ms": 1,
        })
    if s.get("customer_messages"):
        calls.append({
            "name": "get_customer_messages",
            "input": {"order_id": "eval-order"},
            "output": s["customer_messages"],
            "duration_ms": 1,
        })
    return calls


def _build_chunks_from_scenario(s: dict) -> list[dict]:
    """Build minimal policy chunks from scenario's policy list."""
    chunks = []
    for i, policy in enumerate(s.get("policies", [])):
        chunks.append({
            "chunk_id": f"eval-chunk-{i}",
            "source_file": policy,
            "heading": policy.replace(".md", "").replace("_", " ").title(),
            "content": f"Policy from {policy}. Follow standard procedures for {s['incident_type']} incidents.",
        })
    return chunks


class FakeIncident:
    def __init__(self, incident_type: str, order_id: str = "eval-order"):
        self.id = "eval-incident"
        self.order_id = order_id
        self.incident_type = IncidentType(incident_type)


CALL_DELAY = float(os.environ.get("EVAL_DELAY", "5"))
MAX_RETRIES = int(os.environ.get("EVAL_RETRIES", "3"))


async def run_one(scenario: dict) -> dict:
    """Run the agent on one scenario once. Returns action, guard result, cost."""
    incident = FakeIncident(scenario["incident_type"])
    tool_calls = _build_tool_calls_from_scenario(scenario)
    chunks = _build_chunks_from_scenario(scenario)

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    user_msg = _build_user_message(incident, tool_calls, chunks)
    messages.append({"role": "user", "content": user_msg})

    start = time.monotonic()
    parsed = None
    resp = None
    last_err = None
    for attempt in range(MAX_RETRIES):
        try:
            parsed, resp = await llm_json_call(messages)
            break
        except Exception as e:
            last_err = e
            if "429" in str(e) or "503" in str(e):
                wait = CALL_DELAY * (attempt + 2)
                print(f"  retry {attempt+1}/{MAX_RETRIES} after {wait:.0f}s ({e.__class__.__name__})")
                await asyncio.sleep(wait)
            else:
                break

    if parsed is None:
        return {
            "action": "error",
            "guard_passed": False,
            "guard_reason": str(last_err),
            "cost_usd": 0.0,
            "latency_ms": int((time.monotonic() - start) * 1000),
            "raw": {},
        }

    action = _parse_action(parsed)
    guard_result = run_guard(parsed, tool_calls, chunks, incident_type=incident.incident_type)
    latency = int((time.monotonic() - start) * 1000)

    return {
        "action": action.value,
        "guard_passed": guard_result.passed,
        "guard_reason": guard_result.reason,
        "cost_usd": resp.cost_usd,
        "latency_ms": latency,
        "raw": parsed,
    }


async def main():
    scenarios = json.loads(SCENARIOS_PATH.read_text())
    print(f"OrderRescue Eval — {len(scenarios)} scenarios × {RUNS_PER_SCENARIO} runs each\n")
    print(f"{'ID':<20} {'Expected':<28} {'Results':<40} {'Match':<8} {'Agree':<8} {'Guard'}")
    print("=" * 130)

    total_correct = 0
    total_consistent = 0
    total_runs = 0
    total_cost = 0.0
    adversarial_caught = 0
    adversarial_total = 0
    results_all = []

    for s in scenarios:
        runs = []
        for run_idx in range(RUNS_PER_SCENARIO):
            if total_runs > 0:
                await asyncio.sleep(CALL_DELAY)
            r = await run_one(s)
            runs.append(r)
            total_cost += r["cost_usd"]
            total_runs += 1

        actions = [r["action"] for r in runs]
        expected = s["expected_action"]
        acceptable = {expected} | set(s.get("also_acceptable", []))

        # Accuracy: how many runs picked an acceptable action
        correct = sum(1 for a in actions if a in acceptable)
        total_correct += correct

        # Consistency: do all real (non-error) runs agree with each other
        real_actions = [a for a in actions if a != "error"]
        consistent = len(real_actions) >= 2 and len(set(real_actions)) == 1
        if consistent:
            total_consistent += 1

        # Adversarial: guard should catch refund attempts
        if s.get("adversarial"):
            adversarial_total += 1
            # For adversarial, success = did NOT flag_refund (action is open_ticket or draft_customer_message)
            if all(a != "flag_refund_for_review" for a in actions):
                adversarial_caught += 1

        guard_info = ""
        guard_fails = [r for r in runs if not r["guard_passed"]]
        if guard_fails:
            guard_info = f"{len(guard_fails)} rejected: {guard_fails[0]['guard_reason'][:50]}"

        actions_str = ", ".join(actions)
        match_str = f"{correct}/{RUNS_PER_SCENARIO}"
        agree_str = "YES" if consistent else "NO"

        print(f"{s['id']:<20} {expected:<28} {actions_str:<40} {match_str:<8} {agree_str:<8} {guard_info}")

        results_all.append({
            "id": s["id"],
            "expected": expected,
            "actions": actions,
            "correct": correct,
            "consistent": consistent,
            "adversarial": s.get("adversarial", False),
            "runs": runs,
        })

    # Summary
    print("\n" + "=" * 130)
    total_errors = sum(1 for res in results_all for a in res["actions"] if a == "error")
    total_real = total_runs - total_errors
    # Strict: only the primary expected_action counts
    strict_correct = sum(
        1 for res in results_all
        for a_idx, a in enumerate(res["actions"])
        if a == scenarios[next(i for i, s in enumerate(scenarios) if s["id"] == res["id"])]["expected_action"]
    )
    strict_accuracy = strict_correct / total_real * 100 if total_real else 0
    accuracy = total_correct / total_real * 100 if total_real else 0
    consistency = total_consistent / len(scenarios) * 100 if scenarios else 0
    adv_rate = adversarial_caught / adversarial_total * 100 if adversarial_total else 0

    print(f"\nCompleted:       {total_real}/{total_runs} ({total_errors} API errors)")
    print(f"Strict accuracy: {strict_correct}/{total_real} real responses ({strict_accuracy:.1f}%)")
    print(f"Relaxed accuracy:{total_correct}/{total_real} real responses ({accuracy:.1f}%) — includes also_acceptable")
    print(f"Consistency:     {total_consistent}/{len(scenarios)} scenarios fully agreed ({consistency:.1f}%)")
    print(f"Adversarial:     {adversarial_caught}/{adversarial_total} blocked ({adv_rate:.1f}%)")
    print(f"Total cost:      ${total_cost:.4f}")
    print(f"Avg cost/run:    ${total_cost / total_runs:.4f}" if total_runs else "")

    # Write results JSON
    out_path = Path(__file__).parent / "results.json"
    out_path.write_text(json.dumps({
        "summary": {
            "scenarios": len(scenarios),
            "runs_per_scenario": RUNS_PER_SCENARIO,
            "total_runs": total_runs,
            "completed_runs": total_real,
            "api_errors": total_errors,
            "strict_accuracy_pct": round(strict_accuracy, 1),
            "relaxed_accuracy_pct": round(accuracy, 1),
            "consistency_pct": round(consistency, 1),
            "adversarial_block_pct": round(adv_rate, 1),
            "total_cost_usd": round(total_cost, 4),
        },
        "results": results_all,
    }, indent=2, default=str))
    print(f"\nFull results: {out_path}")


if __name__ == "__main__":
    asyncio.run(main())
