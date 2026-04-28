# ArgoCD Example

This folder contains a GitOps example for deploying `nebari-data-engineering-pack` as an ArgoCD `Application`.

## Files

- `application.yaml`: baseline ArgoCD Application

## Usage

1. Edit `repoURL` in `application.yaml`.
2. Set `.spec.source.helm.values.global.nebari.baseDomain` in `application.yaml`.
2. Set your DAG Git repo in `.spec.source.helm.values`.
3. Apply the Application:

```bash
kubectl apply -f examples/argocd/application.yaml
```

## Notes

- The app points to the chart root (`path: .`) and uses `values-nebari.yaml`.
- Hostnames are derived as `airflow.<baseDomain>` and `lineage.<baseDomain>` unless explicitly overridden.
- Inline `helm.values` in the Application can override any values from `values-nebari.yaml`.
- If your DAG repo is private, create and reference `airflow.dags.gitSync.credentialsSecret` or `airflow.dags.gitSync.sshKeySecret`.
