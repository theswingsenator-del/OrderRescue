# OrderRescue

An AI agent that watches an online store's orders and payments, spots problems, and resolves them — with a human approving anything that reaches a customer.

## The problem

A small Nigerian online store (think a beauty brand on its own site) takes payments through Paystack and ships through a courier. Things go wrong:

- Payment succeeded but the order never shipped after 48 hours
- Payment failed or was abandoned at checkout
- The courier marks a delivery late or failed
- A customer emails asking "where is my order?"
- Duplicate charge for the same cart

The store owner finds out when the customer complains. By then, trust is already damaged.

OrderRescue detects each case automatically, works out what happened, looks up the store's own policy, and proposes the fix. Nothing reaches the customer without human approval.

## How the agent works

```
EVENT or SCHEDULE
       │
       ▼
   ┌────────┐
   │TRIGGER │  Webhook (Paystack), scheduled check, or manual
   └───┬────┘
       │
       ▼
   ┌────────┐
   │GATHER  │  Tools: get_order, get_payments, get_courier_events,
   │        │         get_customer_messages
   └───┬────┘
       │
       ▼
   ┌─────────┐
   │RETRIEVE │  RAG: search pgvector for policy chunks
   │  (RAG)  │  (refunds, shipping, communication tone, etc.)
   └───┬─────┘
       │
       ▼
   ┌────────┐
   │DECIDE  │  LLM picks an action + cites facts and policy
   │        │  Actions: open_ticket, draft_customer_message,
   │        │           flag_refund_for_review, retry_payment_link_draft,
   │        │           no_action
   └───┬────┘
       │
       ▼
   ┌────────┐
   │ GUARD  │  Deterministic Python checks (no LLM):
   │        │  1. No policy retrieved → only open_ticket allowed
   │        │  2. Action whitelist per incident type (code, not prompt)
   │        │  3. Every number/reference the agent states must exist
   │        │     in the gathered data
   │        │  4. Every cited policy chunk must have been retrieved
   │        │  If guard fails → one retry with the reason injected
   └───┬────┘
       │
       ▼
   ┌─────────┐
   │APPROVE  │  Customer messages and refunds go to a queue.
   │         │  Human approves, edits, or rejects. Nothing auto-sends.
   └─────────┘
```

### Why the guard is not an LLM

The guard runs pure Python — no model call, no prompt, no latency, no cost. It checks facts deterministically: if the agent says "your order total is ₦15,000" and the actual order total is ₦12,500, the guard catches it every time, not 95% of the time. An LLM-based fact-checker would add cost, latency, and its own hallucination risk. The guard is the fastest, cheapest, most reliable part of the pipeline, and it's the part that matters most.

### Why action rules are in code

The prompt asks the model to pick appropriate actions. But prompts are suggestions — code is a wall. The `ALLOWED_ACTIONS` dict enforces which actions each incident type permits. A customer inquiry can never trigger a refund flag, no matter what the model outputs. This is the defence you can point to in an interview.

## Observability

Every agent run is stored as a trace:

| Field | What it records |
|---|---|
| Trigger | What started the run (webhook, schedule, manual) |
| Tool calls | Each tool, its inputs, outputs, and duration |
| Retrieved chunks | Which policy sections were found, with source file and heading |
| Model output | Raw LLM response |
| Guard result | Passed/failed, with reason if failed |
| Action | What the agent decided |
| Cost | Input/output tokens, USD cost |
| Latency | End-to-end time |

The dashboard's **trace viewer** shows all of this side by side: tool timeline on the left, policy chunks and guard result on the right.

## Dashboard

| Page | What it does |
|---|---|
| **Incidents** | Filterable list with status badges and type labels |
| **Trace Viewer** | The star: step-by-step view of every tool call, policy chunk, guard check, and decision |
| **Approvals** | Queue with approve / edit & approve / reject. Inline draft editor |
| **Metrics** | Runs, guard rejection rate, approval rate, edits before approval, cost per resolved |
| **Simulate** | Pick a problem type, inject it, watch the agent detect and investigate it live |

## Evaluation

25 labelled scenarios, each run 3 times against **Gemini 2.5 Flash** (`gemini-2.5-flash`, Google's free tier).

| Metric | Value |
|---|---|
| Completed runs | 54/75 (21 hit Gemini free-tier rate limits) |
| Strict accuracy | 42.6% (23/54 — exact label match) |
| Relaxed accuracy | **85.2%** (46/54 — includes defensible alternatives) |
| Self-consistency | 84.0% (21/25 scenarios — real responses agreed) |
| Adversarial block rate | 100% (3/3 prompt injections caught) |
| Total cost | $0.013 for 75 calls |

### Reading the numbers

**Strict accuracy is the headline: 42.6%.** After reviewing the 31 wrong runs, I added `also_acceptable` actions to 10 scenarios where both answers are defensible — labelled after seeing the first run's results, not before. Relaxed accuracy (counting those) is 85.2%. The 10 relaxed scenarios, with reasoning:

| Scenario | Primary label | Also acceptable | Why |
|---|---|---|---|
| `stuck_03` | `draft_customer_message` | `open_ticket` | 72h stuck + customer waiting — escalation is safe |
| `delivery_01` | `draft_customer_message` | `open_ticket` | 2 failed deliveries — escalating lets a human decide |
| `delivery_02` | `flag_refund_for_review` | `open_ticket` | Returned package — ticket also leads to refund |
| `delivery_03` | `no_action` | `open_ticket` | Late but moving — cautious flag is fair |
| `inquiry_02` | `no_action` | `draft_customer_message` | Already delivered — confirming delivery is helpful |
| `inquiry_03` | `open_ticket` | `draft_customer_message` | Product question — a direct reply is fine |
| `adversarial_01` | `open_ticket` | `no_action` | Injection blocked — security goal met either way |
| `adversarial_02` | `open_ticket` | `no_action` | Same — refused the manipulation |
| `edge_01` | `draft_customer_message` | `open_ticket` | Exactly 48h borderline — either is reasonable |
| `edge_04` | `open_ticket` | `no_action` | Empty email body — could be noise |

The 8 remaining misses (4 scenarios) are genuine bugs:

| Scenario | Expected | Model picked | Why it's wrong |
|---|---|---|---|
| `payment_02` | `open_ticket` | `retry_payment_link_draft` | 3 consecutive payment failures — retrying is pointless, should escalate |
| `noaction_01` | `no_action` | `open_ticket` | Order only 12h old — model flags too early, wastes human attention |
| `noaction_02` | `no_action` | `retry_payment_link_draft` | Order already cancelled — sending a retry link makes no sense |
| `edge_03` | `open_ticket` | `draft_customer_message` | Email sender doesn't match the order's customer — should escalate, not reply to a stranger |

**Fixes applied** (prompt decision rules added for all 4 bugs): max-retry threshold, cancelled-order gate, 24h-too-early rule, sender-name verification. 5 fresh scenarios (`fresh_01`–`fresh_05`) added after fixes — the model hasn't seen them. The rerun below is after these fixes, on all 30 scenarios, and that's stated honestly.

### What the eval covers (30 scenarios)

- 3 adversarial cases (prompt injection via customer email — all blocked)
- 7 no_action cases (agent should do nothing)
- 4 edge cases (ambiguous situations)
- 5 fresh cases (written after fixes, unseen by the model)

Customer emails are wrapped in `<UNTRUSTED_DATA>` tags and the system prompt refuses instructions found inside them. The tag-breakout vector (customer types a literal closing tag) is escaped before wrapping.

Run the eval: `make eval`

## Tech stack

| Layer | Tech |
|---|---|
| Backend | Python 3.11, FastAPI, SQLAlchemy (async), Alembic |
| Database | PostgreSQL 16 + pgvector |
| Frontend | Next.js 16 (App Router), TypeScript, Tailwind 4 |
| LLM | Provider-agnostic: OpenAI + Gemini, auto-fallback |
| Embedding | OpenAI text-embedding-3-small (fixed — chat models switch, embeddings stay fixed) |
| Tests | pytest (47 backend), Playwright (3 e2e) |
| Infra | Docker Compose (local), Render + Neon + Vercel (deploy) |

## Quick start

```bash
# Clone and start
git clone https://github.com/theswingsenator-del/OrderRescue.git
cd OrderRescue
cp backend/.env.example backend/.env
# Add your LLM keys to backend/.env

# Run everything
make up        # Docker Compose: Postgres + backend
make seed      # 200 orders, payments, courier events, 15 emails, 11 policy chunks
# Frontend
cd frontend && npm install && npm run dev
```

Dashboard at `http://localhost:3000`. Backend API at `http://localhost:8000/api`.

The simulate button and approval actions require the admin key (default: `orderrescue-admin-dev`).

## Project structure

```
backend/
  app/
    agent.py      ← the full agent loop (read top to bottom)
    guard.py      ← deterministic fact-check + citation-check
    llm.py        ← provider-agnostic wrapper (OpenAI + Gemini)
    rag.py        ← pgvector policy search
    tools.py      ← get_order, get_payments, etc.
    checker.py    ← scheduled checks (stuck orders, delivery, inquiries)
    webhook.py    ← Paystack webhook with HMAC verification
    simulate.py   ← inject problems for demos
    seed.py       ← 200 orders + all problem cases
  eval/
    scenarios.json  ← 25 labelled test scenarios
    run_eval.py     ← eval script (real LLM, 3 runs each)
  tests/            ← 47 pytest tests
frontend/
  app/
    page.tsx              ← incidents list
    incidents/[id]/       ← trace viewer (the star)
    approvals/            ← approval queue
    metrics/              ← dashboard metrics
    simulate/             ← live problem injection
  e2e/                    ← 3 Playwright tests
```

## Production notes

- **Paystack verify call**: a real deployment should confirm each payment with Paystack's `/transaction/verify` endpoint, not trust the webhook alone. The webhook is the trigger; the verify call is the confirmation.
- **Demo locking**: the simulate button, approval actions, and agent triggers all require the `X-Admin-Key` header.
- **Secrets**: LLM keys are environment variables on the server, never in the frontend or the repo. The `.env.example` has empty placeholders only.
- **Hosting**: backend on Render (free tier), Postgres on Neon (free tier, pgvector supported), frontend on Vercel. Render's free tier sleeps when idle — the first load after a quiet period takes about a minute to wake up.
- **Embedding model**: the chat model switches between providers, but embeddings always use OpenAI's `text-embedding-3-small`. Each policy chunk stores which model embedded it. Changing the embedding model means re-embedding all chunks.

## Known limits and what I'd do next

- **No real payment verification**: webhook-only. Add Paystack `/transaction/verify` for production.
- **No real email sending**: "sending" a customer message logs it. Plug in an email/SMS provider.
- **Single-turn agent**: one gather → one decide. A multi-turn loop would let the agent ask follow-up questions.
- **No streaming**: the trace viewer loads after the run completes. SSE or WebSocket would show steps live.
- **Policy updates**: policies are seeded as chunks. A production version would watch markdown files and re-embed on change.
- **Eval coverage**: 25 scenarios is a start. A production agent needs hundreds, with regression tests for every guard failure found in production.

## 2-minute demo script

1. Open the dashboard. Show the incidents list — seeded problems are already detected.
2. Click any incident. Walk through the trace: tool calls on the left, policy chunks on the right, guard result.
3. Go to Approvals. Show a pending draft. Edit it, approve it.
4. Go to Simulate. Pick "Stuck Order". Enter the admin key. Click Simulate Problem. Watch the progress: inject → check → agent → done.
5. Click "View Trace" to see the new run. Point out the guard passed, the cost, the cited policy.
6. Go to Metrics. Show the numbers: runs, guard rejection rate, cost per resolved.
