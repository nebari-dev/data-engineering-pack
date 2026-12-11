---
title: Introduction
description: "Airflow orchestration and OpenLineage lineage in Marquez, with NebariApp routing, TLS, and Keycloak SSO."
---

:::caution[Experimental]
This pack is for contributor development. Installation and behavior are not yet
guaranteed. See the
[maturity levels](https://github.com/nebari-dev/software-pack-template/blob/main/docs/release-readiness-checklist.md#maturity-levels).
:::

The Nebari Data Engineering Pack stands up a data-engineering workspace on
[Nebari](https://nebari.dev): workflow orchestration, lineage, metadata, and
Nebari-native access.

The pack is organized around data-engineering concerns, not a fixed toolset.
Each component can be turned on or off, and components talk through open
standards such as [OpenLineage](https://openlineage.io), so a tool that serves
the same concern can be swapped in later.

| Concern | Current tool |
| --- | --- |
| Orchestration | [Apache Airflow](https://airflow.apache.org) 3.4.0, via the upstream chart 1.21.0 |
| Lineage and metadata | [Marquez](https://marquezproject.ai) 0.51.1, vendored chart |
| Lineage contract | OpenLineage, emitted by the Airflow provider |
| Platform access | `NebariApp` resources for routing, TLS, Launchpad tiles, and Keycloak |

```text
  browser ──► Envoy Gateway ──► Airflow API/UI ──► PostgreSQL, Redis
               (routing,              │
                TLS, auth)            │ OpenLineage events
                    │                 ▼
                    ├──────────► Marquez Web ──► Marquez API ──► PostgreSQL
                    └──────────► Marquez API
```

The default Nebari endpoints are:

- `https://airflow.<baseDomain>/` for Airflow
- `https://lineage.<baseDomain>/` for Marquez Web
- `https://api.lineage.<baseDomain>/` for the Marquez API

## Start here

- **[Quickstart](/quickstart/)**: install the demo profile on a Nebari cluster
  and see a lineage event in Marquez.
- **[Installation](/installation/)**: prerequisites, chart source, NebariApp
  integration, and auth setup.
- **[Local Development](/local-development/)**: run the pack on k3d and
  validate changes before opening a PR.
- **[Troubleshooting](/troubleshooting/)**: failure modes seen in real
  clusters, with fixes.

## Guides

- **[Deployment Profiles](/deployment/)**: demo, hardened, production, and Argo CD.
- **[Airflow](/airflow/)**: DAG delivery, packages, connections, image, logs, SSO.
- **[OpenLineage and Marquez](/lineage/)**: transport, routing, database, retention.
- **[Auth Flow](/auth-flow/)**: gateway auth versus app-native OAuth.
- **[Operations](/operations/)**: production checks, backups, upgrades, rollback.

## Reference

- **[Configuration](/configuration/)**: the values this chart owns and the profile files.
- **[Architecture](/architecture/)**: components, traffic, and state boundaries.
- **[CI/CD and Releasing](/ci-cd/)**: what CI checks and how releases are cut.
