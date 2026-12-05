export UV_PROJECT_ENVIRONMENT ?= $(HOME)/.venvs/disputedesk

.PHONY: up down test fmt

up:
	docker compose up -d

down:
	docker compose down

test:
	uv run pytest -q

fmt:
	uv run ruff check --fix .
	uv run ruff format .
