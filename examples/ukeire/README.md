# Ukeire

Ukeire checks monthly order totals before publishing data. During partial correction, readers keep seeing last accepted delivery. Once corrected lines arrive, validation passes and publication advances. Replay reuses existing delivery.

DE Pack provides Airflow, GitSync and optional Marquez lineage. Ukeire supplies order data, contract checks and separate PostgreSQL storage for local demos.

[Airflow demo](docs/running.md) · [Dagster experiment](docs/dagster.md) · [Presentation](docs/ukeire-delivery-gate.html)

Open presentation locally with adjacent SVG files. Share entire `docs/` folder to keep diagrams and step controls together.

[How it works](docs/how-it-works.md)

[Data contract](docs/data-contract.md)

[Permissions](docs/permissions.md)

[Operations](docs/operations.md)

[Development](docs/development.md)

[Adoption](docs/adopting.md)
