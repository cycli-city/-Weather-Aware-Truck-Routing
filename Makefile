# Common development tasks. Run `make` for the list.
.DEFAULT_GOAL := help
SHELL := /bin/bash

BACKEND := backend
FRONTEND := frontend

.PHONY: help install dev backend frontend lint format test e2e check schema fixtures docker

help: ## Show this help
	@grep -E '^[a-z0-9-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-10s\033[0m %s\n", $$1, $$2}'

install: ## Install backend and frontend dependencies from the lockfiles
	cd $(BACKEND) && uv sync --frozen
	cd $(FRONTEND) && npm ci

backend: ## Run the API on http://127.0.0.1:8000 (development settings)
	cd $(BACKEND) && DJANGO_DEBUG=1 uv run python manage.py runserver 127.0.0.1:8000

frontend: ## Run the app on http://127.0.0.1:5173 (proxies /api to the backend)
	cd $(FRONTEND) && npm run dev -- --host 127.0.0.1

dev: ## Run backend and frontend together (Ctrl-C stops both)
	@trap 'kill 0' INT TERM EXIT; $(MAKE) --no-print-directory backend & $(MAKE) --no-print-directory frontend & wait

lint: ## Check formatting, lint and type-check everything
	cd $(BACKEND) && uv run ruff format --check . && uv run ruff check . && uv run mypy .
	cd $(FRONTEND) && npm run format:check && npm run lint && npm run typecheck

format: ## Apply formatters and safe lint fixes
	cd $(BACKEND) && uv run ruff format . && uv run ruff check --fix .
	cd $(FRONTEND) && npm run format

test: ## Backend tests (with coverage) and frontend unit/component tests
	cd $(BACKEND) && uv run pytest --cov
	cd $(FRONTEND) && npm test

e2e: ## End-to-end tests against the production build (recorded API fixtures)
	cd $(FRONTEND) && npm run e2e

check: lint test e2e ## Everything CI runs except the container build

schema: ## Regenerate the OpenAPI schema and the frontend's API types
	cd $(BACKEND) && DJANGO_SECRET_KEY=schema-only uv run python manage.py spectacular --file openapi.yaml --validate --fail-on-warn
	cd $(FRONTEND) && npm run gen:api

fixtures: ## Re-export the demo fixtures used by frontend tests (needs network for routing)
	cd $(BACKEND) && DJANGO_SECRET_KEY=fixtures-only uv run python manage.py export_demo_fixtures --out ../$(FRONTEND)/e2e/fixtures

docker: ## Build the production image
	docker build --tag weather-aware-truck-routing:local .
