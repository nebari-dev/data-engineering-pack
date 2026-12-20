---
title: Configuration
description: "The values this chart owns, the upstream pass-through, and the profile files."
---

The chart is an umbrella over two subcharts:

- `airflow`: [Apache Airflow chart](https://airflow.apache.org/docs/helm-chart/stable/parameters-ref.html).
  See [Chart.yaml](https://github.com/nebari-dev/data-engineering-pack/blob/main/Chart.yaml)
  for chart version. Unlisted Airflow settings pass through to upstream chart.
- `marquez`: the official Marquez chart 0.51.1, vendored under `charts/marquez`.

The full defaults are in
[`values.yaml`](https://github.com/nebari-dev/data-engineering-pack/blob/main/values.yaml),
and
[`values.schema.json`](https://github.com/nebari-dev/data-engineering-pack/blob/main/values.schema.json)
validates them.

## Global

| Key | Default | Description |
| --- | --- | --- |
| `global.production` | `false` | Turns on production guardrails. See [Production](/deployment/#production). |
| `global.nebari.baseDomain` | `""` | Base domain for default hostnames. Required unless every hostname is set. |

## NebariApp

There is one block per route: `nebariapp.airflow`, `nebariapp.marquez`, and
`nebariapp.marquezApi`. Each has the same shape.

| Key | Default | Description |
| --- | --- | --- |
| `nebariapp.enabled` | `true` | Create any `NebariApp` resources at all. Set `false` for standalone installs. |
| `nebariapp.<app>.enabled` | `true` | Create this route. |
| `nebariapp.<app>.hostname` | `""` | Override the default `airflow.`, `lineage.`, or `api.lineage.` hostname. |
| `nebariapp.<app>.service.name` | `""` | Backend Service. Defaults to the Service the subchart creates. Set it to route to a service you run elsewhere. |
| `nebariapp.<app>.service.port` | `8080` or `80` | Backend Service port. |
| `nebariapp.<app>.gateway` | `public` | Gateway the route attaches to. |
| `nebariapp.<app>.routing.tls.enabled` | `true` | Request a TLS certificate. |
| `nebariapp.<app>.auth.enabled` | `true` | Use Keycloak for this route. |
| `nebariapp.<app>.auth.provisionClient` | `true` | Have the operator create the Keycloak client and its Secret. |
| `nebariapp.<app>.auth.enforceAtGateway` | Airflow: unset, `true` otherwise | Run the login at Envoy Gateway. Unset for Airflow means on unless `airflow.keycloakWebSSO.enabled=true`. |
| `nebariapp.<app>.auth.redirectURI` | `/auth/oauth-authorized/keycloak` for Airflow, `/oauth2/callback` otherwise | Callback registered on the Keycloak client. |
| `nebariapp.<app>.auth.scopes` | `openid`, `profile`, `email`, `groups` | Requested scopes. |
| `nebariapp.<app>.landingPage` | enabled for Airflow and Marquez Web | Launchpad tile and health check. |

See [Auth Flow](/auth-flow/) for how these combine.

## Airflow

These keys are added by this chart, or have defaults this chart depends on.

| Key | Default | Description |
| --- | --- | --- |
| `airflow.enabled` | `true` | Install Airflow. |
| `airflow.airflowVersion`, `airflow.defaultAirflowTag` | See [values.yaml](https://github.com/nebari-dev/data-engineering-pack/blob/main/values.yaml) | Airflow version and image tag. Keep runtime constraints aligned. |
| `airflow.openlineage.namespace` | `default` | OpenLineage namespace for emitted events. |
| `airflow.openlineage.transport.url` | `""` | Lineage API base URL. Empty means the in-cluster Marquez API. |
| `airflow.openlineage.transport.endpoint` | `api/v1/lineage` | Path appended to the URL. |
| `airflow.connections.enabled` | `false` | Inject `AIRFLOW_CONN_*` variables from a Secret. |
| `airflow.connections.createSecret` | `true` | Build that Secret from `entries`. |
| `airflow.connections.existingSecretName` | `""` | Use an existing Secret instead. Preferred in production. |
| `airflow.connections.entries` | `{}` | Map of connection ID to URI. |
| `airflow.pipPackages.installAtRuntime` | `true` | Install packages at pod start. Production requires `false`. |
| `airflow.pipPackages.constraints` | See `values.yaml` | Constraints URL for runtime installs. Must match Airflow and Python versions in selected image. |
| `airflow.pipPackages.base` | OpenLineage and FAB providers | Always-installed packages when runtime installs are on. |
| `airflow.pipPackages.enabledProfiles` | `[]` | Extra bundles: `trino-iceberg`, `s3-object-store`, `pandas`. |
| `airflow.keycloakWebSSO.enabled` | `false` | Airflow's own Keycloak OAuth login. |
| `airflow.keycloakWebSSO.oidcClientSecretName` | `""` | Secret with `client-id`, `client-secret`, and `issuer-url`. |
| `airflow.keycloakWebSSO.roleGroups` | `airflow-admin`, `airflow-op`, `airflow-user`, `airflow-viewer` | Keycloak groups that grant each Airflow role. See [Roles and groups](/airflow/#roles-and-groups). |
| `airflow.keycloakWebSSO.defaultRole` | `""` | Role for every Keycloak user on top of their groups. Empty: only group members can sign in. |
| `airflow.keycloakWebSSO.internalIssuerURL` | in-cluster Keycloak URL | Base URL for discovery, token exchange and userinfo. See [Private CA trust](/airflow/#private-ca-trust). |
| `airflow.dags.gitSync.*` | disabled | DAG delivery. See [DAG Delivery](/airflow/#dag-delivery). |
| `airflow.postgresql.enabled` | `true` | Chart-managed PostgreSQL. Production requires `false`. |
| `airflow.redis.enabled` | `true` | Chart-managed Redis. Production requires `false`. |
| `airflow.migrateDatabaseJob.useHelmHooks` | `false` | Run migrations as a plain Job so GitOps controllers do not deadlock. |
| `airflow.createUserJob.enabled` | `false` | Create the upstream chart's bootstrap Admin user. Leave off and sign in through Keycloak, or create users yourself. |
| `airflow.createUserJob.useHelmHooks` | `false` | Same for the user creation Job. |

The [Airflow](/airflow/) guide covers each area in depth.

## Marquez

| Key | Default | Description |
| --- | --- | --- |
| `marquez.enabled` | `true` | Install Marquez. |
| `marquez.nameOverride` | `marquez` | Keeps Service names at `<release>-marquez` and `<release>-marquez-web`. Do not change. |
| `marquez.marquez.image.tag` | `0.51.1` | Marquez API image. Set `digest` in production. |
| `marquez.web.image.tag` | `0.51.1` | Marquez Web image. Set `digest` in production. |
| `marquez.marquez.db.*` | `localhost:5432/marquez` | External database connection. |
| `marquez.marquez.existingSecretName` | unset | Secret holding the external database password. |
| `marquez.marquez.migrateOnStartup` | `true` | Run migrations when the API starts. Production requires `false`. |
| `marquez.marquez.dbRetention.enabled` | `false` | Delete old lineage data. |
| `marquez.marquez.dbRetention.retentionDays` | `7` | Days to keep when retention is on. |
| `marquez.postgresql.enabled` | `true` | Chart-managed PostgreSQL. Production requires `false`. |
| `marquez.postgresql.auth.password` | `""` | Password for the in-cluster database. |
| `marquez.postgresql.auth.existingSecret` | `""` | Secret with `password` and `postgres-password` instead. |
| `marquez.postgresql.primary.persistence.size` | `8Gi` | Volume size for the in-cluster database. |

See [OpenLineage and Marquez](/lineage/).

## NetworkPolicy

| Key | Default | Description |
| --- | --- | --- |
| `networkPolicy.enabled` | `false` | Create NetworkPolicies. Production requires `true`. |
| `networkPolicy.allowSameNamespace` | `true` | Allow all traffic within the namespace. Production requires `false`. |
| `networkPolicy.allowedNamespaces` | `[]` | Namespaces allowed to reach user-facing ports. Include the gateway and Launchpad health check namespaces. |
| `networkPolicy.allowAirflowToMarquez` | `true` | Let Airflow send OpenLineage events to the Marquez API. |
| `networkPolicy.allowMarquezWebToApi` | `true` | Let Marquez Web query the API. |
| `networkPolicy.airflowPodSelector` | `release`, `tier: airflow` | Labels for Airflow pods. Override if the upstream chart changes them. |
| `networkPolicy.airflowApiServerPodSelector` | adds `component: api-server` | Labels for the Airflow API server. |

## Render-time checks

`templates/validate.yaml` stops a render when values would produce a broken
install. Examples:

- a `NebariApp` route is on but its backend component is off
- `airflow.openlineage.transport.url` already includes the endpoint
- Marquez is off, Airflow is on, and there is no external lineage URL
- `airflow.keycloakWebSSO.oidcClientSecretName` does not match the Secret the
  operator will create

With `global.production=true` it also rejects the demo defaults listed in
[Production](/deployment/#production).

## Profiles

Profile files sit at the repository root. Layer them with `-f`, later files
winning.

| File | Use |
| --- | --- |
| `values-nebari.yaml` | Nebari demo: Airflow Keycloak SSO, DAG GitSync, in-cluster Marquez PostgreSQL. |
| `values-nebari-ca.yaml` | API server CA trust. Requires NIC trust bundle. See [Private CA trust](/airflow/#private-ca-trust). |
| `values-hardened.yaml` | Resource requests and limits for generic Kubernetes. |
| `values-gitops.yaml` | Stable Secret references for deterministic GitOps rendering. |
| `values-argocd.yaml` | Argo CD hook lifecycle for bootstrap Jobs. Load after the other profiles. |
| `values-production.yaml` | Digest-pinned images, external state, strict validation. |
| `values-reference-production.yaml` | Renderable production reference without local test values. |
| `values-ci-smoke.yaml` | CI only: standalone k3d smoke test. |
| `values-ci-integration.yaml` | CI only: operator integration overrides. |
