export UV_PROJECT_ENVIRONMENT ?= $(HOME)/.venvs/disputedesk

.PHONY: up down seed test fmt

up:
	docker compose up -d

down:
	docker compose down

seed:
	uv run python -m mocksites.common seed

test:
	uv run pytest -q

fmt:
	uv run ruff check --fix .
	uv run ruff format .

# Evaluation (real NIM + browser; sequential when memory is on). See evals/harness.py.
EVAL = PYTHONPATH=. uv run python -m evals.harness

eval-quick:
	$(EVAL) --split dev --runs 1 --config full --limit 5

eval:
	$(EVAL) --split test --runs 3 --config full
	$(EVAL) --split test --runs 1 --config no_selfcorrect --concurrency 2
	$(EVAL) --split test --runs 1 --config no_memory --concurrency 2
	$(EVAL) --split test --runs 1 --config full --layout b

attacks:
	PYTHONPATH=. uv run python evals/run_attacks.py

serve:
	uv run disputedesk serve

.PHONY: eval-quick eval attacks serve
