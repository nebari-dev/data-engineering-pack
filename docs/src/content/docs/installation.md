---
title: Installation
description: "Prerequisites, chart source, NebariApp integration, and auth configuration."
---

For installation commands, see [Quickstart](/quickstart/).

## Prerequisites

### Nebari platform

- Nebari with Envoy Gateway, cert-manager and Keycloak. See
  [tested NIC release and tool versions](https://github.com/nebari-dev/data-engineering-pack#versions).
- HTTPS on port 443 for all pack hostnames. Keycloak callbacks omit explicit ports.
- Full Keycloak group paths for [Airflow roles](/airflow/#roles-and-groups).
- Namespace labeled `nebari.dev/managed=true` for NebariApp reconciliation.
- DNS pointing `airflow.<baseDomain>`, `lineage.<baseDomain>` and
  `api.lineage.<baseDomain>` to Envoy Gateway. Configure certificate issuance
  for all three hostnames.
- For private issuers, check [Airflow CA trust](/airflow/#private-ca-trust).

### Sizing

Configure default StorageClass for [demo volumes](/deployment/#storage).
Each worker and triggerer replica requests its own log volume.
See [capacity notes](/operations/#capacity-notes) for CPU and memory planning.

### External dependencies

Demo pods install Python packages at startup. Allow access to PyPI and
GitHub for package downloads and constraints.

[Production](/deployment/#production) lists external services and Secrets.

## Get the chart

From repository root, run `bash scripts/build-chart-dependencies.sh` before
installing from `.`.

For GitOps deployment, see
[Argo CD example](https://github.com/nebari-dev/data-engineering-pack/blob/main/examples/argocd/README.md)
and [ArgoCD / GitOps](/deployment/#argocd--gitops).

## NebariApp integration

By default, Nebari operator provisions routes, TLS certificates
and Keycloak clients for all three endpoints. Airflow and Marquez Web get
Launchpad tiles.

| Default hostname | Backend | Auth |
| --- | --- | --- |
| `airflow.<baseDomain>` | Airflow API server, port 8080 | Airflow OAuth when SSO is enabled |
| `lineage.<baseDomain>` | Marquez Web, port 80 | Gateway |
| `api.lineage.<baseDomain>` | Marquez API, port 80 | Gateway |

Set `global.nebari.baseDomain` for default hostnames. Production requires it
even with explicit `nebariapp.<component>.hostname` overrides.

See [Disable bundled Marquez](/lineage/#disable-bundled-marquez) for route and lineage settings.

## Auth configuration

| Setting | Base<br>`values.yaml` | Nebari<br>`values-nebari.yaml` | Production<br>`values-production.yaml` |
| --- | --- | --- | --- |
| All three NebariApps enabled | Yes | Inherited | Inherited |
| Airflow `enforceAtGateway` | `false` | Inherited | Inherited |
| `airflow.keycloakWebSSO.enabled` | `false` | `true` | `true` |

See [Auth Flow](/auth-flow/) for login paths and [Airflow Keycloak SSO](/airflow/#keycloak-sso)
for group membership, client credentials and callbacks.

## Verify the install

Check [workload readiness](/quickstart/#4-wait-for-readiness),
[login and lineage](/quickstart/#5-send-a-lineage-event) and
[browser access](/operations/#browser-validation).
