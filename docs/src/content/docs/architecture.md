---
title: Architecture
description: "Components, traffic paths, lineage data flow, and where state lives."
---

## Components

```text
                       Nebari platform
  ┌────────────────────────────────────────────────────────────┐
  │  nebari-operator   Envoy Gateway   cert-manager   Keycloak │
  └──────┬───────────────────┬─────────────────────────────────┘
         │ reconciles        │ routes + TLS
         │                   ┬─────────────────────────────────────┐
  ┌──────┴───────────────────┴─────────────────────────────────┐   │
  │  data-engineering namespace (nebari.dev/managed=true)      │   │
  │                                                            │   │
  │  NebariApp ×3: HTTPRoutes, TLS, Keycloak clients           │   │
  │  Launchpad: Airflow and Marquez Web                        │   │
  │                                                            │   │
  │  Airflow API server ◄── users     Marquez Web ◄── users    │   │
  │  Scheduler, DAG processor             │                    │   │
  │  Triggerer, workers                   ▼                    │   │
  │  Airflow ── OpenLineage ─────────► Marquez API ◄── clients │   │
  │    │                                  │                    │   │
  │    ▼                                  ▼                    │   │
  │  PostgreSQL (metadata)            Marquez PostgreSQL       │   │
  │  Redis (Celery broker)                                     │   │
  └────────────────────────────────────────────────────────────┘   │
                                                                   │
  ┌────────────────────────────────────────────────────────────┐   │
  │  Dagster namespace (nebari.dev/managed=true)               │   │
  │  NebariApp: webserver route and Launchpad tile             │   │
  │                                                            │   │
  │  Webserver ◄───────────────────────────────────────────────┤───┘
  │    │ queues runs                                           │
  │    ▼                                                       │
  │  Dagster PostgreSQL ◄── run events ── Kubernetes run Jobs  │
  │    │ queued runs                            ▲              │
  │    ▼                                        │ launches     │
  │  Dagster daemon ────────────────────────────┘              │
  │                                                            │
  │  Webserver and daemon ──gRPC──► optional code location     │
  └────────────────────────────────────────────────────────────┘
```

| Component | Source | Role |
| --- | --- | --- |
| Airflow | Upstream Apache Airflow chart 1.21.0 | Schedules and runs DAGs. Emits OpenLineage events through `apache-airflow-providers-openlineage`. |
| Marquez API | Vendored Marquez chart 0.51.1 | Receives OpenLineage events and stores jobs, runs, and datasets. |
| Marquez Web | Vendored Marquez chart 0.51.1 | Lineage UI. Proxies `/api` calls to the Marquez API. |
| Dagster | [Separate add-on chart](/dagster/) | Runs registered code locations through Kubernetes Jobs. |
| `NebariApp` resources | Pack and add-on charts | Request routes, TLS, and Keycloak clients. Airflow, Marquez Web, and Dagster get Launchpad tiles. |
| Airflow API server config | This chart | ConfigMap mounted as `webserver_config.py` that wires FAB OAuth to Keycloak. |
| Connections Secret | This chart | Optional `AIRFLOW_CONN_*` variables. |
| NetworkPolicies | This chart | Optional allow rules for gateway, Launchpad, Airflow to Marquez, and Web to API. |
| Render validation | This chart | `templates/validate.yaml` fails the render on unsafe or inconsistent values. |

Nebari operator reconciles `NebariApp` resources in both managed namespaces. [Dagster](/dagster/) starts with an empty workspace. Register a code location to run jobs.

## Request paths

These paths describe the Nebari demo and production profiles.

- **Airflow UI.** Browser to `airflow.<baseDomain>`, through Envoy Gateway, to
  the Airflow API server on port 8080. Airflow handles Keycloak login through FAB OAuth and maps groups to application roles.
- **Marquez Web.** Browser to `lineage.<baseDomain>`, through Envoy Gateway,
  which enforces Keycloak login, to Marquez Web on port 80. Marquez Web calls the
  Marquez API inside the cluster.
- **Marquez API.** API clients to `api.lineage.<baseDomain>`, through Envoy
  Gateway with Keycloak login, to the Marquez API. This route is separate because
  a `NebariApp` sends every path to one backend Service.
- **Dagster Web.** Browser to the configured Dagster hostname through Envoy Gateway, which enforces Keycloak login.

See [Auth Flow](/auth-flow/) for the login sequence.

## Lineage data flow

1. A DAG run or task changes state in Airflow.
2. The OpenLineage provider emits run events. Task events can include input and output datasets.
3. The provider posts them to `airflow.openlineage.transport.url` plus
   `transport.endpoint`. By default that is
   `http://<release>-marquez:80/api/v1/lineage`, inside the cluster.
4. Marquez stores them in its PostgreSQL database.
5. Marquez Web reads them back through the API.

OpenLineage is the contract between the two halves. Point Airflow at a
different OpenLineage backend, or add another emitter, without changing the
other side. See [OpenLineage and Marquez](/lineage/).

## Where state lives

| State | Demo profile | Production profile |
| --- | --- | --- |
| Airflow metadata | Chart-managed PostgreSQL | External PostgreSQL |
| Celery broker and results | Chart-managed Redis and PostgreSQL | External services |
| Airflow Fernet, API, and JWT keys | Generated by the Airflow chart | Pre-created Secrets |
| Airflow task logs | Pod or volume | Local logs by default. Configure [remote logging](/airflow/#remote-logs) for production. |
| DAG code | GitSync or image | GitSync or image |
| Marquez lineage | Chart-managed PostgreSQL | External PostgreSQL |
| Keycloak client credentials | Operator-created Secret | Operator-created Secret |

The chart does not back up production state. The teams that run those external
services own backups. See [Backup And Restore](/operations/#backup-and-restore).

## Dependencies

- **Nebari operator**, for `NebariApp` reconciliation. Not needed when
  `nebariapp.enabled=false`.
- **Envoy Gateway**, for routing and gateway auth.
- **cert-manager**, for per-app TLS.
- **Keycloak**, for login and client provisioning.
- **Helm repository**: `apache-airflow` for Airflow. Marquez dependencies ship with the chart.
- **Dagster chart dependencies**: see [Dagster setup](/dagster/).
