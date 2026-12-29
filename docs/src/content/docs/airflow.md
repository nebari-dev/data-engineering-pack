---
title: Airflow
description: "Airflow DAG delivery, packages, connections, image, logs, Keycloak SSO, and metrics."
---

To omit Airflow and its route, set both flags.

```yaml
airflow:
  enabled: false
nebariapp:
  airflow:
    enabled: false
```

## DAG Delivery

GitSync is off by default. To enable it, specify your DAG repository,
revision and directory.

```yaml
airflow:
  dags:
    gitSync:
      enabled: true
      repo: https://github.com/YOUR-ORG/YOUR-AIRFLOW-DAGS.git
      branch: main
      ref: main
      subPath: dags
```

For private HTTPS access, set `airflow.dags.gitSync.credentialsSecret` to
your Secret name. Grant read access to DAG repository only. Airflow pods
reference all four keys.

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: airflow-dags-git
type: Opaque
stringData:
  GITSYNC_USERNAME: <username>
  GITSYNC_PASSWORD: <token>
  GIT_SYNC_USERNAME: <username>
  GIT_SYNC_PASSWORD: <token>
```

Use `airflow.env` for custom variables such as `PYTHONPATH`. Replacing
`airflow.extraEnv` drops pack settings including `AIRFLOW_KEYCLOAK_ENABLED`,
which Airflow requires at API startup.

## Runtime Packages

Demo pods install base packages at startup. Select optional
[package bundles](/configuration/#airflow) with `enabledProfiles`.

```yaml
airflow:
  pipPackages:
    enabledProfiles:
      - trino-iceberg
      - s3-object-store
```

## Connections

Set `airflow.connections.enabled=true` to inject `AIRFLOW_CONN_*` variables.
For existing credentials, set `airflow.connections.createSecret=false` and
point `airflow.connections.existingSecretName` at your Secret.

To create credentials with Helm, supply connection URIs.

```yaml
airflow:
  connections:
    enabled: true
    createSecret: true
    entries:
      trino_default: trino://user@trino-coordinator.trino:8080/iceberg
```

Helm rejects IDs such as `db-1` and `db.1` that both map to `AIRFLOW_CONN_DB_1`.

## Production Image

`values-production.yaml` pins official Airflow image by digest. It includes
`apache-airflow-providers-openlineage` and `apache-airflow-providers-fab`.

For additional providers, build and pin your own image. Keep
`airflow.defaultAirflowRepository`, `defaultAirflowTag` and `defaultAirflowDigest`
aligned with `airflow.images.airflow`. Migration containers can use default
image independently. Production requires `airflow.pipPackages.installAtRuntime=false`.

### Airflow without Microsoft ODBC Driver 18

Build locally with Docker and PyYAML from repository root.

```sh
python3 scripts/build-airflow-image.py build
```

Run **Airflow image** on `main` in GitHub Actions. CI checks Linux `amd64` and
`arm64` images before publishing to GHCR. GHCR package is private. List image
pull Secret in `airflow.imagePullSecrets`.

Download `airflow-values` from that run and apply `values-airflow-ghcr.yaml`
last in Helm values order. This pins Airflow, migration
Jobs and startup checks to one digest and disables provider installation at startup.
Verify migrations, Keycloak login, DAG execution and OpenLineage delivery before rollout.

## Remote Logs

Production leaves remote logging off. Configure storage and matching
Airflow connection before enabling it.

```yaml
airflow:
  config:
    logging:
      remote_logging: "True"
      remote_base_log_folder: s3://your-airflow-logs/prefix
      remote_log_conn_id: aws_default
```

## Keycloak SSO

Nebari and production profiles enable Keycloak OAuth through Airflow FAB.
Base values use database authentication. Enabling NebariApp authentication
alone leaves Airflow login unchanged.

### Roles and groups

`airflow.keycloakWebSSO.roleGroups` maps Keycloak groups to Airflow roles.
With `defaultRole` empty, users need membership in at least one mapped group. Setting `defaultRole`
grants that role to every Keycloak user in addition to mapped roles.

Default group mappings come from
[values.yaml](https://github.com/nebari-dev/data-engineering-pack/blob/main/values.yaml).

| Keycloak group | Airflow role |
| --- | --- |
| `airflow-admin` | Admin |
| `airflow-op` | Op |
| `airflow-user` | User |
| `airflow-viewer` | Viewer |

Airflow reads full group paths from Keycloak's UserInfo `groups` claim.
NebariApp configures this mapping for Airflow clients it provisions.
For external clients, enable full group paths and UserInfo on Keycloak's
group mapper.

Nebari operator creates default groups. Assign users in Keycloak.
Subgroups require operator support for nested groups. Create subgroups in
Keycloak and specify full paths in `roleGroups`, such as `/data-team/airflow-op`.
Airflow matches paths exactly. Sign in again after role changes.

Missing subgroup paths can trigger `GroupsNotResolved`. See
[Nebari operator group configuration](https://github.com/nebari-dev/nebari-operator/blob/main/docs/configuration-reference.md#authgroups).

### Client credentials

When NebariApp provisions client with `/auth/oauth-authorized/keycloak` callback,
`airflow.keycloakWebSSO.oidcClientSecretName` must resolve to
`<NebariApp name>-oidc-client`. Rendering rejects mismatched Airflow Secret
references and reports expected name. Naming overrides, release names containing
chart name, and fullname truncation can require explicit correction:

```yaml
fullnameOverride: custom-pack
airflow:
  keycloakWebSSO:
    oidcClientSecretName: custom-pack-airflow-oidc-client
```

To enable gateway login alongside Airflow OAuth, set
`nebariapp.airflow.auth.enforceAtGateway=true` and
`nebariapp.airflow.auth.redirectURI=/oauth2/callback`. Operator registers
this callback for gateway client. Provision separate Airflow client and
point `airflow.keycloakWebSSO.oidcClientSecretName` at its Secret.

For independently managed Airflow authentication, set
`nebariapp.airflow.auth.enabled=false` and keep
`airflow.keycloakWebSSO.enabled=true`. This disables operator client provisioning
and gateway authentication for Airflow. Supply existing credentials through
`airflow.keycloakWebSSO.oidcClientSecretName`.

With `provisionClient: false` and NebariApp auth enabled, supply existing
credentials in `<NebariApp name>-oidc-client` in pack namespace.
For separate Airflow client, set `airflow.keycloakWebSSO.oidcClientSecretName`
to its Secret.

With SSO enabled, API startup requires `client-id`, `client-secret` and `issuer-url`.
Register `https://<airflow-host>/auth/oauth-authorized/keycloak` on Airflow client.
For missing or blank credentials, see [startup recovery](/troubleshooting/#airflow-api-server-fails-to-start-with-sso-enabled).

## Private CA trust

Even when `internalIssuerURL` uses HTTP, Airflow can fetch signing keys over
HTTPS from `jwks_uri` in Keycloak discovery metadata. API pods must resolve
and reach that host and trust its certificate.

Add `values-nebari-ca.yaml` after deployment profiles in Helm `-f` arguments
or Argo CD `valueFiles`. Merge existing `apiServer.env`, `extraVolumes` and
`extraVolumeMounts` entries when supplying custom lists. Helm replaces lists.

NIC must provide `nebari-trust-bundle` ConfigMap with `ca-certificates.crt`
in pack namespace. Bundle must contain public roots and required private CAs.
Missing ConfigMap or required key blocks API pod startup until available.

For HTTPS discovery, token exchange and userinfo, set
`airflow.keycloakWebSSO.internalIssuerURL` to HTTPS issuer URL or `""`
to use public issuer.

After bundle changes, restart API server to refresh TLS clients.
For Quickstart installations, run these commands.

```bash
kubectl -n data-engineering rollout restart deployment/data-eng-api-server
kubectl -n data-engineering rollout status deployment/data-eng-api-server
```

## Metrics

Metrics are enabled through the upstream chart's StatsD exporter. Keep
`airflow.statsd.enabled=true`, scrape the StatsD service, and alert on scheduler
heartbeat, failed DAG runs, queued/running task saturation, and metadata database
connectivity.
