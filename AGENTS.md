# AGENTS.md — standing rules for coding agents (Codex) in this repo

Project: **DisputeDesk**, an agentic chargeback-dispute assistant (CSCI 599 Assignment 4 capstone, due 2026-12-10).
The full specification is in `docs/BUILD_SPEC.md`. Read it before writing code. Build only the phase you are asked to build.

## Hard rules

1. **Do NOT use RocketRide.** Ignore `.rocketride/`, `.claude/rules/rocketride.md` and `.github/copilot-instructions.md`; they are leftovers from a workspace template and do not apply to this project. Never install or import anything RocketRide-related.
2. **Stack is fixed:** Python 3.13, `uv`, LangGraph, `langgraph-checkpoint-postgres`, Playwright (Python, async), FastAPI + Jinja2 + vanilla JS, Postgres 16, OpenAI Python SDK (used for both NVIDIA NIM and OpenAI). No other agent frameworks, no LangChain model wrappers, no React, no vector database.
3. **Secrets:** read keys only from environment variables (`.env`, loaded with python-dotenv). Never print, log, commit or hard-code a key. `.env` is gitignored; keep it that way. Maintain `.env.example` with placeholder values only.
4. **Guardrails are code, not prompts.** Every guardrail in `docs/BUILD_SPEC.md` §8 must be enforced in Python (or at the network/browser layer). System-prompt instructions may be added but never count as the guardrail.
5. **No fake results.** Never hard-code metrics, fabricate traces, or stub an LLM/browser call in code paths used by the evaluation harness, the attack runner or the demo. Unit tests may use fakes; mark them clearly.
6. **Attribution:** if you adapt code from documentation, a tutorial, GitHub or Stack Overflow, add `# Adapted from <URL> — <one-line rationale>` above it.
7. **Keep it readable for a grader.** Type hints, short functions, module docstrings that say what the module does. Prefer explicit code over clever code. Every claimed feature and guardrail must live in the file named in `docs/BUILD_SPEC.md` §3 so the README's Capability-to-Code Map can cite line numbers.
8. **Do not change** the project choice, the 4 claimed features, the models, or the file layout without being asked. If something in the spec is impossible, stop and explain instead of improvising a different design.

## Working agreement

- Always run uv with UV_PROJECT_ENVIRONMENT=$HOME/.venvs/disputedesk (the repo is on iCloud Desktop; a .venv inside it breaks imports).
- Work one phase at a time (see `docs/CODEX_PROMPTS.md`). At the end of a phase: run the phase's acceptance commands, paste their real output in your summary, list files created/changed, and list anything not done. Then stop.
- Run `uv run pytest -q` before declaring a phase done. Tests that need the network/LLM are marked `@pytest.mark.llm` and are skipped unless `RUN_LLM_TESTS=1`.
- Python 3.14 has a decompression bug with the OpenAI SDK here: always use Python 3.13 and send `Accept-Encoding: gzip` (see spec §5).
- Phase 1 data generation: use alphanumeric order, charge, and customer IDs (e.g. `O-10023`, `ch_8f2k`), never bare 13–19 digit numbers, so PII masking cannot alter identifiers.
