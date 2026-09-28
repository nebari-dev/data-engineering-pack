# Development

All commands run from examples/ukeire. Local work needs uv and Docker, no cluster.

## Setup

```bash
cp example.env local.env   # skip if it already exists
make ENV_FILE=local.env setup
```

Creates .venv from uv.lock with Python PYTHON_VERSION. Tool and image versions are Make parameters in example.env.

## Checks

| Command | Runs |
|---|---|
| `make ENV_FILE=local.env lint` | ruff, ruff format check, mypy, sqlfluff and shellcheck |
| `make ENV_FILE=local.env format` | ruff fixes and formatting, sqlfluff formatting |
| `make ENV_FILE=local.env test` | unit tests, no database |
| `make ENV_FILE=local.env integration` | integration tests against one disposable Postgres container holding source and target |
| `make ENV_FILE=local.env integration-separate` | same tests with source and target in two containers |
| `make ENV_FILE=local.env contract-check` | loads and validates contracts/orders.yaml |
| `make ENV_FILE=local.env image` | contract check, then application image APP_IMAGE |

Integration targets restore data/tpch-slice.dump, prepare source schemas, provision roles and run tests marked integration. Containers stop on exit.

## Tests

| File | Covers |
|---|---|
| test_contract.py | contract loading, rule requirements, request validation |
| test_lineage.py | lineage events, effect flags, held exit code and termination message |
| test_deployment.py | DAG request template, DAG mount and worker verification, initialization guards |
| test_store_reset.py | store scope checks, confirmed deletion of named resources only |
| test_publication.py | end to end gate behavior on real databases: binding, reuse, hold, correction, ordering, locking, grants |

## Source data

data/tpch-slice.dump holds a TPC H slice in schema tpch_raw, including table late_correction. [deploy/sql/prepare_tpch_source.sql](../deploy/sql/prepare_tpch_source.sql) builds live schema tpch_current and checks correction records. Contract validation checks order totals after staging. Demo commands change tpch_current only. tpch_raw stays pristine for reset.

`make prepare-source` runs the same preparation in a throwaway container to check the dump.
