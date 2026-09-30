SHELL := /bin/bash

ENV_FILE ?= example.env
include $(ENV_FILE)
ifneq ($(ENV_FILE),example.env)
include example.env
endif

export
export PYTHONPATH := $(CURDIR)/src

UV_SYNC_FLAGS ?= --quiet

CLUSTER_MODES := image-load store-up store-init store-delete dag-bootstrap dag-deploy \
	airflow-run airflow-identity-rotate source-apply-total-change source-apply-line-change source-reset

.PHONY: setup lint format test prepare-source integration integration-separate contract-check image
.PHONY: $(CLUSTER_MODES)

setup:
	uv sync $(UV_SYNC_FLAGS) --locked --python "$(PYTHON_VERSION)"

lint:
	.venv/bin/ruff check src dags scripts/*.py tests
	.venv/bin/ruff format --check src dags scripts/*.py tests
	.venv/bin/mypy
	.venv/bin/sqlfluff lint --config pyproject.toml sql deploy/sql tests/sql
	.venv/bin/shellcheck scripts/*.sh

format:
	.venv/bin/ruff check --fix src dags scripts/*.py tests
	.venv/bin/ruff format src dags scripts/*.py tests
	.venv/bin/sqlfluff format --config pyproject.toml sql deploy/sql tests/sql

test:
	.venv/bin/pytest -q -m 'not integration'

prepare-source:
	bash scripts/postgres.sh prepare-source

integration:
	bash scripts/postgres.sh integration

integration-separate:
	INTEGRATION_INSTANCES=2 bash scripts/postgres.sh integration

contract-check:
	.venv/bin/python -m contract_delivery check-contract

image: contract-check
	docker build --build-arg PYTHON_VERSION="$(PYTHON_VERSION)" --build-arg UV_VERSION="$(UV_VERSION)" -t "$(APP_IMAGE)" .

$(CLUSTER_MODES):
	bash scripts/cluster.sh $@

include deploy/cluster.mk
include deploy/ports.mk
