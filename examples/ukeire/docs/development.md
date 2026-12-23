# Development

Run from `examples/ukeire` with Bash, GNU Make, and `uv`. Integration tests also require Docker.

Keep Python and uv in [.tool-versions](../.tool-versions) aligned with [Dockerfile pins](../deploy/dagster/Dockerfile).

```bash
make setup                    # create .venv from uv.lock
make format                   # format Python and SQL
make lint test contract-check # offline checks (no DB or cluster needed)
make dagster-image-check      # build image and load Dagster definitions with Docker
```

Start modules that require Dagster with `pytest.importorskip("dagster")` before importing it, then set `pytestmark = pytest.mark.dagster`.
Mark tests that need PostgreSQL with `@pytest.mark.integration`.

## Local PostgreSQL integration tests

Run the full gate against disposable Docker PostgreSQL containers (no Kubernetes or Airflow needed):

```bash
make integration           # single PostgreSQL container (source + target)
make integration-separate  # separate source and target containers
```

Both seed synthetic order data, provision roles, run the integration suite, and remove containers on exit.

To run Dagster unit tests and the full PostgreSQL integration suite:

```bash
make setup UV_SYNC_FLAGS="--group dagster"
make test-dagster integration
```
