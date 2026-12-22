SHELL := /bin/bash

ENV_FILE ?= $(or $(wildcard local.env),example.env)
include $(ENV_FILE)
ifneq ($(ENV_FILE),example.env)
include example.env
endif

export
export PYTHONPATH := $(CURDIR)/src
export PGOPTIONS := -c statement_timeout=$(DB_STATEMENT_TIMEOUT_MS) -c lock_timeout=$(DB_LOCK_TIMEOUT_MS)

UV_SYNC_FLAGS ?= --quiet

STORE_COMMANDS := store-up store-init store-delete store-port-forward airflow-secret \
	source-apply-total-change source-apply-line-change source-reset

.PHONY: setup lint format test integration integration-separate contract-check $(STORE_COMMANDS)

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

$(STORE_COMMANDS):
	bash scripts/store.sh $@
