.PHONY: help install install-py install-web migrate api web worker bootstrap dry-run test test-live lint lint-py lint-web typecheck clean

help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-15s %s\n", $$1, $$2}'

install: install-py install-web ## Install Python and JS dependencies

install-py: ## Create venv and install Python deps (editable + dev extras)
	uv venv --python 3.12
	uv pip install -e ".[dev]"

install-web: ## Install JS deps with pnpm
	cd web && pnpm install

migrate: ## Apply Alembic migrations to the local SQLite DB
	uv run alembic upgrade head

api: ## Run the FastAPI dev server on :8000
	uv run uvicorn api.main:app --reload

web: ## Run the Vite dev server on :5173
	cd web && pnpm dev

worker: ## Run the nightly worker once
	uv run python -m worker.main

bootstrap: ## Bootstrap the worker so today's queue is populated
	uv run python -m worker.main --bootstrap

dry-run: ## Show what the worker would do without writing to the DB
	uv run python -m worker.main --dry-run

test: ## Run unit + integration tests (ollama/Supabase mocked)
	uv run pytest

test-live: ## Run live-network tests (hits real ollama / Supabase)
	uv run pytest -m live

lint: lint-py lint-web ## Lint Python and JS

lint-py: ## Ruff lint
	uv run ruff check .

lint-web: ## ESLint the web app
	cd web && pnpm lint

typecheck: ## tsc build (no emit) for the web app
	cd web && pnpm exec tsc -b

build-web: ## Production build of the web app
	cd web && pnpm build

clean: ## Remove build artifacts and caches
	rm -rf web/dist
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	find . -type d -name .pytest_cache -prune -exec rm -rf {} +
	find . -type d -name .ruff_cache -prune -exec rm -rf {} +
