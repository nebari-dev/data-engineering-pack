---
title: Configuration
description: "Base defaults, NebariApp settings and deployment profiles."
---

Tables show base defaults before profile overrides. See
[Chart.yaml](https://github.com/nebari-dev/data-engineering-pack/blob/main/Chart.yaml)
for Airflow and Marquez chart versions,
[values.yaml](https://github.com/nebari-dev/data-engineering-pack/blob/main/values.yaml)
for pack settings and
[values.schema.json](https://github.com/nebari-dev/data-engineering-pack/blob/main/values.schema.json)
for validation rules.

## Global

| Key | Default | Description |
| --- | --- | --- |
| `global.production` | `false` | Turns on production guardrails. See [Production](/deployment/#production). |
| `global.nebari.baseDomain` | `""` | Required for default hostnames and all production installs. |

## NebariApp

Replace `<app>` with `airflow`, `marquez` or `marquezApi`.

| Key | Default | Description |
| --- | --- | --- |
| `nebariapp.enabled` | `true` | Create `NebariApp` resources. Airflow SSO is configured separately. |
| `nebariapp.<app>.enabled` | `true` | Create this route. |
| `nebariapp.<app>.hostname` | `""` | Override the default `airflow.`, `lineage.`, or `api.lineage.` hostname. |
| `nebariapp.<app>.service.name` | `""` | Defaults to subchart Service. Overrides must resolve in this namespace. |
| `nebariapp.<app>.service.port` | `8080` or `80` | Backend Service port. |
| `nebariapp.<app>.gateway` | `public` | Select `public` or `internal` gateway. |
| `nebariapp.<app>.routing.routes` | `/` with `PathPrefix` | Paths served by this backend. |
| `nebariapp.<app>.routing.tls.enabled` | `true` | Request a TLS certificate. |
| `nebariapp.<app>.auth.enabled` | `true` | Use Keycloak for this route. |
| `nebariapp.<app>.auth.provider` | `keycloak` | Only provider accepted by pack schema. |
| `nebariapp.<app>.auth.issuerURL` | unset | Passed to NebariApp when set. Airflow uses `keycloakWebSSO.internalIssuerURL` for discovery. |
| `nebariapp.<app>.auth.clientSecretRef` | Derived for Airflow | Passed to NebariApp. Operator provisions `<NebariApp name>-oidc-client` regardless of this value. |
| `nebariapp.<app>.auth.groups` | unset | Group list for NebariApp. See Airflow behavior below. |
| `nebariapp.<app>.auth.provisionClient` | `true` | Have the operator create the Keycloak client and its Secret. |
| `nebariapp.<app>.auth.enforceAtGateway` | `false` for Airflow, `true` otherwise | Run the login at Envoy Gateway. |
| `nebariapp.<app>.auth.redirectURI` | `/auth/oauth-authorized/keycloak` for Airflow, `/oauth2/callback` otherwise | Callback registered on the Keycloak client. |
| `nebariapp.<app>.auth.scopes` | `openid`, `profile`, `email`, `groups` | Requested scopes. |
| `nebariapp.<app>.landingPage.enabled` | `true` for Airflow and Marquez Web | Show Launchpad tile. Customize `displayName`, `description`, `icon`, `category` and `priority`. |
| `nebariapp.<app>.landingPage.healthCheck` | enabled for both tiles | Configure `enabled`, `path`, `intervalSeconds` and `timeoutSeconds`. |

With Airflow SSO enabled and `defaultRole` empty, Helm derives missing or
empty `auth.groups` from `roleGroups`. [Airflow roles](/airflow/#roles-and-groups)
control Airflow access. Launchpad can hide tiles by group even when
direct URLs remain accessible. Verify access through each hostname.

## Airflow

See [Airflow chart parameters](https://airflow.apache.org/docs/helm-chart/stable/parameters-ref.html) for upstream options.

| Key | Default | Description |
| --- | --- | --- |
| `airflow.enabled` | `true` | Install Airflow. |
| `airflow.airflowVersion`, `airflow.defaultAirflowTag` | See `values.yaml` | Airflow version and image tag. Keep runtime constraints aligned. |
| `airflow.openlineage.namespace` | `default` | OpenLineage namespace for emitted events. |
| `airflow.openlineage.transport.url` | `""` | Lineage API base URL. Empty means the in-cluster Marquez API. |
| `airflow.openlineage.transport.endpoint` | `api/v1/lineage` | Path appended to the URL. |
| `airflow.connections.enabled` | `false` | Inject `AIRFLOW_CONN_*` variables from a Secret. |
| `airflow.connections.createSecret` | `true` | Build that Secret from `entries`. |
| `airflow.connections.existingSecretName` | `""` | Use existing Secret with `createSecret=false`. |
| `airflow.connections.entries` | `{}` | Map of connection ID to URI. |
| `airflow.pipPackages.installAtRuntime` | `true` | Install packages at pod start. Production requires `false`. |
| `airflow.pipPackages.constraints` | See `values.yaml` | Constraints URL for runtime installs. Must match Airflow and Python versions in selected image. |
| `airflow.pipPackages.base` | OpenLineage and FAB providers | Base requirements for runtime installs. |
| `airflow.pipPackages.enabledProfiles` | `[]` | Extra bundles: `trino-iceberg`, `s3-object-store`, `pandas`. |
| `airflow.keycloakWebSSO.enabled` | `false` | Airflow's own Keycloak OAuth login. |
| `airflow.keycloakWebSSO.oidcClientSecretName` | `""` | Secret with `client-id`, `client-secret`, and `issuer-url`. |
| `airflow.keycloakWebSSO.roleGroups` | [Default mappings](/airflow/#roles-and-groups) | Keycloak groups granting each Airflow role. |
| `airflow.keycloakWebSSO.defaultRole` | `""` | Additional role for every Keycloak user. Empty requires mapped membership. |
| `airflow.keycloakWebSSO.internalIssuerURL` | in-cluster Keycloak URL | Base URL for discovery, token exchange and userinfo. See [Private CA trust](/airflow/#private-ca-trust). |
| `airflow.dags.gitSync.*` | disabled | DAG delivery. See [DAG Delivery](/airflow/#dag-delivery). |
| `airflow.postgresql.enabled` | `true` | Chart-managed PostgreSQL. Production requires `false`. |
| `airflow.redis.enabled` | `true` | Chart-managed Redis. Production requires `false`. |
| `airflow.migrateDatabaseJob.useHelmHooks` | `false` | Run migrations as ordinary Job. See [Argo CD hooks](/deployment/#argocd--gitops). |
| `airflow.createUserJob.useHelmHooks` | `false` | Same for the user creation Job. |
| `airflow.createUserJob.enabled` | `false` | Enabling this Job with upstream defaults creates `admin/admin`. For local access, run `airflow users create`. |

The [Airflow](/airflow/) guide covers each area in depth.

## Marquez

| Key | Default | Description |
| --- | --- | --- |
| `marquez.enabled` | `true` | Install Marquez. |
| `marquez.nameOverride` | `marquez` | Keep default. Routing, OpenLineage and NetworkPolicies depend on it. |
| `marquez.marquez.image.tag`, `marquez.web.image.tag` | See `values.yaml` | API and Web image tags. Production requires digests. |
| `marquez.marquez.db.*` | `localhost:5432/marquez` | External database connection. |
| `marquez.marquez.existingSecretName` | unset | External database Secret with key `marquez-db-password`. |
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
| `networkPolicy.allowSameNamespace` | `true` | Allow all pods in this namespace to reach Airflow and Marquez HTTP ports. Production requires `false`. |
| `networkPolicy.allowedNamespaces` | `[]` | Allow all pods in listed namespaces to reach Airflow and Marquez HTTP ports. |
| `networkPolicy.allowAirflowToMarquez` | `true` | Let Airflow send OpenLineage events to the Marquez API. |
| `networkPolicy.allowMarquezWebToApi` | `true` | Let Marquez Web query the API. |
| `networkPolicy.airflowPodSelector` | `release`, `tier: airflow` | Select pods allowed to reach Airflow API, bundled Airflow PostgreSQL and Redis, and optionally Marquez API. |
| `networkPolicy.airflowApiServerPodSelector` | adds `component: api-server` | Labels for the Airflow API server. |

## Profiles

Load profiles from repository root with `-f`. Later files override earlier values.

| File | Use |
| --- | --- |
| `values-nebari.yaml` | Airflow SSO, OpenLineage namespace, [storage and retention](/deployment/#storage). |
| `values-nebari-ca.yaml` | API server CA trust. Requires NIC trust bundle. See [Private CA trust](/airflow/#private-ca-trust). |
| `values-hardened.yaml` | Resource requests, limits and [ingress policies](/deployment/#hardened-baseline). |
| `values-gitops.yaml` | External PostgreSQL databases, bundled Redis and stable Secret references. |
| `values-argocd.yaml` | Argo CD hook lifecycle for bootstrap Jobs. Load after the other profiles. |
| `values-production.yaml` | Images pinned by digest, external state and production validation. |
| `values-ci-smoke.yaml` | CI only: standalone k3d smoke test. |
| `values-ci-integration.yaml` | CI only: operator integration overrides. |
