# Airflow Configuration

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

For private HTTPS repos:

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: airflow-git-https-secret
type: Opaque
stringData:
  GITSYNC_USERNAME: <username>
  GITSYNC_PASSWORD: <token>
```

```yaml
airflow:
  dags:
    gitSync:
      enabled: true
      repo: https://github.com/YOUR-ORG/YOUR-AIRFLOW-DAGS.git
      credentialsSecret: airflow-git-https-secret
```

For private SSH repos:

```yaml
apiVersion: v1
kind: Secret
metadata:
  name: airflow-git-ssh-secret
type: Opaque
stringData:
  gitSshKey: |
    -----BEGIN OPENSSH PRIVATE KEY-----
    ...
    -----END OPENSSH PRIVATE KEY-----
```

```yaml
airflow:
  dags:
    gitSync:
      enabled: true
      repo: git@github.com:YOUR-ORG/YOUR-AIRFLOW-DAGS.git
      sshKeySecret: airflow-git-ssh-secret
      knownHosts: |
        github.com ssh-ed25519 <host-key>
```

`PYTHONPATH` is intentionally not set by default. If your DAG repository relies
on custom local modules, configure `airflow.extraEnv` explicitly.

## Runtime Packages

Runtime pip installs are useful for demos and local exploration only. Production
installs should set `airflow.pipPackages.installAtRuntime=false` and use the
official pinned image unless your DAGs require extra packages. Build and pin a
derivative image only for those extra dependencies.

Optional dependency profiles are available:

- `trino-iceberg`
- `azure-blob`
- `pandas`

Example:

```yaml
airflow:
  pipPackages:
    enabledProfiles:
      - trino-iceberg
      - azure-blob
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
      azure_blob_connection: wasbs://account:key@container
```

For production, prefer `airflow.connections.existingSecretName`.

## Production Image

The production profiles use the official `apache/airflow:3.2.1` image pinned by
digest. That image includes:

- `apache-airflow-providers-openlineage`
- `apache-airflow-providers-fab`

If your DAGs need additional providers or organization-standard Python
libraries, publish a derivative image and pin it by digest. At minimum, a
production Airflow image should include:

- provider packages needed by your DAGs, such as Trino, cloud storage, or
  warehouse providers
- any organization-standard Python libraries imported by DAG code

Configure the image with:

```yaml
airflow:
  defaultAirflowRepository: apache/airflow
  defaultAirflowTag: "3.2.1"
  defaultAirflowDigest: sha256:069285a766069fc32c6c3a6d6dafc3838936d8b9e71e9e2184126d96b2b8452a
  images:
    airflow:
      repository: apache/airflow
      tag: "3.2.1"
      digest: sha256:069285a766069fc32c6c3a6d6dafc3838936d8b9e71e9e2184126d96b2b8452a
  pipPackages:
    installAtRuntime: false
```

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

Gateway auth protects the Airflow route, but Airflow still needs app-native auth
for Airflow RBAC, API authorization, and user/session state. Enable Airflow's
FAB OAuth integration with:

```yaml
airflow:
  keycloakWebSSO:
    enabled: true
    oidcClientSecretName: data-eng-airflow-web-oidc-client
    defaultRole: Viewer
```

The secret must contain:

- `client-id`
- `client-secret`
- `issuer-url`

The Keycloak client redirect URI must include:

```text
https://<airflow-host>/auth/oauth-authorized/keycloak
```

## Metrics

Metrics are enabled through the upstream chart's StatsD exporter. Keep
`airflow.statsd.enabled=true`, scrape the StatsD service, and alert on scheduler
heartbeat, failed DAG runs, queued/running task saturation, and metadata database
connectivity.
