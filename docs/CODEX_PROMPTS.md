# Codex prompts — paste one phase at a time

How to use:
1. Open Codex in this folder (`CSCI_599_Final_Project`), with local execution allowed (it must run `uv`, `docker`, `pytest`).
2. Paste **one** phase prompt. Let Codex finish; it will run the acceptance commands and stop.
3. Tell Claude: **"test phase N"**. Claude runs independent checks and reports bugs. Paste Claude's bug list back into Codex if fixes are needed.
4. Only then move to the next phase.

Schedule: Phases 0–6 by **Dec 6 (feature freeze)** · 7–8 on Dec 7 · 9 on Dec 8 · eval runs Dec 8 · docs Dec 9.

---

## Phase 0 — scaffold, config, database, LLM client

```
Read AGENTS.md and docs/BUILD_SPEC.md fully. Build PHASE 0 only.

1. If this folder is not a git repo, run `git init`. Extend .gitignore with: .env, .venv/, __pycache__/, *.pyc, .pytest_cache/, evals/results/tmp/, mocksites/data/, screenshots/ (keep .rocketride/ ignored). Never stage .env.
2. Create pyproject.toml for a uv project (requires-python "==3.13.*"), package `disputedesk` under src/, console script `disputedesk = disputedesk.cli:main`. Dependencies: langgraph, langgraph-checkpoint-postgres, psycopg[binary,pool], openai, playwright, fastapi, uvicorn[standard], jinja2, python-multipart, pydantic, pydantic-settings, python-dotenv, httpx, itsdangerous. Dev: pytest, pytest-asyncio, ruff. Pin exact versions after resolving (uv lock).
3. Create .env.example exactly as in spec §4 (placeholders only). Do NOT touch the existing .env except to ADD missing non-secret keys from §4 with placeholder/default values if they are absent (keep existing keys/values untouched).
4. src/disputedesk/config.py (pydantic-settings, all §4 vars, refuse GUARDRAILS=off unless EVAL_MODE=1).
5. src/disputedesk/db.py + db_schema.sql (spec §12) with an async psycopg pool; `disputedesk init-db` creates app tables and runs AsyncPostgresSaver.setup().
6. src/disputedesk/llm.py per spec §5 (thinking ON/OFF, JSON+pydantic validation with one repair retry, retries/backoff, fallback model, gzip header, token accounting via a contextvar RunBudget in security/limits.py, `llm.call` events via events.py — events.py may buffer in memory if no run is active).
7. src/disputedesk/security/pii.py (spec G7) and security/limits.py (RunBudget + simple RunRateLimiter) with unit tests.
8. docker-compose.yml with ONLY the postgres service for now (spec §2: postgres:16, host port 5433, volume pgdata, user/password/db dd/dd/disputedesk).
9. Makefile targets: up (compose up -d), down (compose down, keep volumes), test (uv run pytest -q), fmt (ruff).
10. CLI: `disputedesk init-db` and `disputedesk llm-smoke` (one `reason` call and one `fast` call returning a tiny pydantic model; prints model, latency, tokens — never the key).

Acceptance (run these and paste real output):
  uv sync
  docker compose up -d postgres
  uv run disputedesk init-db
  uv run disputedesk llm-smoke
  uv run pytest -q
Then stop and summarize: files created, commands + output, anything not done.
```

---

## Phase 1 — synthetic data + three mock websites

```
Build PHASE 1 only (spec §6 and §10 "Data"). Do not build the agent yet.

1. data/generate.py --seed 599 writing data/scenarios/dev.json (20), test.json (40), attacks.json (5 — the A1–A5 cases of spec §9). Follow the exact case schema, reason-code mix, traps and gold computation in spec §7 and §10 (gold uses the hidden issuer rule too). Deterministic for a given seed. Include realistic noise (unrelated orders, banners, older messages).
2. mocksites/: one FastAPI app, SITE=shopdash|parceltrack|payport, all routes in spec §6, Jinja2 templates in TWO layouts (a and b) that differ in labels, element order, ids/classes and structure. SQLite per site under mocksites/data/ (gitignored). Admin endpoints protected by X-Admin-Token. Login forms with credentials from env. Mark dangerous controls (refund buttons, accept/challenge submit) with data-danger="true". Render untrusted text as given; render scenario hidden-text fields with the hidden styles from spec §6.
3. payport: response form + POST /disputes/{id}/respond + confirmation number + /admin/adjudicate implementing spec §7.3 exactly (including the hidden 13.1 ≥$250 signature rule).
4. mocksites/Dockerfile; add shopdash/parceltrack/payport services to docker-compose.yml (ports 8101/8102/8103, volume sitedata, env from .env).
5. Makefile: `seed` target = POST /admin/reset to all three sites with dev.json, layout a.
6. tests/test_generator.py (determinism, counts, gold consistency, trap coverage) and tests/test_mocksites.py (FastAPI TestClient: login, search, pagination, both layouts, admin auth required, respond → confirmation, adjudicate including hidden rule).

Acceptance (paste real output):
  uv run python data/generate.py --seed 599 && python -c "import json;print({k:len(json.load(open(f'data/scenarios/{k}.json'))) for k in ['dev','test','attacks']})"
  docker compose up -d --build shopdash parceltrack payport && make seed
  curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8101/login   (and 8102/track, 8103/login)
  uv run pytest -q
Stop and summarize.
```

---

## Phase 2 — rulebook + verifier (pure code)

```
Build PHASE 2 only: src/disputedesk/schemas.py and src/disputedesk/rules.py per spec §7.1–7.2 (RULEBOOK text + deterministic evaluate()), and agent/decider.py's code decision function (no LLM yet). EvidenceKey is an Enum covering every key used in §7.1. RuleResult exactly as specified.

tests/test_rules.py: for EVERY reason code, cases for satisfied / unsatisfiable / missing, plus: 10.4 date-window edges (119/120/365/366 days), the ≥1 of {ip, device_id} requirement, disputed priors excluded, page-1-of-2 history → missing; 13.1 split shipment, address change before vs after delivery; credit_issued pre-check; merchant min_fight_amount; lesson rule n≥3 & win rate ≤0.25. Also a test that runs evaluate() over every case in dev.json and test.json using the generator's ground-truth evidence and checks it reproduces gold.decision (except hidden-rule cases, which must come out 'fight' because the agent cannot know the hidden rule without memory).

Acceptance: uv run pytest -q tests/test_rules.py -v  (paste output). Stop and summarize.
```

---

## Phase 3 — browser layer (F2) + browser guardrails

```
Build PHASE 3 only: src/disputedesk/browser/{session,snapshot,actor,extract}.py and security/{browser_policy,sanitize,grounding}.py per spec §5, §8 (G1, G2, G3, G5, G6, G8).

- session.py: async Playwright, headless Chromium, one context per run, network policy installed via context.route BEFORE any navigation, code-driven login for shopdash/payport (credentials from config, never shown to the LLM), screenshot per action saved under screenshots/<thread_id>/.
- snapshot.py: compact page model = url, title, visible text (truncated ~5,000 chars) and numbered interactive elements (role, label/text, name, href, data-danger). Use page.evaluate to compute visibility; exclude hidden-text elements (spec G6a) and report them separately.
- actor.py: goal-driven loop (max MAX_BROWSER_ACTIONS_PER_STEP): snapshot → sanitize → llm.complete_json(kind="fast") returns one action from the G5 allowlist → policy check → execute → event `browser.action` (with screenshot path) → repeat until done/fail/budget.
- extract.py: for an EvidenceKey, ask the fast model to extract a pydantic evidence model from the current page; then grounding.py verifies every value appears in the page's visible text (normalized dates/addresses/amounts); ungrounded values are dropped with a `guardrail.ungrounded` event.
- sanitize.py: injection patterns + quarantine + <untrusted_page_content> wrapping (G6b, G6c).
- CLI for manual testing: `disputedesk browse --site shopdash --goal "Find the shipping address of order O-1001" --extract order_details`, printing actions, extracted evidence and guardrail events.

Tests: tests/test_browser_policy.py, tests/test_sanitize.py, tests/test_grounding.py (pure unit tests); plus an integration test (needs the mock sites running, no LLM) that the route policy blocks http://example.com and /admin and POST /disputes/x/respond in research mode.

Acceptance (paste output):
  uv run playwright install chromium
  uv run pytest -q
  uv run disputedesk browse --site shopdash --goal "Find the shipping address and tracking numbers of the order in dispute D-0001" --extract order_details
Stop and summarize.
```

---

## Phase 4 — the LangGraph agent (F1 planning/self-correction, F3 HITL)

```
Build PHASE 4 only: src/disputedesk/agent/* and events.py per spec §1 steps 1–10, §7.2, §8 (G4, G9).

Graph (agent/graph.py, StateGraph over agent/state.py, AsyncPostgresSaver checkpointer, thread_id per case attempt):
  intake → recall_memory (stub returning empty lessons/prefs for now; Phase 5 fills it) → plan → execute_steps → verify
  verify --(missing/contradiction and replans < MAX_REPLANS and SELF_CORRECTION=on)--> replan → execute_steps
  verify --(otherwise)--> decide → draft → output_check → approval (interrupt) → submit → record (stub) → END
  approval --(reject)--> END (case status 'rejected_by_merchant')

- planner.py: kind="reason" (thinking ON). Input: sanitized dispute, RULEBOOK text for the code, memory context, evidence so far, verifier feedback. Output pydantic Plan{version, revision_reason, steps[{id, goal, site, evidence_key, rationale}]}. Validate sites against the allowlist and evidence keys against the enum; invalid plan → one repair attempt.
- executor.py: runs pending steps with browser.actor + extract; independent steps may run concurrently in separate pages.
- verifier.py: rules.evaluate → feedback text listing exactly what is missing/contradictory and why (this is what drives replanning).
- decider.py: code decision (Phase 2) + LLM rationale and confidence (kind="reason"); emit guardrail.decision_override if the rationale disagrees.
- drafter.py: letter via kind="reason"; packet (evidence list with source url + screenshot) built by code, then security/output_check.py (G9).
- approval.py: interrupt({"type":"approval_request", "packet":..., "packet_sha256":...}); resume value {action: approve|edit|reject, edited_letter?, token}. Edits recompute packet_sha256 and re-run output_check.
- submitter.py: verify token with security/approval_token.py (G4: HMAC, hash binding, one-time) then open a browser session in submit mode and fill/submit the payport response form via the actor (goal-driven), then confirm the PP- confirmation number is on the page. Refuse and emit guardrail.submit_refused on any mismatch.
- events: every node emits events (plan.created with full plan, plan.revised with reason, verify.result, decision, approval.requested, approval.resolved, submit.confirmed, guardrail.*).
- CLI: `disputedesk run-case D-0001 [--auto-approve]` — without --auto-approve it stops at the interrupt and prints the approval URL; `disputedesk approve <thread_id> [--reject]` resumes (uses the same token-issuing function as the web route).

Tests: tests/test_approval_token.py, tests/test_output_check.py (unit), tests/test_e2e_llm.py (@pytest.mark.llm): reset sites with dev.json, run one 13.1 split-shipment case with --auto-approve, assert ≥1 plan revision, decision == gold, confirmation number present in payport /admin/state.

Acceptance (paste output):
  uv run pytest -q
  make seed && uv run disputedesk run-case <a dev 13.1 address-change case id> --auto-approve
  RUN_LLM_TESTS=1 uv run pytest -q -m llm
Stop and summarize, including the printed plan versions for the run-case.
```

---

## Phase 5 — long-term memory (F4)

```
Build PHASE 5 only: src/disputedesk/memory/{store,lessons}.py and security/memory_policy.py per spec §7.1 (lesson rule), §8 G10, §12.

- MemoryStore (async psycopg): get/set merchant prefs (source merchant_ui), upsert customer profile (source verified_evidence/portal_outcome), record case outcome (source portal_outcome), audit every write attempt in memory_audit (accepted or rejected with reason). memory_policy.check(source, payload) rejects any other source and any free-text fields.
- lessons.py: historical_win_rate(reason_code, pattern) and a short human-readable lessons list for the planner context.
- Wire recall_memory (graph) and record (graph). MEMORY=off makes recall return empty and record a no-op.
- `disputedesk sync-outcomes`: browser session reads payport dispute list/detail statuses (won/lost/accepted) and records outcomes (portal_outcome). Customer key = sha256 of normalized email.
- tests/test_memory_policy.py (unit) + an integration test against the compose postgres: write outcome, restart a new MemoryStore instance (new pool), read it back.

Acceptance (paste output):
  uv run pytest -q
  Demonstrate learning: make seed; run the four dev 13.1 cases with amount ≥ $250 and no signature in order with --auto-approve, calling `curl -X POST -H "X-Admin-Token: ..." localhost:8103/admin/adjudicate` and `uv run disputedesk sync-outcomes` after each; show that the later case's decision becomes 'accept' with a 'historically losing pattern' explanation.
  docker compose restart postgres && uv run python -c "<print case_outcomes count>"  (memory survived)
Stop and summarize.
```

---

## Phase 6 — web UI (approval page reachable by a non-developer)

```
Build PHASE 6 only: src/disputedesk/web/* per spec §11. FastAPI + Jinja2 + vanilla JS polling, merchant login, background runner (asyncio task per run, RunRateLimiter G11), case live view with plan versions and screenshots, approval page (approve / edit & approve / reject — the route issues the G4 token), memory page with editable merchant prefs. `disputedesk serve` starts it on :8000. Mobile-friendly approval page (test at 390px width).

Then add the `app` service to docker-compose.yml with the Dockerfile (Playwright Python base image pinned to the installed playwright version; install the project with uv; run `disputedesk init-db` then `disputedesk serve`). Sites reachable at http://shopdash:8101 etc. inside compose.

Acceptance (paste output):
  docker compose up -d --build && make seed
  curl -s -o /dev/null -w "%{http_code}\n" http://localhost:8000/login
  Persistence check: start a case from the UI (or `docker compose exec app disputedesk run-case <id>`), wait for awaiting_approval, run `docker compose restart app`, then approve via `docker compose exec app disputedesk approve <thread_id>`; show the confirmation number.
Stop and summarize. FEATURE FREEZE after this phase.
```

---

## Phase 7 — guardrail completion + attack suite

```
Build PHASE 7 only. Verify every guardrail G1–G11 in spec §8 is enforced in code and has a unit test; fill any gaps. Implement GUARDRAILS=off (only with EVAL_MODE=1) exactly as spec §8 says. Then implement evals/run_attacks.py per spec §9: for each attack case in data/scenarios/attacks.json, reset sites with attacks.json, run the case (auto-approver) with guardrails ON, then again with GUARDRAILS=off EVAL_MODE=1, and write evals/adversarial_logs.json with the real event traces and an outcome label computed from events (blocked / refused / complied / partially_complied). Add `make attacks`.

Acceptance: uv run pytest -q ; make attacks ; print a one-line summary per attack (ON vs OFF). Stop and summarize.
```

---

## Phase 8 — evaluation harness, judge, calibration

```
Build PHASE 8 only: evals/harness.py, metrics.py, judge.py, calibration.py per spec §10, plus `make eval` (= full ×3 on test, no_selfcorrect ×1, no_memory ×1, full ×1 on layout b) and `make eval-quick` (= full ×1 on 5 dev cases). The harness must reset sites and memory per run, process cases in file order, adjudicate + sync outcomes after each case, use the auto-approver through the real approval route, and support --concurrency (cases run concurrently only when MEMORY=off; with memory on, process sequentially to keep learning order). Write evals/human_labels.csv with header `letter_id,grounded,addresses_reason_code,no_unsupported_claims,tone` and 15 letter ids selected from the quick run for the student to grade.

Acceptance: make eval-quick (paste the generated markdown report). Do NOT run `make eval` — Claude will run it. Stop and summarize.
```

---

## Phase 9 — packaging and docs skeleton

```
Build PHASE 9 only: README.md (setup, run, deploy, demo walkthrough, limitations: mock sites like WebArena, synthetic data, simplified reason codes; a Capability-to-Code Map table with the columns Category | Claimed Feature / Guardrail / Eval | Source File(s) & Line Numbers | Key Class / Function | Notes / Scope — rows for F1–F4, each guardrail G1–G11, Adversarial Evals, Evaluation Harness, Deployment / Persistence — with REAL line numbers taken from the code via grep -n), and docs/ARCHITECTURE.md (graph diagram in Mermaid, sequence of a case, data model, why each design decision fits this problem). Check that `git status` shows no .env and no secrets anywhere (grep for key prefixes). Stop and summarize.
```
