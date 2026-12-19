# data-engineering-pack

> **Experimental** · For contributor development. See [maturity levels](https://github.com/nebari-dev/software-pack-template/blob/main/docs/release-readiness-checklist.md#maturity-levels).

Data engineers can schedule workflows in Airflow and inspect lineage in
Marquez. Nebari provides routing, TLS and Keycloak login.

## Versions

| Component | Version source |
| --- | --- |
| NIC and Nebari operator | `v0.19.0` with operator `v0.2.0` for [Airflow login and role tests](https://github.com/nebari-dev/data-engineering-pack/pull/42) |
| Nebari operator in CI | [Integration workflow](.github/workflows/test-integration.yaml) |
| Airflow and Marquez | [Chart dependencies](Chart.yaml) and [runtime images](values.yaml) |
| Helm, Python, PyYAML and kubeconform | [Lint workflow](.github/workflows/lint.yaml) |
| Node.js for documentation | [docs/package.json](docs/package.json) |

## Prerequisites

- Nebari with Envoy Gateway serving HTTPS on port 443, cert-manager and Keycloak
  configured to return full group paths for Airflow.
- DNS pointing `airflow.<baseDomain>`, `lineage.<baseDomain>` and
  `api.lineage.<baseDomain>` to Envoy Gateway.
- Default StorageClass for PostgreSQL, Redis and Airflow logs.
  See [storage sizing](https://packs.nebari.dev/data-engineering-pack/installation/#sizing).
- Access to PyPI and GitHub for Airflow runtime dependencies.

## Quick start

### Helm

Use Bash, Helm and `kubectl` with permission to create and label namespaces.

Set `NEBARI_BASE_DOMAIN` to your cluster domain. Use random alphanumeric
characters for `MARQUEZ_POSTGRES_PASSWORD` and reuse this password for upgrades.

Run from repository root. This install skips demo GitSync and connection Secrets.

```bash
bash scripts/build-chart-dependencies.sh
kubectl create namespace data-engineering --dry-run=client -o yaml | kubectl apply -f -
kubectl label namespace data-engineering nebari.dev/managed=true --overwrite
```

For [private CA trust](https://packs.nebari.dev/data-engineering-pack/airflow/#private-ca-trust),
confirm NIC provides `nebari-trust-bundle` in `data-engineering` and add
`-f values-nebari-ca.yaml` after `-f values-nebari.yaml`.

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  --set-string global.nebari.baseDomain="${NEBARI_BASE_DOMAIN:?}" \
  --set airflow.dags.gitSync.enabled=false \
  --set airflow.connections.enabled=false \
  --set-string marquez.postgresql.auth.password="${MARQUEZ_POSTGRES_PASSWORD:?}"

kubectl -n data-engineering wait nebariapp -l app.kubernetes.io/instance=data-eng \
  --for=condition=Ready --timeout=180s
kubectl -n data-engineering get pods
```

Wait for workloads to become ready and all three NebariApps to report `Ready`.
Ask your Keycloak administrator to add your account to `airflow-viewer` or
another [Airflow access group](https://packs.nebari.dev/data-engineering-pack/airflow/#roles-and-groups).
Sign in at `https://airflow.<baseDomain>/`. Run `./scripts/emit-openlineage-smoke.sh`
and look for `nebari_pack_smoke` at `https://lineage.<baseDomain>/`.

### Argo CD

See [Argo CD deployment](examples/argocd/README.md).

## Known Limitations

- Demo databases run inside Kubernetes. [Production profiles](https://packs.nebari.dev/data-engineering-pack/deployment/#production)
  require external databases, stable Secrets and backups.
- Minimum CPU and memory requirements remain unverified. Size workers for
  concurrent tasks using [resource settings](values-hardened.yaml).
- Airflow denies login when Keycloak returns only short group names.
  [Verify browser access](https://packs.nebari.dev/data-engineering-pack/operations/#browser-validation)
  even when all NebariApps report `Ready`.

## More information

[Pack documentation](https://packs.nebari.dev/data-engineering-pack/) ·
[Contributing](CONTRIBUTING.md)
