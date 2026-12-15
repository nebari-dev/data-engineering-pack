SHELL := /bin/bash

ENV_FILE ?= example.env
include $(ENV_FILE)
ifneq ($(ENV_FILE),example.env)
include example.env
endif

export
export PYTHONPATH := $(CURDIR)/src
export PGOPTIONS := -c statement_timeout=$(DB_STATEMENT_TIMEOUT_MS) -c lock_timeout=$(DB_LOCK_TIMEOUT_MS)

UV_SYNC_FLAGS ?= --quiet

STORE_COMMANDS := store-up store-init store-delete store-port-forward dagster-secret \
	source-apply-total-change source-apply-line-change source-reset

.PHONY: setup lint format test integration integration-separate contract-check dagster-image $(STORE_COMMANDS)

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

integration-separate: export INTEGRATION_INSTANCES = 2
integration integration-separate:
	bash scripts/integration.sh

contract-check:
	.venv/bin/python -m contract_delivery check-contract

dagster-image: DAGSTER_IMAGE ?= ukeire-dagster:$(shell git rev-parse --short=12 HEAD)
dagster-image:
	docker build -f deploy/dagster/Dockerfile -t "$(DAGSTER_IMAGE)" \
		--build-arg PYTHON_VERSION="$(PYTHON_VERSION)" --build-arg UV_VERSION="$(UV_VERSION)" .

$(STORE_COMMANDS):
	bash scripts/store.sh $@
