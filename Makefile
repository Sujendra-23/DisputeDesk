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
