# Development

Run commands from `examples/ukeire` with Bash, GNU Make and uv. Integration checks also require Docker. Tool and image versions live in [example.env](../example.env).

```bash
make setup
make lint test contract-check
```

`make setup` creates a virtual environment from `uv.lock` using `PYTHON_VERSION`. Use `make format` to apply Python and SQL formatting. Unit tests and contract checks require no cluster or database.

## PostgreSQL integration

```bash
make integration
make integration-separate
```

Both targets generate source rows, provision roles and run integration tests. First target uses one disposable PostgreSQL instance. Second target separates source and target instances. Containers stop on exit.

For Dagster checks, run `make setup UV_SYNC_FLAGS="--group dagster"` before `make test integration`. Default setup excludes Dagster dependencies.

## Source data

[deploy/sql/generate_tpch_source.sql](../deploy/sql/generate_tpch_source.sql) creates synthetic orders, lines and correction record in schema tpch_raw. Month counts and order 1575 values preserve demo scenario. [deploy/sql/prepare_tpch_source.sql](../deploy/sql/prepare_tpch_source.sql) builds live schema tpch_current and checks correction records. Contract validation checks order totals after staging. Demo commands change tpch_current only. tpch_raw stays pristine for reset.
