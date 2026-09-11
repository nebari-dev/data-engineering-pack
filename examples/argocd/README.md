# ArgoCD Example

This folder contains a GitOps example for deploying `nebari-data-engineering-pack` as an ArgoCD `Application`.

## Files

- `application.yaml`: baseline ArgoCD Application with Nebari namespace metadata

## Usage

1. Allow the pack's Helm repository in your ArgoCD project's source repositories.
2. Set `global.nebari.baseDomain` in the inline `spec.source.helm.values` block.
3. Create the `data-engineering` namespace and provision a Secret named
   `data-eng-marquez-postgresql` there, using your secret manager. It must contain
   `postgres-password` for the database administrator and `password` for the
   Marquez database user. Keep these credentials stable across syncs.
4. Apply the Application from a cluster with ArgoCD installed:

```bash
kubectl apply -f examples/argocd/application.yaml
```

## Notes

- The app uses the pack's Helm repository, pins the chart release in
  `targetRevision`, and applies the packaged `values-nebari.yaml` profile.
- DAG GitSync and connection bootstrap are disabled to avoid requiring the
  demo repository and its secrets. Enable them with your own repository
  settings and connection Secret when needed.
- The Helm release name is fixed to `data-eng` so generated NebariApp names are predictable.
- The destination namespace is labeled with `nebari.dev/managed=true` through ArgoCD managed namespace metadata.
- Hostnames are derived as `airflow.<baseDomain>`, `lineage.<baseDomain>`, and
  `api.lineage.<baseDomain>` unless explicitly overridden.
- Inline `helm.values` in the Application can override any values from `values-nebari.yaml`.
- The Application uses sync wave `10`, matching the NIC software-pack ordering convention.
- `ServerSideApply=true` is enabled to align with Nebari/NIC reconciliation patterns.
- If your DAG repo is private, create and reference `airflow.dags.gitSync.credentialsSecret`.
  For private GitHub organizations that disable deploy keys, use HTTPS
  credentials from a fine-scoped token or GitHub App installation token.
