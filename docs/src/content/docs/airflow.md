---
title: Airflow
description: "Airflow DAG delivery, packages, connections, image, logs, Keycloak SSO, and metrics."
---

Airflow is the current pipeline orchestration component in this pack. It can be
disabled with:

```yaml
airflow:
  enabled: false
nebariapp:
  airflow:
    enabled: false
```

## DAG Delivery

GitSync is configured but disabled by default:

- `airflow.dags.gitSync.enabled=false`
- `airflow.dags.gitSync.repo`
- `airflow.dags.gitSync.branch`
- `airflow.dags.gitSync.subPath`

Enable it with:

```yaml
airflow:
  dags:
    gitSync:
      enabled: true
      repo: https://github.com/YOUR-ORG/YOUR-AIRFLOW-DAGS.git
      branch: main
      subPath: dags
```

For private GitHub org repos, prefer HTTPS credentials. This is also the
required path for organizations that disable repository deploy keys. Use a
fine-scoped GitHub token or a short-lived GitHub App installation token with
read access to the DAG repository.

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: airflow-git-https-secret
type: Opaque
stringData:
  GITSYNC_USERNAME: <username>
  GITSYNC_PASSWORD: <token>
  GIT_SYNC_USERNAME: <username>
  GIT_SYNC_PASSWORD: <token>
```

The Airflow chart version used by this pack still reads the `GIT_SYNC_*` keys,
while the git-sync container also accepts the newer `GITSYNC_*` names. Supplying
both keeps upgrades across git-sync/chart versions uneventful.

```yaml
airflow:
  dags:
    gitSync:
      enabled: true
      repo: https://github.com/YOUR-ORG/YOUR-AIRFLOW-DAGS.git
      credentialsSecret: airflow-git-https-secret
```

`PYTHONPATH` has no default. Configure custom module paths through
`airflow.env`, which preserves pack settings in `airflow.extraEnv`.
Before upgrading, move custom additions from `airflow.extraEnv` to `airflow.env`,
or preserve pack entries including `AIRFLOW_KEYCLOAK_ENABLED` when overriding
`airflow.extraEnv`. Missing mode flag prevents API startup.

## Runtime Packages

Runtime pip installs are useful for demos and local exploration only. Production
installs should set `airflow.pipPackages.installAtRuntime=false` and use the
official pinned image unless your DAGs require extra packages. Build and pin a
derivative image only for those extra dependencies.

Optional dependency profiles are available:

- `trino-iceberg`
- `s3-object-store`
- `pandas`

Example:

```yaml
airflow:
  pipPackages:
    enabledProfiles:
      - trino-iceberg
      - s3-object-store
```

## Connections

Airflow connections can be bootstrapped from `AIRFLOW_CONN_*` environment
variables through a Secret:

```yaml
airflow:
  connections:
    enabled: true
    createSecret: true
    entries:
      trino_default: trino://user:pass@trino-coordinator.trino:8080/iceberg
      minio_s3: aws://minioadmin:minioadmin@?endpoint_url=http%3A%2F%2Fminio.dev.svc.cluster.local%3A9000&region_name=us-east-1&bucket=iceberg
```

For production, prefer `airflow.connections.existingSecretName`.

When this chart creates the Secret from `airflow.connections.entries`, every
connection ID is normalized into an `AIRFLOW_CONN_*` environment variable. The
render fails if two IDs normalize to the same variable name, such as `db-1` and
`db.1`.

## Production Image

Production profiles pin official Airflow image by digest. It includes
`apache-airflow-providers-openlineage` and `apache-airflow-providers-fab`.

If your DAGs need additional providers or organization-standard Python
libraries, publish a derivative image and pin it by digest. At minimum, a
production Airflow image should include:

- provider packages needed by your DAGs, such as Trino, cloud storage, or
  warehouse providers
- any organization-standard Python libraries imported by DAG code

Copy image settings from `values-production.yaml`. Keep default image settings
and `airflow.images.airflow` overrides aligned. Migration containers can use
default image independently of component overrides.

When `global.production=true`, the chart rejects runtime pip installs and
missing Airflow image digests.

## Remote Logs

Production installs should use remote task logs rather than local log PVCs:

```yaml
airflow:
  config:
    logging:
      remote_logging: "True"
      remote_base_log_folder: s3://your-airflow-logs/prefix
      remote_log_conn_id: aws_default
```

Provide the referenced Airflow connection through `airflow.connections` or an
existing secret.

## Keycloak SSO

Airflow has its own RBAC, API authorization, and user/session state. To avoid a
second local Airflow DB login after a user has already authenticated to Nebari,
configure Airflow for app-native Keycloak OAuth and let NebariApp provision a
client with Airflow's callback path:

```yaml
nebariapp:
  airflow:
    auth:
      enabled: true
      provider: keycloak
      provisionClient: true
      enforceAtGateway: false
      redirectURI: /auth/oauth-authorized/keycloak

airflow:
  keycloakWebSSO:
    enabled: true
    oidcClientSecretName: "{{ .Release.Name }}-nebari-data-engineering-pack-airflow-oidc-client"
```

### Roles and groups

Keycloak groups grant Airflow roles. Users in none of them cannot sign in.
Defaults:

```yaml
airflow:
  keycloakWebSSO:
    roleGroups:
      Admin: [airflow-admin]
      Op: [airflow-op]
      User: [airflow-user]
      Viewer: [airflow-viewer]
```

Airflow reads full group paths from Keycloak's UserInfo `groups` claim.
NebariApp configures this mapper for clients it provisions. For external
clients, enable full group paths and UserInfo on Keycloak's group mapper.

Nebari operator creates default groups. Assign users in Keycloak.
Subgroups require operator support for nested groups. Create subgroups in
Keycloak and specify full paths in `roleGroups`, such as `/data-team/airflow-op`.
Missing subgroup paths can trigger `GroupsNotResolved`.
Airflow matches paths exactly. Sign in again after role changes.

`defaultRole` gives every Keycloak user that role on top of their groups.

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

For gateway authentication with operator provisioning, set
`nebariapp.airflow.auth.redirectURI` to callback distinct from Airflow callback,
typically `/oauth2/callback`. Operator registers only this callback path.
Provision separate Airflow client and Secret through administrator access or
external automation, then set `airflow.keycloakWebSSO.oidcClientSecretName` to
that Secret. Neither chart nor operator creates this separate client or Secret.

For independently managed Airflow authentication, set
`nebariapp.airflow.auth.enabled=false` and keep
`airflow.keycloakWebSSO.enabled=true`. This disables operator client provisioning
and gateway authentication for Airflow. Supply existing credentials through
`airflow.keycloakWebSSO.oidcClientSecretName`.

With `provisionClient: false`, supply existing credentials in
`<NebariApp name>-oidc-client` while NebariApp auth remains enabled.

Airflow Secret must contain:

- `client-id`
- `client-secret`
- `issuer-url`

With SSO enabled, missing, empty or blank credentials fail API startup with
missing setting names. OAuth Secret references remain optional for other
Airflow components and bootstrap Jobs. After Secret provisioning, API startup
recovers on container restart, subject to Kubernetes restart backoff. Helm supplies
`AIRFLOW_KEYCLOAK_ENABLED` from `airflow.keycloakWebSSO.enabled`.
Missing or invalid flag values fail API startup. Database authentication
requires explicit `false`.

Airflow client redirect URI must include:

```text
https://<airflow-host>/auth/oauth-authorized/keycloak
```

With `enforceAtGateway=false`, Airflow is still protected by Keycloak through
Airflow's OAuth login, but the gateway does not perform a separate OIDC flow in
front of Airflow.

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

After trust bundle changes, find API server Deployment by release label.
Use its name to restart API server and refresh TLS clients.

```bash
kubectl -n <pack-namespace> get deployment -l 'component=api-server,release=<release>'
kubectl -n <pack-namespace> rollout restart deployment/<api-server-deployment>
kubectl -n <pack-namespace> rollout status deployment/<api-server-deployment>
```

## Metrics

Metrics are enabled through the upstream chart's StatsD exporter. Keep
`airflow.statsd.enabled=true`, scrape the StatsD service, and alert on scheduler
heartbeat, failed DAG runs, queued/running task saturation, and metadata database
connectivity.
