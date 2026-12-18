# Ukeire

Ukeire validates monthly order data before publishing it. When a check fails, readers keep seeing the last accepted delivery. A replay with unchanged inputs reuses its delivery.

## Start here

- [Presentation](docs/ukeire-delivery-gate.html) — Visual walkthrough of the idea and architecture (open locally with the adjacent SVGs; share the whole `docs/` folder).
- [Airflow demo](docs/running.md) — Bundled PostgreSQL setup and four demo runs on DE Pack.
- [Dagster experiment](docs/dagster.md) — Run the same demo with Dagster assets.

## Guides

| Guide | What you'll learn |
|---|---|
| [How it works](docs/how-it-works.md) | Immutable deliveries, the 3 pipeline phases, statuses, locking, and lineage |
| [Data contract](docs/data-contract.md) | Validation rules, fingerprinting (when data is reused vs. restaged), and limits |
| [Permissions](docs/permissions.md) | Why `validator` and `publisher` are separate roles, trust boundaries, and consumer access |
| [Operations](docs/operations.md) | Handling held/failed runs, rotating Airflow identity, and resetting the demo store |
| [Development](docs/development.md) | Local setup, unit tests, and Docker integration tests |
| [Adoption](docs/adopting.md) | Adapting the pattern to your own dataset, validator, or production database |
