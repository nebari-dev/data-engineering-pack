# Changelog

## 0.1.0-alpha.0

Initial alpha chart for Nebari-native data engineering services.

### Current Support Level

This release is a production-candidate chart, not a production-certified
release. It includes production guardrails and local end-to-end validation, but
production certification still requires environment-specific validation against
managed Airflow databases, broker/result backend services, managed Marquez
PostgreSQL, prebuilt/scanned Airflow images, and real GitOps secrets.

### Production Readiness Work Included

- `global.production=true` guardrails for unsafe production values.
- Production profile expectations for prebuilt Airflow images and external
  Airflow/Marquez backing services.
- Controlled Marquez migration Job support.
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
- Pin production images by digest.
- Run vulnerability scans for production images.
- Generate SBOM/provenance for any images maintained by this project.
- Test backup and restore against production-like managed services.
- Keep browser E2E passing with NetworkPolicies enabled.

