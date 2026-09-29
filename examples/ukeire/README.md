# Ukeire

Ukeire demonstrates contract gated delivery of monthly order data. A delivery is a frozen copy of one reporting month's orders and order lines. Each Airflow run binds to one delivery. Changed source data or executable rules create a new copy, and unchanged runs reuse the latest one. Data Contract CLI checks new deliveries against the contract, and PostgreSQL moves the month's publication pointer only when checks pass. Failed checks retain evidence while readers keep seeing the last published delivery.

The name comes from 受入検査 (*ukeire kensa*), receiving inspection in manufacturing, where incoming parts are checked before they reach the production line.

Bundled synthetic source and target use separate PostgreSQL databases in one disposable store. Source commands simulate correction arriving in two steps: changed order total first, matching line charges later.

[Running demo](docs/running.md)

[How it works](docs/how-it-works.md)

[Data contract](docs/data-contract.md)

[Permissions](docs/permissions.md)

[Operations](docs/operations.md)

[Development](docs/development.md)

[Adoption](docs/adopting.md)
