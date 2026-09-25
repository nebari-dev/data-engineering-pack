SHELL := /bin/bash

ENV_FILE ?= example.env
include $(ENV_FILE)
ifneq ($(ENV_FILE),example.env)
include example.env
endif

export
export PYTHONPATH := $(CURDIR)/src

REPORTING_MONTH ?= 1995-09
CANDIDATE_REVISION ?= 0
EXPECTED_REVISION ?= null

.PHONY: setup lint format test prepare-source integration integration-separate contract-check image image-load store-up store-init store-delete dag-bootstrap dag-deploy
.PHONY: airflow-run airflow-original airflow-order-total-updated airflow-order-total-and-items-updated

setup:
	uv sync --locked --python "$(PYTHON_VERSION)"

lint:
	.venv/bin/ruff check src dags scripts/*.py tests
	.venv/bin/ruff format --check src dags scripts/*.py tests
	.venv/bin/sqlfluff lint --config pyproject.toml sql tests/sql
	bash -n scripts/*.sh

format:
	.venv/bin/ruff check --fix src dags scripts/*.py tests
	.venv/bin/ruff format src dags scripts/*.py tests
	.venv/bin/sqlfluff format --config pyproject.toml sql tests/sql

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

image-load:
	bash scripts/cluster.sh image-load

store-up:
	bash scripts/cluster.sh store-up

store-init:
	bash scripts/cluster.sh store-init

store-delete:
	bash scripts/cluster.sh store-delete

dag-bootstrap:
	bash scripts/cluster.sh dag-bootstrap

dag-deploy:
	bash scripts/cluster.sh dag-deploy

airflow-run:
	@bash scripts/airflow-run.sh

airflow-original:
	@$(MAKE) --no-print-directory airflow-run CANDIDATE_REVISION=0 EXPECTED_REVISION=null

airflow-order-total-updated:
	@$(MAKE) --no-print-directory airflow-run CANDIDATE_REVISION=1 EXPECTED_REVISION=0

airflow-order-total-and-items-updated:
	@$(MAKE) --no-print-directory airflow-run CANDIDATE_REVISION=2 EXPECTED_REVISION=0
