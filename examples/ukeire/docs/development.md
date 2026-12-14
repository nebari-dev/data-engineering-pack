# Development

All commands run from examples/ukeire. Local work requires Bash, GNU Make and uv. Image builds, source preparation and integration checks also require access to Docker daemon. Unit checks need no cluster or database.

## Setup

```bash
cp example.env local.env   # skip if it already exists
make ENV_FILE=local.env setup
```

Creates .venv from uv.lock with Python PYTHON_VERSION. Tool and image versions are Make parameters in example.env.

uv manages Python PYTHON_VERSION. Locked Python dependencies must support host OS and architecture. The database initialization image uses Debian based Python. Airflow tasks use the Python interpreter in the worker image.

## Checks

| Command | Runs |
|---|---|
| `make ENV_FILE=local.env lint` | ruff, ruff format check, mypy, sqlfluff and shellcheck |
| `make ENV_FILE=local.env format` | ruff fixes and formatting, sqlfluff formatting |
| `make ENV_FILE=local.env test` | unit tests, no database |
| `make ENV_FILE=local.env integration` | integration tests against one disposable Postgres container holding source and target |
| `make ENV_FILE=local.env integration-separate` | same tests with source and target in two containers |
| `make ENV_FILE=local.env contract-check` | parses contracts/orders.yaml and checks gate rule requirements, without running rules against data |
| `make ENV_FILE=local.env image` | contract check, then database initialization image APP_IMAGE |

Integration targets generate source rows, prepare source schemas, provision roles and run tests marked integration. Containers stop on exit.

## Source data

[deploy/sql/generate_tpch_source.sql](../deploy/sql/generate_tpch_source.sql) creates synthetic orders, lines and correction record in schema tpch_raw. Month counts and order 1575 values preserve demo scenario. [deploy/sql/prepare_tpch_source.sql](../deploy/sql/prepare_tpch_source.sql) builds live schema tpch_current and checks correction records. Contract validation checks order totals after staging. Demo commands change tpch_current only. tpch_raw stays pristine for reset.

`make prepare-source` runs the same generation and preparation in a throwaway container.
