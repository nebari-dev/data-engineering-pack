# Development

Run from `examples/ukeire` with Bash, GNU Make, and `uv`. Integration tests also require Docker.

[.tool-versions](../.tool-versions) pins Python and uv for CI and the Dagster image. Local setup uses the pinned Python version and `uv` from your path.

```bash
make setup                    # create .venv from uv.lock
make format                   # format Python and SQL
make lint test contract-check # offline checks (no DB or cluster needed)
make dagster-image-check      # build image and load Dagster definitions with Docker
```

## Local PostgreSQL integration tests

Run the full gate against disposable Docker PostgreSQL containers (no Kubernetes or Airflow needed):

```bash
make integration           # single PostgreSQL container (source + target)
make integration-separate  # separate source and target containers
```

Both seed synthetic order data, provision roles, run the integration suite, and remove containers on exit.

For Dagster checks, run `make setup UV_SYNC_FLAGS="--group dagster"` before `make test integration`.
