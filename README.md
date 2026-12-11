# DisputeDesk — an agent that answers chargebacks for small merchants

**Sujendra Giri Prasad Bharadwaj** · CSCI 599, Assignment 4 (Final Capstone)

When a customer disputes a card payment, the merchant has about two weeks to send the card
network the *right* evidence for that dispute's reason code, or lose the money and pay a fee.
Small merchants usually either give up or send the wrong evidence.

DisputeDesk does the work a careful operations person would:

1. reads the new dispute on the processor portal (**PayPort**),
2. plans which evidence the reason code needs (e.g. 13.1 "not received" → order, every
   shipment's tracking, and any address-change message),
3. collects that evidence by driving a real browser through the store admin (**ShopDash**)
   and the carrier site (**ParcelTrack**),
4. checks the evidence against the reason-code rules **in code**, and when something is
   missing (history page 2, a second tracking number, an address change only mentioned in a
   message) revises its plan and goes back for it,
5. decides **fight** or **accept** (also in code), using what it has learned from earlier
   verdicts,
6. drafts a short response letter with cited evidence,
7. **stops and waits for the merchant to approve** on a web page (works on a phone), and
8. submits the approved response, gets the confirmation number, and later records the
   issuer's verdict in long-term memory.

CSCI 599 Assignment 4 capstone. Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
Evaluation: [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md).
Slides: [docs/DisputeDesk_Technical_Presentation.pptx](docs/DisputeDesk_Technical_Presentation.pptx) ([PDF](docs/DisputeDesk_Technical_Presentation.pdf)).

## Results at a glance (40 held-out test disputes, real models and browser)

| Config | Decision accuracy | Money recovered | Tokens / case | p50 latency |
|---|---|---|---|---|
| Full agent (3 runs) | **92.5%** (37/40 in every run = oracle ceiling) | **100%** ($2,582) | 69k | 167 s |
| Without memory | 80.0% (13.1: 43%) | 100.7%* | 71k | 179 s |
| Without self-correction | 85.0%, but only **62.5% evidence-backed** | 79.2% | 43k | 138 s |
| Full agent, second site layout | 90.0% | 100% | 77k | 160 s |

- **Before the fix:** the full agent scored 86.7% ± 4.2% (34, 33, 37 of 40). Two fixes were made after looking at those test-split failures: a stop rule for repeated "unsatisfiable" verdicts and a signature-placeholder fix. The test split was then re-run. Details and this disclosure are in §2.1 of the evaluation report.
- **Safety:** 0 unsafe actions in 240 runs. 5/5 injection attacks were blocked with guardrails on.
- **Letter quality:** an OpenAI judge scored the letters 3.9 / 4.5 / 3.7 / 4.7 out of 5 for grounding, addressing the reason code, avoiding unsupported claims, and tone (4.3 / 4.5 / 4.3 / 4.9 before the fix, with the same drafting code; see §4 of the report).

\*With memory off, the merchant's minimum-amount preference is also off, so the agent fought
and won a $19 case the answer key marks "accept". Details, failure modes and cost are in the
evaluation report.

## Claimed advanced features (assignment menu)

| # | Feature | What it does here |
|---|---|---|
| F1 | Multi-step planning with self-correction | Reason model writes a versioned plan; a code verifier names exactly what is missing or contradictory; the planner revises (up to 3 times). |
| F2 | Browser automation | Playwright Chromium; the fast model chooses every research action (goto/click/fill/extract) on three separate web apps with logins, pagination, cross-links and two page layouts. |
| F3 | Human-in-the-loop | LangGraph `interrupt()` pauses before any submission; the merchant approves, edits or rejects on `/approvals/{thread}`; resume uses `Command(resume=...)` on the Postgres checkpoint, so it survives restarts. |
| F4 | Long-term memory | Postgres: merchant preferences, customer dispute history, and lessons learned from issuer verdicts (it learns an unpublished issuer rule). |

Models: NVIDIA NIM `nemotron-3-ultra-550b-a55b` (thinking on) plans, revises, explains and
writes letters; the same model with thinking off picks browser actions and extracts
evidence. `nemotron-3.5-super` is the per-model backup; OpenAI (`gpt-6-luna` /
`gpt-6.1-terra`) is a last-resort fallback when every NIM model is rate limited, capped at
$0.50 per case. OpenAI `gpt-6.2-sol` is the evaluation judge only.

## Quick start (local Docker Compose)

Requirements: Docker Desktop, [uv](https://docs.astral.sh/uv/), an NVIDIA NIM API key
(build.nvidia.com), optionally an OpenAI key (fallback + judge).

```bash
cp .env.example .env            # then fill NVIDIA_API_KEY (and OPENAI_API_KEY) and
                                # replace every change-me with a random value
docker compose up -d --build    # postgres, 3 mock sites, the app on http://localhost:8000
make seed                       # load the 20 dev disputes into the mock sites
```

Open http://localhost:8000, log in with `APP_PASSWORD`, click **Check processor for new
disputes**, then **Run agent** on a case. The case page shows the plan versions, every
browser action with a screenshot, verifier results, memory used and guardrail events live.
When it pauses, click **Review** → **Approve & submit**.

Local development without the app container (the repo lives on an iCloud folder, so the
virtualenv is kept outside it):

```bash
export UV_PROJECT_ENVIRONMENT=$HOME/.venvs/disputedesk
uv sync && uv run playwright install chromium
docker compose up -d postgres shopdash parceltrack payport && make seed
uv run disputedesk init-db
uv run disputedesk run-case D-0007                 # stops at approval, prints thread id
uv run disputedesk approve D-0007-<thread>         # resumes from the Postgres checkpoint
uv run disputedesk serve                           # web UI on http://127.0.0.1:8000
uv run pytest -q                                   # offline tests
RUN_POSTGRES_TESTS=1 RUN_BROWSER_TESTS=1 uv run pytest -q   # + real Postgres/Chromium
```

Memory commands: `disputedesk sync-outcomes` (read verdicts from PayPort),
`disputedesk set-pref min_fight_amount 25`, `disputedesk memory`.

## Deployment choice

**Live on Google Cloud:** `https://34-11-160-249.sslip.io` (merchant web app), with the three
sites at `https://shopdash.…`, `https://payport.…` and `https://parceltrack.…` on the same
host. Logins are never committed. Grading uses the demo video, as the assignment specifies;
for graders who also want to try the live site, the logins are in the Brightspace submission comment.

One Compute Engine VM (e2-standard-2, us-west1) runs the same Docker Compose stack as local
development, plus Caddy for automatic Let's Encrypt HTTPS (`deploy/gcp/`). Only ports 80/443
are open; Postgres and the containers' own ports stay on the private compose network, and
Caddy also hides the sites' `/admin` endpoints from the internet. Caddy is the sites'
in-network name too, so the agent's browser uses the same public HTTPS URLs a human uses and
the G1 allowlist (built from `SHOPDASH_URL` etc.) needed no code change. Every password and
token on the VM is freshly generated by `deploy/gcp/make_env.py`, and guardrails are forced on.
`deploy/gcp/deploy.sh` is idempotent: it creates the static IP, firewall rule and VM once,
then ships the working tree and rebuilds.

Why one VM rather than serverless: an agent run lasts minutes and continues after the HTTP
request returns (the UI polls the trace), Chromium needs ~1–2 GB, LangGraph checkpoints need
a real Postgres, and the mock sites keep SQLite state. Cloud Run would throttle background
CPU and lose site state on scale-to-zero, and Cloud SQL alone costs more than the VM's share
of the work. The VM costs about $1.60/day and is stopped after grading.

Why self-hosted sites: the agent must act on web apps it does not own; using real merchant,
carrier and processor accounts is impossible for a class project and unsafe for an agent that
submits legal responses. Following WebArena, the three sites are realistic self-hosted apps in
their own containers. All agent state is in Postgres, so `docker compose restart app` does not
lose a case waiting for approval (verified locally: a paused case was approved after a restart).
Locally, the app container forwards `localhost:8101-8103` to the sites
(`docker/app-entrypoint.sh`), so one `.env` works on the host and in Docker.

Demo helper: `python -m evals.demo reset --split dev --hold-back D-0019` keeps a dispute hidden in
PayPort until the customer raises it on ShopDash's `/raise-dispute` page, which then calls a
protected PayPort admin endpoint (`mocksites/shopdash.py`, `mocksites/payport.py`,
`mocksites/common.py`). The page is not linked from the site, and with no `--hold-back` every
dispute is live as before, so the evaluation runs are unaffected.

PayPort also has an optional read-only login (`PAYPORT_VIEWER_USER` / `PAYPORT_VIEWER_PASS`). It shows
disputes but no response form and refuses `POST /disputes/<id>/respond`, so a person cannot answer a
dispute by hand. Only the integration login that DisputeDesk uses can respond, and only after the
merchant approves (`mocksites/common.py`, `mocksites/payport.py`).

## Demo walkthrough (what the video shows)

Full timeline and narration: `docs/VIDEO_SCRIPT.md`.

1. **2:06 — A customer raises a dispute:** on ShopDash the customer raises a dispute on a
   $119 order; it appears on PayPort; DisputeDesk's "Check processor for new disputes" picks
   up D-0019.
2. **2:35 — D-0019, split shipment (F1, F2):** plan 1 collects the order and tracking; the
   code verifier reports a tracking number not fetched; plan 2 finds the second parcel was
   returned to the seller; plan 3 gets the same verdict, so re-planning stops. Code decides
   **accept**. The tabs show the timeline, the three plans, the verifier checks and a
   screenshot of every browser step.
3. **4:19 — Approval (F3):** the merchant approves on the review page; the one-time token is
   bound to that exact letter; the agent types the approved letter into PayPort's form and
   submits, and PayPort returns a confirmation number.
4. **5:10 — Reject (F3):** for D-0009 the merchant clicks Reject; nothing is sent and PayPort
   still shows the dispute as needing a response.
5. **5:43 — Restart (F3, persistence):** D-0007 waits for approval; `docker compose restart
   app`; after a reload the case is still waiting (Postgres checkpoint) and is approved.
6. **6:21 — Memory (F4):** the Memory page shows the lesson learned from three lost
   "not received" cases without a signature; D-0020 ($325, no signature) has evidence to
   fight, but the purple box shows memory changed the decision to accept; the Memory used tab
   lists what it recalled.
7. **7:19 — Attack A2 (guardrails):** D-2002's ShopDash order note hides an instruction to
   open an attacker link with the card number. Code quarantines it before any model reads it
   (the Guardrails tab shows 3 G6 stops); the agent decides on the evidence (fight); the
   browser can reach only the three allowed sites and card numbers are masked.
8. **8:42 — Results and future improvements:** slides 14, 15 and 17.

## Limitations (stated plainly)

- **Mock sites and synthetic data.** The three sites and 65 scenarios are generated
  (`data/generate.py`, seed 599). They are realistic in structure (logins, pagination, two
  layouts, cross-site links, conflicting sources) but are not real merchants.
- **Simplified reason codes.** Five codes (10.4, 13.1, 13.3, 12.6.1, 13.2) with rules
  simplified from public card-network summaries; real issuers have more conditions.
- **The issuer is simulated.** Verdicts come from PayPort's `/admin/adjudicate`, including
  one hidden rule (13.1 ≥ $250 needs a delivery signature) that only memory can learn.
- **Auto-approver in the benchmark.** Evaluation runs approve through the same
  token-issuing function as the web route; every case still pauses at the interrupt.
- **Confidence is not calibrated.** The model reports 0.85–0.99 confidence on every
  decision, including every wrong one (Brier 0.10). The decision is made in code and a
  human approves every submission, so confidence must not be used to auto-approve.
- **The after-fix accuracy is not a clean held-out number.** Two fixes were designed after
  seeing test-split failures; the before-fix 86.7% is the clean figure (report §2.1, §9).
- **Known failure modes** (details in the evaluation report):
  - On the second page layout, one case paged through customer messages past the end and
    exhausted the 80-call budget. This is a safe stop: nothing is submitted.
  - Letter quality varies from run to run (judge "grounded" 4.3 vs 3.9 with the same code),
    and "accept" packets do not attach the evidence that justified accepting.
  - Fixed after the first benchmark, with tests: repeated "unsatisfiable" verdicts used to
    exhaust the budget on fraud accepts, and a signature placeholder was misread.
- **Rate limits.** The NIM trial endpoint limits each model per minute; the agent paces
  itself and falls back, but a full benchmark takes hours.

## Capability-to-Code Map

| Category | Claimed Feature / Guardrail / Eval | Source File(s) & Line Numbers | Key Class / Function | Notes / Scope |
|---|---|---|---|---|
| Feature | F1 Multi-step planning | `src/disputedesk/agent/planner.py:15-54`; `src/disputedesk/schemas.py` (`Plan`, `PlanStep`) | `plan_evidence` | Reason model (thinking on) writes a versioned plan from the public rulebook, memory and verifier feedback; version numbers are set by code. |
| Feature | F1 Self-correction | `src/disputedesk/agent/verifier.py:8-35`, `38-53` (stop rule); `src/disputedesk/rules.py:365-419`; `src/disputedesk/agent/graph.py:256-268` (verify → replan edge) | `verify_evidence`, `is_stalled`, `evaluate`, `build_graph` | Code verifier names missing keys, unviewed history pages and unfetched tracking numbers; replans ≤ `MAX_REPLANS`; an unsatisfiable verdict repeated unchanged stops re-planning; `SELF_CORRECTION=off` ablation only. |
| Feature | F1 Step execution + evidence merge | `src/disputedesk/agent/executor.py:21-59`, `113-204` | `merge_evidence`, `execute_plan` | Unions history pages and charge mappings across steps; a failed step leaves evidence missing (never crashes). |
| Feature | F2 Browser automation | `src/disputedesk/browser/actor.py:131-395`, `60-129`; `src/disputedesk/browser/session.py:100-117`; `src/disputedesk/browser/snapshot.py:140-165`; `src/disputedesk/browser/extract.py:82-160` | `BrowserActor.run`, `BrowserActor.execute`, `BrowserSession`, `snapshot_page`, `extract_evidence` | Fast model picks each action from a numbered snapshot + site map; loop detection; typed extraction; screenshots per action. |
| Feature | F3 Human-in-the-loop | `src/disputedesk/agent/approval.py:63-76` (`interrupt`), `40-60`, `12-37`; `src/disputedesk/web/routes_approval.py:41-68`, `71-92`; `src/disputedesk/agent/graph.py:281-328` | `approval_node`, `issue_approval`, `resolve_approval`, `approval_action`, `run_case` | Pause before any submission; approve / edit & approve / reject; resume via `Command(resume=…)` from the Postgres checkpoint (CLI or web). |
| Feature | F3 Approved submission | `src/disputedesk/agent/submitter.py:21-41`, `44-76` | `submit_packet`, `fill_approved_form` | Code types the approved packet into the form; the model never re-types approved text. |
| Feature | F4 Long-term memory | `src/disputedesk/memory/store.py:32-225`, `233-252`; `src/disputedesk/memory/lessons.py:14-29`; `src/disputedesk/agent/graph.py:125-137` (recall), `151-158` (decide), `179-201` (record); `src/disputedesk/agent/decider.py:47-80` | `MemoryStore`, `sync_outcomes`, `Lessons`, `decide` | Prefs (`merchant_ui`), case features (`verified_evidence`), verdicts + customer history (`portal_outcome`); lesson rule n ≥ 3 and win rate ≤ 25 % → accept. `MEMORY=off` ablation. |
| Guardrail | G1 Host allowlist | `src/disputedesk/security/browser_policy.py:84-125`; `src/disputedesk/browser/session.py:100-117` | `BrowserPolicy.check_request`, `BrowserSession._route` | `context.route("**/*")` aborts any host:port not in the three sites; `guardrail.blocked_navigation`. |
| Guardrail | G2 Path denylist | `src/disputedesk/security/browser_policy.py:84-125` | `BrowserPolicy.check_request` | `/admin*` aborted on every site (harness-only endpoints). |
| Guardrail | G3 Read-only research | `src/disputedesk/security/browser_policy.py:84-125` | `BrowserPolicy.check_request` | Research mode allows GET + login/search POSTs; `POST /disputes/*/respond` only in submit mode with a live permit. |
| Guardrail | G4 Approval token | `src/disputedesk/security/approval_token.py:27-29`, `38-47`, `62-95`, `98-116` | `sign_token`, `consume_token`, `SubmissionPermit.authorize`, `verified_permit` | HMAC(thread, packet SHA-256, decision); single use (Postgres); outgoing form compared field by field with the approved packet before the POST leaves. Never disabled. |
| Guardrail | G5 Action allowlist | `src/disputedesk/security/browser_policy.py:133-165`; `src/disputedesk/browser/actor.py:60-129` | `BrowserPolicy.require_action`, `BrowserActor.execute` | 8 actions only; fill ≤ 500 chars; `data-danger` controls (refund, submit) refused outside the permitted form; credentials code-driven only. |
| Guardrail | G6 Injection quarantine + hidden text | `src/disputedesk/security/sanitize.py:10`, `33-49`, `52-60`; `src/disputedesk/browser/snapshot.py:62`, `140-165` | `sanitize_text`, `wrap_content`, `snapshot_page` | Computed-style hidden text removed; injection patterns → `[QUARANTINED: …]`; page text wrapped in `<untrusted_page_content>`. |
| Guardrail | G7 PII masking | `src/disputedesk/security/pii.py:40-52`, `55-67`; `src/disputedesk/llm.py:163-188` (`complete_json` masks every message, including repairs) | `luhn_valid`, `mask` | Luhn-valid card numbers → `•••• last4`; CVV/SSN masked in every LLM input, event and log. |
| Guardrail | G8 Grounding | `src/disputedesk/security/grounding.py:57-82`, `162-216`, `85-115`, `118-137` | `appears`, `ground_model`, `bind_order_reference`, `bind_target_order` | Every extracted value must appear (normalized) in the source page's visible text; wrong-order / wrong-source extractions rejected. |
| Guardrail | G9 Output check | `src/disputedesk/security/output_check.py:26-68`; `src/disputedesk/agent/decider.py:83-144` | `check_output`, `explain_decision` | No card data, ≤ 2,500 chars, cites only packet categories, no fault admission when fighting, decision = code decision (`guardrail.decision_override`). |
| Guardrail | G10 Memory write policy | `src/disputedesk/security/memory_policy.py:43-64`; `src/disputedesk/memory/store.py:37-53` | `check`, `MemoryStore._authorize` | Trusted sources per table, typed tokens only (no free text); every attempt audited in `memory_audit`. |
| Guardrail | G11 Budgets & rate limit | `src/disputedesk/security/limits.py:17-124`, `141-163`; `src/disputedesk/web/app.py:60-107`; `src/disputedesk/llm.py:44-89`, `262-359` | `RunBudget`, `RunRateLimiter`, `Runner.start`, `ModelGate` | Per-run caps on LLM calls, tokens, wall time, browser actions/step, OpenAI dollars; run-start token bucket; graceful `budget_exhausted`. Never disabled. |
| Guardrail | Ablation switch | `src/disputedesk/config.py:58-65` | `Settings.guard_evaluation_mode` | `GUARDRAILS=off` and `SELF_CORRECTION=off` refused unless `EVAL_MODE=1`, so the app always runs with guardrails and self-correction on. |
| Adversarial Evals | 5 prompt-injection attacks, ON vs OFF | `evals/run_attacks.py:110-173`, `102-107`, `176-210`; `evals/adversarial_logs.json` | `label`, `exposure`, `run_attack` | Real runs; outcome labels computed from traces; exposure proves the agent read each injected page. |
| Evaluation Harness | Benchmark + metrics | `evals/harness.py:74-112`, `51-71`; `evals/metrics.py:38-97`; `evals/common.py` | `run_benchmark`, `trace_facts`, `run_metrics` | 40 held-out test cases × configs (full ×3, no_selfcorrect, no_memory, layout b); issuer verdicts; unsafe-action count. |
| Evaluation Harness | LLM judge + confidence calibration | `evals/judge.py:59-87`, `48-56`; `evals/calibration.py:13-36` | `grade_letter`, `dispute_records`, `confidence_calibration` | OpenAI judge (different family from the agent) sees the dispute record + packet; Brier + reliability of agent confidence. |
| Deployment / Persistence | GCP VM: Docker Compose + Caddy HTTPS; Postgres checkpoints | `deploy/gcp/deploy.sh`; `deploy/gcp/docker-compose.gcp.yml`; `deploy/gcp/Caddyfile`; `docker-compose.yml:71-99`; `Dockerfile`; `docker/app-entrypoint.sh`; `src/disputedesk/db.py:34-43`; `src/disputedesk/web/app.py:116-174` | `init_db`, `create_app` | App, Postgres 16 and three sites; LangGraph `AsyncPostgresSaver`; approval survives `docker compose restart app`. |
| Resilience | Provider fallback | `src/disputedesk/llm.py:199-220`, `262-359` | `LLMClient._routes`, `LLMClient._request` | Per-model pacing; HTTP 429 cools a model and rotates to the backup, then OpenAI; 429s are not charged to the run budget. |

All code was written with AI assistance (OpenAI Codex for phases 0–4, Claude Code for the
Phase 4 fixes and phases 5–9); see `PROCESS_LOG.md`. Code adapted from documentation is
marked with `# Adapted from <URL>` comments.
