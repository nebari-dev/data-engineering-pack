SHELL := /bin/bash

STORE_NAMESPACE ?= reliability-demo
UV ?= uv
VENV ?= .venv
PYTHON ?= python3
NODE ?= node
VENV_PYTHON ?= $(PYTHON)
BEAUTYSH ?= $(VENV)/bin/beautysh
SQLFLUFF ?= $(VENV)/bin/sqlfluff
YAMLLINT ?= $(VENV)/bin/yamllint
SHELLCHECK ?= $(VENV)/bin/shellcheck
YAMLLINT_CONFIG ?= {extends: default, rules: {document-start: disable, truthy: disable}}
export STORE_NAMESPACE
export KUBE_CONTEXT
export CONFIRM

.PHONY: setup format lint store-up load-baseline simulate-bad simulate-good status dashboard-render dashboard-serve store-delete

setup:
	@command -v "$(UV)" >/dev/null || { printf 'Install uv to create local tool environment.\n' >&2; exit 1; }
	@$(UV) venv "$(VENV)" --python "$(VENV_PYTHON)" --allow-existing
	@$(UV) pip install --python "$(VENV)/bin/python" --group dev

format:
	@test -x "$(BEAUTYSH)" || { printf 'Run make setup to install Beautysh.\n' >&2; exit 1; }
	@test -x "$(SQLFLUFF)" || { printf 'Run make setup to install SQLFluff.\n' >&2; exit 1; }
	@$(BEAUTYSH) --indent-size 2 scripts/*.sh
	@$(SQLFLUFF) fix --config pyproject.toml sql

lint:
	@bash -n scripts/*.sh
	@$(PYTHON) -c 'import ast, pathlib; [ast.parse(path.read_text(), filename=str(path)) for path in pathlib.Path("scripts").glob("*.py")]'
	@$(NODE) --check dashboard/app.js
	@test -x "$(BEAUTYSH)" || { printf 'Run make setup to install Beautysh.\n' >&2; exit 1; }
	@test -x "$(YAMLLINT)" || { printf 'Run make setup to install Yamllint.\n' >&2; exit 1; }
	@test -x "$(SHELLCHECK)" || { printf 'Run make setup to install ShellCheck.\n' >&2; exit 1; }
	@test -x "$(SQLFLUFF)" || { printf 'Run make setup to install SQLFluff.\n' >&2; exit 1; }
	@$(BEAUTYSH) --check --indent-size 2 scripts/*.sh
	@$(SHELLCHECK) scripts/*.sh
	@$(YAMLLINT) -d '$(YAMLLINT_CONFIG)' deploy/*.yaml
	@$(SQLFLUFF) lint --config pyproject.toml sql

store-up:
	@bash scripts/store.sh up

load-baseline: store-up
	@bash scripts/store.sh load-baseline
	@$(PYTHON) scripts/render_dashboard.py

simulate-bad:
	@bash scripts/store.sh simulate-bad
	@$(PYTHON) scripts/render_dashboard.py

simulate-good:
	@bash scripts/store.sh simulate-good
	@$(PYTHON) scripts/render_dashboard.py

status:
	@bash scripts/store.sh status

dashboard-render:
	@$(PYTHON) scripts/render_dashboard.py

dashboard-serve:
	@$(PYTHON) -m http.server 8042 --directory dashboard

store-delete:
	@bash scripts/store.sh delete
