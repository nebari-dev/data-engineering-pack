# Deployment Profiles

This chart is meant to support a few deployment shapes without changing the
core install workflow.

## Nebari Demo

Use `values-nebari.yaml` for a Nebari-friendly demo baseline:

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set marquez.postgresql.auth.password=<marquez-password>
```

This profile keeps DAG GitSync disabled until you provide a repository and uses
in-cluster Marquez PostgreSQL by default.

## Hardened Baseline

Layer `values-hardened.yaml` for a production-oriented baseline that is still
usable on generic Kubernetes storage:

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  -f values-hardened.yaml \
  --set global.nebari.baseDomain=<nebari-base-domain> \
  --set marquez.postgresql.auth.password=<marquez-password>
```

This profile adds predictable resources, GitOps-friendly Airflow jobs, Marquez
API/Web resources, and Marquez PodDisruptionBudgets.

## Production

Layer `values-production.yaml` after `values-nebari.yaml` and replace the
placeholder image and secret names before installing:

```bash
helm upgrade --install data-eng . \
  --namespace data-engineering \
  -f values-nebari.yaml \
  -f values-production.yaml
```

The production profile assumes:

- prebuilt Airflow image with required providers installed
- externally managed Airflow database, result backend, and broker secrets
- externally managed Marquez PostgreSQL
- stable Fernet/API/JWT secrets for Airflow
- Airflow app-native Keycloak SSO enabled

## ArgoCD / GitOps

Use `examples/argocd/application.yaml` as the starting point. For deterministic
rendering, layer `values-gitops.yaml` or `values-production.yaml` and create the
referenced secrets out-of-band with External Secrets, Sealed Secrets, SOPS, or
your cluster secret manager.

The ArgoCD example:

- fixes `releaseName` to `data-eng`
- labels the namespace with `nebari.dev/managed=true`
- enables `ServerSideApply=true`

Edit `repoURL`, `global.nebari.baseDomain`, DAG GitSync values, and secret names
before applying:

```bash
kubectl apply -f examples/argocd/application.yaml
```

Common GitOps/production secrets:

- `data-eng-airflow-fernet-key`
- `data-eng-airflow-api-secret-key`
- `data-eng-airflow-jwt-secret`
- `data-eng-airflow-metadata`
- `data-eng-airflow-result-backend`
- `data-eng-airflow-broker-url`
- `data-eng-airflow-redis`
- `data-eng-marquez-db`

Do not rely on Helm-generated random secrets for GitOps production installs.
