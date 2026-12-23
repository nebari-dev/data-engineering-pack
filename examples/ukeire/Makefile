SHELL := /bin/bash

PYTHON_VERSION ?= $(shell awk '$$1 == "python" {print $$2}' .tool-versions)
UV_VERSION ?= $(shell awk '$$1 == "uv" {print $$2}' .tool-versions)
ENV_FILE ?= $(or $(wildcard local.env),example.env)
include $(ENV_FILE)
ifneq ($(ENV_FILE),example.env)
include example.env
endif

export
export PYTHONPATH := $(CURDIR)/src
export PGOPTIONS := -c statement_timeout=$(DB_STATEMENT_TIMEOUT_MS) -c lock_timeout=$(DB_LOCK_TIMEOUT_MS)

UV_SYNC_FLAGS ?= --quiet
DAGSTER_RELEASE ?= dagster
dagster_image_ref = $${DAGSTER_IMAGE:-ukeire-dagster:$$(git rev-parse --short HEAD)}

STORE_COMMANDS := store-up store-init store-delete store-port-forward airflow-secret dagster-secret \
	source-apply-total-change source-apply-line-change source-reset

.PHONY: setup lint format test test-dagster integration integration-separate contract-check dagster-image $(STORE_COMMANDS)

setup:
	uv sync $(UV_SYNC_FLAGS) --locked --python "$(PYTHON_VERSION)"

lint:
	.venv/bin/ruff check .
	.venv/bin/ruff format --check .
	.venv/bin/mypy
	.venv/bin/sqlfluff lint --config pyproject.toml sql deploy/sql tests/sql
	.venv/bin/shellcheck scripts/*.sh

format:
	.venv/bin/ruff check --fix .
	.venv/bin/ruff format .
	.venv/bin/sqlfluff format --config pyproject.toml sql deploy/sql tests/sql

test:
	.venv/bin/pytest -q -m 'not integration'

test-dagster:
	.venv/bin/pytest -q -m 'dagster and not integration'

integration-separate: export INTEGRATION_INSTANCES = 2
integration integration-separate:
	bash scripts/integration.sh

contract-check:
	.venv/bin/python -m contract_delivery check-contract

.PHONY: dagster-image-ref dagster-image-check dagster-deploy dagster-check
dagster-image-ref:
	@image="$(dagster_image_ref)" && printf '%s\n' "$$image"

dagster-image:
	image="$(dagster_image_ref)" && revision="$$(git rev-parse HEAD)" && \
	docker build -f deploy/dagster/Dockerfile -t "$$image" \
		--label org.opencontainers.image.source=https://github.com/nebari-dev/data-engineering-pack \
		--label org.opencontainers.image.revision="$$revision" \
		--build-arg PYTHON_VERSION="$(PYTHON_VERSION)" --build-arg UV_VERSION="$(UV_VERSION)" .

dagster-image-check: dagster-image
	docker run --rm --network none "$(dagster_image_ref)"

dagster-deploy dagster-check:
	bash scripts/dagster.sh $@

$(STORE_COMMANDS):
	bash scripts/store.sh $@
