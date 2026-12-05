# DisputeDesk architecture

DisputeDesk is an agent that answers card chargebacks for a small online merchant. For each
dispute it reads the processor portal, plans which evidence the card network's reason code
needs, collects that evidence by driving a real browser through the merchant's store admin
and the carrier's tracking site, verifies the evidence against the reason-code rules in code,
re-plans when something is missing, decides whether to fight or accept, drafts a response,
**waits for the merchant's approval**, and then submits the approved response on the portal.
It remembers verdicts, so it learns which disputes it keeps losing.

## Components

```mermaid
flowchart LR
  subgraph Browser["Merchant's browser"]
    UI["Web UI: cases, live trace,<br/>approval page, memory"]
  end
  subgraph App["app container (FastAPI + LangGraph)"]
    WEB["web/ routes<br/>login, CSRF, runner"]
    GRAPH["agent/graph.py<br/>LangGraph state machine"]
    LLM["llm.py<br/>per-model pacing + fallback"]
    PW["browser/<br/>Playwright Chromium"]
    SEC["security/<br/>G1–G11"]
  end
  PG[("Postgres 16<br/>checkpoints, events,<br/>memory, audit")]
  NIM["NVIDIA NIM<br/>Nemotron Ultra / Super"]
  OAI["OpenAI<br/>fallback + eval judge"]
  subgraph Sites["Mock sites (WebArena-style, own containers)"]
    SD["ShopDash :8101<br/>store admin"]
    PT["ParcelTrack :8102<br/>carrier"]
    PP["PayPort :8103<br/>processor"]
  end
  UI --> WEB --> GRAPH
  GRAPH --> LLM --> NIM
  LLM -. "429 on every NIM model" .-> OAI
  GRAPH --> PW --> SD & PT & PP
  SEC -. "route filter, action policy,<br/>sanitizer, grounding" .-> PW
  GRAPH <--> PG
```

## The agent graph (`src/disputedesk/agent/graph.py`)

```mermaid
stateDiagram-v2
  [*] --> intake: dispute id
  intake --> recall_memory: dispute read + grounded
  intake --> [*]: intake failed
  recall_memory --> plan: prefs + lessons (F4)
  plan --> execute_steps: Plan v1 (reason model)
  execute_steps --> verify: browser research (F2)
  verify --> replan: evidence missing / contradiction<br/>and replans left (F1)
  replan --> execute_steps: Plan v2..v4
  verify --> decide: satisfied / unsatisfiable /<br/>replans exhausted
  decide --> draft: code decision + LLM rationale
  draft --> output_check: letter + evidence packet
  output_check --> approval: G9 passed
  approval --> submit: approve / edit (F3 interrupt)
  approval --> [*]: reject
  submit --> record: G4 token + exact-form check
  record --> [*]: case features to memory
  note right of record: any node hitting a budget cap (G11)<br/>goes straight to record as budget_exhausted
```

Every node is wrapped (`node()` in `graph.py`) to save the case row, flush trace events to
Postgres for the live UI, and convert `BudgetExceeded` into a clean `budget_exhausted` stop.
State is checkpointed by `AsyncPostgresSaver` after every node, so the approval interrupt
survives a process or container restart: `disputedesk approve <thread_id>` or the web page
resumes it with `Command(resume=...)`.

## One case, step by step

```mermaid
sequenceDiagram
  autonumber
  participant M as Merchant
  participant A as Agent graph
  participant R as Reason model (Ultra, thinking on)
  participant F as Fast model (Ultra, thinking off)
  participant B as Browser (guarded)
  participant P as PayPort / ShopDash / ParcelTrack
  A->>B: open dispute D-0007
  B->>P: GET /disputes/D-0007
  B-->>F: sanitized, PII-masked snapshot
  F-->>A: extracted dispute (grounded in page text)
  A->>R: plan evidence for reason 13.1 + memory lessons
  R-->>A: Plan v1: order, tracking, messages
  loop each plan step
    A->>F: next browser action? (site map + known IDs)
    F-->>B: goto / click / fill / extract
    B->>P: allowlisted GET only (G1–G3)
    B-->>A: grounded evidence (G8)
  end
  A->>A: verify rules in code -> missing tracking #2
  A->>R: revise plan with verifier feedback
  R-->>A: Plan v2 (targets the missing record)
  A->>A: decide in code: fight
  A->>R: rationale, confidence, letter
  A-->>M: approval page (interrupt)
  M->>A: Approve
  A->>B: submit session with one-time permit (G4)
  B->>P: POST /respond (form must equal approved packet)
  P-->>A: confirmation PP-XXXXXXXX
  Note over A,P: later: issuer verdict -> sync-outcomes -> memory lesson
```

## Data model (Postgres, `src/disputedesk/db_schema.sql`)

| Table | What it holds | Written by |
|---|---|---|
| LangGraph checkpoint tables | full agent state per thread (attempt) | `AsyncPostgresSaver` |
| `cases` | one row per dispute: status, latest thread, verified pattern features, decision | graph nodes; `record` (source `verified_evidence`) |
| `run_events` | every trace event (LLM call usage, browser actions + screenshots, plans, guardrails) | `events.py` (PII-masked) |
| `merchant_prefs` | `min_fight_amount` | web memory page / CLI (`merchant_ui`) |
| `case_outcomes` | issuer verdict joined with the case's features | `sync-outcomes` (`portal_outcome`) |
| `customer_profiles` | per-customer dispute history (pseudonymous key) | derived from verdicts (`portal_outcome`) |
| `memory_audit` | every memory write attempt, accepted or rejected, with reason | `MemoryStore._authorize` (G10) |
| `used_approval_tokens` | SHA-256 of spent approval tokens (one-time use) | `approval_token.consume_token` (G4) |

## Why these design choices fit the problem

- **Code decides, the model explains.** Chargeback outcomes hinge on precise rules (dates
  before `opened_at`, 120–365-day windows, address matches). `rules.py` evaluates them
  deterministically; the reason model writes the plan, rationale and letter but cannot change
  the decision (`decider.explain_decision` keeps the code decision and logs
  `guardrail.decision_override` if the model argues otherwise).
- **Self-correction from a verifier, not from the model's own opinion.** The verifier names
  exactly what is missing ("unviewed history page 2", "unfetched tracking PT-…-2"); the
  planner revises from that feedback. The `no_selfcorrect` ablation measures its value.
- **A real browser on realistic, self-hosted sites.** Evidence lives in three separate web
  apps with logins, pagination, two layouts and cross-links, as in WebArena. The model picks
  each action; code enforces what any action may do. Submission is the exception: the
  approved packet is typed by code, so the model never re-types text the merchant approved.
- **Human approval is cryptographic, not a prompt.** The approval token is an HMAC over the
  packet hash, single-use, and the outgoing POST is compared field by field with the approved
  packet at the network layer before it leaves the browser.
- **Memory learns only from trusted signals.** Verdicts come from the processor, preferences
  from the merchant; page text has no write path and the G10 policy rejects free text. This
  is how the agent learns the issuer's unpublished rule (13.1 ≥ $250 needs a signature)
  without being poisonable by a customer message.
- **Provider resilience.** NIM rate limits are per model, so `llm.py` paces each model,
  rotates to the backup model on HTTP 429, and only then to OpenAI, with a per-run cost cap.
  Rate-limited requests are not charged against the run's call budget.
