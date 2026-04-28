# Deployment Recipes

## Nebari/NIC Demo

```bash
kubectl create namespace data-engineering --dry-run=client -o yaml | kubectl apply -f -
kubectl label namespace data-engineering nebari.dev/managed=true --overwrite

helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set marquez.postgresql.auth.password=<marquez-password>
```

Expected URLs:

- `https://airflow.<nebari-base-domain>/`
- `https://lineage.<nebari-base-domain>/`

## Nebari Demo With Hardened Resources

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  -f values-hardened.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set marquez.postgresql.auth.password=<marquez-password>
```

## Production With Managed Databases

Create the Airflow and Marquez database/broker secrets first, then render with:

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  -f values-production.yaml
```

Replace the placeholder Airflow image in `values-production.yaml` with an image
that already contains OpenLineage and your provider packages.

## ArgoCD Production

Use `examples/argocd/application.yaml` as the starting point. For deterministic
GitOps, add `values-gitops.yaml` or `values-production.yaml` to the Helm value
files and create all referenced secrets out-of-band.

The ArgoCD example:

- fixes `releaseName` to `data-eng`
- labels the namespace with `nebari.dev/managed=true`
- enables `ServerSideApply=true`

## Private DAG Repository

HTTPS secret:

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

SSH secret:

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

SSH values must include `knownHosts`:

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

## Keycloak Web SSO For Airflow

NebariApp gateway auth protects the route. Airflow app-native Keycloak SSO is
separate and should be enabled for Airflow RBAC:

```yaml
airflow:
  keycloakWebSSO:
    enabled: true
    oidcClientSecretName: data-eng-airflow-web-oidc-client
    defaultRole: Viewer
```

The secret must contain `client-id`, `client-secret`, and `issuer-url`.

## Lineage Smoke Test

After install, emit a deterministic OpenLineage event to Marquez from inside the
Airflow API server pod:

```bash
./scripts/emit-openlineage-smoke.sh
```

Then validate the browser UI includes the emitted job:

```bash
EXPECT_MARQUEZ_TEXT=nebari_pack_smoke \
NEBARI_BASE_DOMAIN=<nebari-base-domain> \
./scripts/validate-nebari-browser.cjs
```

For a DAG-based smoke test, copy `examples/airflow-dags/openlineage_smoke.py`
into your configured DAG repository and trigger `openlineage_smoke` in Airflow.
