# What Gets Deployed

This chart deploys an Airflow + OpenLineage + Marquez data-engineering stack for
Nebari. Resource names below assume release name `data-eng`.

## Airflow

Airflow is deployed through the upstream Apache Airflow Helm chart dependency.
The default local/demo profile deploys:

- API server Deployment and Service: `data-eng-api-server`
- Scheduler Deployment
- DAG processor Deployment
- Triggerer StatefulSet
- Worker StatefulSet
- Redis StatefulSet and Service
- Airflow metadata PostgreSQL StatefulSet and Services
- Migration Job
- Optional create-user Job, depending on Airflow auth settings
- ConfigMaps, Secrets, ServiceAccounts, RBAC, and optional PVCs from the Airflow chart

Production profiles should use `values-production.yaml` to disable in-chart
Airflow PostgreSQL, reference external database/broker secrets, and use a
prebuilt Airflow image instead of runtime pip installs.

## OpenLineage

OpenLineage is configured in Airflow with:

- `airflow.openlineage.namespace`
- `airflow.openlineage.transport.url`
- `airflow.openlineage.transport.endpoint`

The default in-cluster Marquez API URL is rendered as the transport base URL,
with `api/v1/lineage` rendered as the endpoint. The chart fails rendering if the
endpoint is accidentally included in both values.

## Marquez

The chart deploys:

- Marquez API Deployment and Service
- Marquez Web Deployment and Service
- Marquez ConfigMap
- Marquez database Secret or external database Secret reference
- Optional Marquez in-cluster PostgreSQL StatefulSet and headless Service
- ServiceAccounts for API, Web, and in-cluster PostgreSQL
- Optional PodDisruptionBudgets
- Optional NetworkPolicies

Production profiles should use managed PostgreSQL through
`marquez.externalDatabase` and set `marquez.postgresql.enabled=false`.

## NebariApps

When `nebariapp.enabled=true`, the chart creates two NebariApp resources:

- `data-eng-nebari-data-engineering-pack-airflow`
- `data-eng-nebari-data-engineering-pack-marquez`

Default hostnames are derived from `global.nebari.baseDomain`:

- `https://airflow.<global.nebari.baseDomain>/`
- `https://lineage.<global.nebari.baseDomain>/`

The namespace must have `nebari.dev/managed=true` for the Nebari operator to
reconcile routing, TLS, auth, and launchpad status.

## Secrets

Common secrets include:

- Airflow Fernet/API/JWT/database/broker secrets in GitOps/production profiles
- Airflow DAG GitSync credentials when using a private DAG repository
- Airflow app-native Keycloak OIDC client secret when `keycloakWebSSO.enabled=true`
- Marquez in-cluster database password secret, or an external DB password secret

Do not rely on Helm-generated random secrets for GitOps production installs.
Use `values-gitops.yaml` or `values-production.yaml` and create secrets
out-of-band.

## PVCs

The local/demo profile can create PVCs for:

- Airflow metadata PostgreSQL
- Airflow Redis
- Airflow worker/triggerer logs from the upstream chart
- Marquez in-cluster PostgreSQL

Production installs should prefer managed databases and remote Airflow task logs.
