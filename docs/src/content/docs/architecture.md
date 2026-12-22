---
title: Architecture
description: "Components, traffic paths, lineage data flow, and where state lives."
---

## Components

<pre tabindex="0" aria-label="Nebari component and routing diagram" style="overflow-x: auto; line-height: 1.25">
┌─────────────────────────────────────────────────────┐
│ Nebari platform                                     │
│ nebari-operator · cert-manager · Keycloak           │
│ Envoy Gateway routes to each managed namespace      │
└─────────────────────────────────────────────────────┘

 Envoy Gateway → Airflow API / Marquez Web and API
┌─────────────────────────────────────────────────────┐
│ DE Pack namespace (nebari.dev/managed=true)         │
│ NebariApp ×3 · Launchpad: Airflow and Marquez Web   │
│                                                     │
│ Airflow                      Marquez Web            │
│  API server, scheduler,           │                 │
│  DAG processor, triggerer,        ▼                 │
│  workers                      Marquez API           │
│                                   ▲    │            │
│ Airflow ── OpenLineage ───────────┘    │            │
│    │                                   ▼            │
│    ▼                             Marquez PostgreSQL │
│ PostgreSQL & Redis                                  │
└─────────────────────────────────────────────────────┘

 Envoy Gateway → Dagster webserver
┌─────────────────────────────────────────────────────┐
│ Dagster namespace (nebari.dev/managed=true)         │
│ NebariApp · Launchpad: Dagster                      │
│                                                     │
│ Webserver                                           │
│   │ queues runs                                     │
│   ▼                                                 │
│ Dagster PostgreSQL ◄── events ── Kubernetes Jobs    │
│   │ queued runs                         ▲           │
│   ▼                                     │ launches  │
│ Dagster daemon ─────────────────────────┘           │
│                                                     │
│ Webserver and daemon ── gRPC ──► code location      │
└─────────────────────────────────────────────────────┘
</pre>

| Component | Source | Role |
| --- | --- | --- |
| Airflow | Upstream Apache Airflow chart | Schedules and runs DAGs. Emits OpenLineage events through `apache-airflow-providers-openlineage`. |
| Marquez API | Vendored Marquez chart | Receives OpenLineage events and stores jobs, runs, and datasets. |
| Marquez Web | Vendored Marquez chart | Lineage UI. Proxies `/api` calls to Marquez API. |
| Dagster | [Separate add-on chart](/dagster/) | Runs registered code locations through Kubernetes Jobs. |
| `NebariApp` resources | Pack and add-on charts | Request routes, TLS, and Keycloak clients. Airflow, Marquez Web, and Dagster get Launchpad tiles. |
| Airflow API server config | This chart | ConfigMap mounted as `webserver_config.py` that wires FAB OAuth to Keycloak. |
| Connections Secret | This chart | Optional `AIRFLOW_CONN_*` variables. |
| NetworkPolicies | This chart | Optional ingress rules for Airflow API, Marquez Web and API, bundled PostgreSQL databases and Redis. |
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

For external backends, see [OpenLineage and Marquez](/lineage/#disable-bundled-marquez).

## Where state lives

| State | Demo profile | Production profile |
| --- | --- | --- |
| Airflow metadata | Chart-managed PostgreSQL | External PostgreSQL |
| Celery broker and results | Chart-managed Redis and PostgreSQL | External services |
| Airflow Fernet, API, and JWT keys | Generated by the Airflow chart | Pre-created Secrets |
| Airflow logs | [Worker and triggerer volumes](/deployment/#storage) | Local volumes by default. Configure [remote logging](/airflow/#remote-logs) for task logs. |
| DAG code | Image or [GitSync](/airflow/#dag-delivery). GitSync is off by default. | Same as demo. |
| Marquez lineage | Chart-managed PostgreSQL | External PostgreSQL |
| Dagster metadata and run events | Add-on PostgreSQL with the `dagster-db` Secret | External PostgreSQL can be configured in the add-on |
| Keycloak client credentials | Operator-created Secret | Operator-created Secret |

The chart does not back up production state. The teams that run those external
services own backups. See [Backup And Restore](/operations/#backup-and-restore).

## Dependencies

- **Nebari operator**, for `NebariApp` reconciliation. Not needed when
  `nebariapp.enabled=false`.
- **Envoy Gateway**, for routing and gateway auth.
- **cert-manager**, for per-app TLS.
- **Keycloak**, for login and client provisioning.
- **Helm dependencies** · `scripts/build-chart-dependencies.sh` downloads Airflow. Marquez dependencies ship with this chart.
- [Dagster setup](/dagster/) lists dependencies for optional Dagster installation.
