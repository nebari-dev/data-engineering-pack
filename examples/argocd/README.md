# ArgoCD Example

This folder contains a GitOps example for deploying `nebari-data-engineering-pack` as an ArgoCD `Application`.

## Files

- `application.yaml`: baseline ArgoCD Application with Nebari namespace metadata

## Usage

1. Register the pack's Git repository with ArgoCD and allow it in your project's
   source repositories. Supply repository credentials when required.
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

- Application tracks `main` and renders chart root with `values-nebari.yaml`
  followed by `values-argocd.yaml`. Pin `targetRevision` to reviewed release commit.
- DAG GitSync and connection bootstrap are disabled to avoid requiring the
  demo repository and its secrets. Enable them with your own repository
  settings and connection Secret when needed.
- The Helm release name is fixed to `data-eng` so generated NebariApp names are predictable.
- The destination namespace is labeled with `nebari.dev/managed=true` through ArgoCD managed namespace metadata.
- Hostnames are derived as `airflow.<baseDomain>`, `lineage.<baseDomain>`, and
  `api.lineage.<baseDomain>` unless explicitly overridden.
- Inline `helm.values` overrides selected profile settings.
- The Application uses sync wave `10`, matching the NIC software-pack ordering convention.
- `ServerSideApply=true` is enabled to align with Nebari/NIC reconciliation patterns.
- If your DAG repo is private, create and reference `airflow.dags.gitSync.credentialsSecret`.
  For private GitHub organizations that disable deploy keys, use HTTPS
  credentials from a fine-scoped token or GitHub App installation token.

## Bootstrap Jobs

`values-argocd.yaml` configures migration and optional user creation as `Sync`
hooks. Migration uses wave `0` with database resources. User creation uses wave
`1` after migration and workload readiness. Nebari SSO profile disables user
creation through `airflow.createUserJob.enabled`.

Argo deletes successful hooks. Failed hooks retain diagnostics until next sync.
`BeforeHookCreation` recreates fixed name Jobs before retries and upgrades.
TTL cleanup stays disabled. Bootstrap Jobs omit unrelated custom environment
injection. Provision referenced database and signing Secrets before synchronization.
Move required shared database environment settings into
`airflow.migrateDatabaseJob.env` and `airflow.createUserJob.env`. Use images
containing required providers. See [bootstrap environment guidance](../../docs/deployment.md#argocd--gitops).

Wait for completed Argo operation, `Synced` source revision and `Healthy` workloads.
Successful hook deletion should preserve readiness during later refreshes.
Use full hook synchronization. Resource selected sync and apply strategy skip hooks.
