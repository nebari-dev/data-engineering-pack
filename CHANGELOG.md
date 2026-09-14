# Changelog

## 0.1.0-alpha.1

- Add example lint and NebariApp operator readiness coverage in CI.
- Allow an existing Secret for the in-cluster Marquez database and document its keys.
- Reduce smoke-cluster disk usage and stop waiting when capacity or startup fails.
- Document pack components, prerequisites, limitations, and experimental maturity.
- Use the pack's Git source in the ArgoCD example and remove demo-only dependencies.

## 0.1.0-alpha.0

Initial alpha chart for Nebari-native data engineering services.

### Current Support Level

This release is a production-candidate chart, not a production-certified
release. It includes production guardrails and local end-to-end validation, but
production certification still requires environment-specific validation against
managed Airflow databases, broker/result backend services, managed Marquez
PostgreSQL, vulnerability review of pinned runtime image references, and real
GitOps secrets.

### Production Readiness Work Included

- `global.production=true` guardrails for unsafe production values.
- Production profile expectations for digest-pinned official Airflow/Marquez
  images and external Airflow/Marquez backing services.
- Controlled Marquez migration Job support.
- CI smoke validation for the controlled Marquez migration Job path.
- NetworkPolicy profile for gateway-to-service, Airflow-to-Marquez, and
  Marquez-Web-to-API traffic.
- Local browser E2E wrapper for install, upgrade, OpenLineage smoke validation,
  Airflow UI validation, Marquez UI validation, and uninstall.
- Optional DAG-driven OpenLineage E2E validation for local clusters.
- Local/demo database backup helper for chart-managed PostgreSQL.

### Release Checklist Before Non-Alpha

- Validate production ArgoCD sync with pre-created production secrets.
- Validate managed Airflow metadata DB, broker, and result backend.
- Validate managed Marquez PostgreSQL with SSL and controlled migrations.
- Run vulnerability scans for production images.
- Generate SBOM/provenance for any images maintained by this project.
- Confirm backup and restore procedures with the managed services that own
  production Airflow and Marquez state.
- Keep browser E2E passing with NetworkPolicies enabled.
