# ArgoCD Example

This folder contains a GitOps example for deploying `nebari-data-engineering-pack` as an ArgoCD `Application`.

## Files

- `application.yaml`: baseline ArgoCD Application with Nebari namespace metadata

## Usage

1. Edit `repoURL` in `application.yaml`.
2. Set `.spec.source.helm.values.global.nebari.baseDomain` in `application.yaml`.
3. Set your DAG Git repo in `.spec.source.helm.values`.
4. Apply the Application:

```bash
kubectl apply -f examples/argocd/application.yaml
```

## Notes

- The app points to the chart root (`path: .`) and uses `values-nebari.yaml`.
- The Helm release name is fixed to `data-eng` so generated NebariApp names are predictable.
- The destination namespace is labeled with `nebari.dev/managed=true` through ArgoCD managed namespace metadata.
- Hostnames are derived as `airflow.<baseDomain>` and `lineage.<baseDomain>` unless explicitly overridden.
- Inline `helm.values` in the Application can override any values from `values-nebari.yaml`.
- The Application uses sync wave `10`, matching the NIC software-pack ordering convention.
- `ServerSideApply=true` is enabled to align with Nebari/NIC reconciliation patterns.
- If your DAG repo is private, create and reference `airflow.dags.gitSync.credentialsSecret`.
  For private GitHub organizations that disable deploy keys, use HTTPS
  credentials from a fine-scoped token or GitHub App installation token.
