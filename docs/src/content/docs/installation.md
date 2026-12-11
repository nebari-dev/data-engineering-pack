---
title: Installation
description: "Prerequisites, chart source, NebariApp integration, and auth configuration."
---

This page covers what a cluster needs before you install the pack, where the
chart comes from, and the settings every install has to make. For the shortest
path, see the [Quickstart](/quickstart/).

## Prerequisites

### Nebari platform

- A Nebari (NIC) cluster with the Nebari operator, Envoy Gateway, cert-manager,
  and Keycloak configured.
- CI tests against nebari-operator `v0.1.0-alpha.19`. The pinned version lives
  in the
  [integration workflow](https://github.com/nebari-dev/data-engineering-pack/blob/main/.github/workflows/test-integration.yaml).
- The target namespace must carry the `nebari.dev/managed=true` label. Without
  it the operator ignores the pack's `NebariApp` resources:

  ```bash
  kubectl label namespace data-engineering nebari.dev/managed=true --overwrite
  ```

- DNS for the Airflow, Marquez Web, and Marquez API hostnames must point at the
  gateway, and the operator must be able to issue TLS certificates for them.

The pack also installs on clusters without the Nebari operator. Set
`nebariapp.enabled=false` and route to the Services yourself.

### Sizing

Minimum sizing has not been established. Needs depend on DAG concurrency, task
memory, and metadata volume. Start from the requests and limits in
[`values-hardened.yaml`](https://github.com/nebari-dev/data-engineering-pack/blob/main/values-hardened.yaml)
and size workers for your DAGs. The demo profile also needs a default
StorageClass for the Airflow and Marquez PostgreSQL volumes.

### External dependencies

The demo profile runs everything in the cluster. Production profiles expect you
to provide:

- a PostgreSQL database for Airflow metadata
- a broker and result backend for the Celery executor
- a PostgreSQL database for Marquez
- Secrets for the Airflow Fernet, API, and JWT keys, created before install
- a remote log store for Airflow task logs

See [Production](/deployment/#production) for the full list and the checks the
chart enforces.

## Get the chart

:::note
The chart is not yet published to a Helm repository. Track
[issue #6](https://github.com/nebari-dev/data-engineering-pack/issues/6) for
that work.
:::

Today there are two sources:

- **A repository checkout.** Build the dependencies and install from `.`:

  ```bash
  helm repo add apache-airflow https://airflow.apache.org
  helm repo add bitnami https://charts.bitnami.com/bitnami
  helm dependency build charts/marquez
  helm dependency build .
  ```

- **A GitHub release.** Each chart version is attached as a `.tgz` to a release
  named `nebari-data-engineering-pack-<version>` on the
  [releases page](https://github.com/nebari-dev/data-engineering-pack/releases).
  Download it and install the file directly.

For Argo CD, point an `Application` at this repository. See the
[Argo CD example](https://github.com/nebari-dev/data-engineering-pack/blob/main/examples/argocd/README.md)
and [ArgoCD / GitOps](/deployment/#argocd--gitops).

## Pick a profile

Layer one or more profile files from the repository root. Profiles are
described in [Deployment Profiles](/deployment/) and listed in
[Configuration](/configuration/#profiles).

## NebariApp integration

The chart creates three `NebariApp` resources. The operator turns each into an
HTTPRoute, a TLS certificate, a Launchpad tile, and an optional Keycloak client.

| NebariApp | Default hostname | Backend | Auth |
| --- | --- | --- | --- |
| `<release>-nebari-data-engineering-pack-airflow` | `airflow.<baseDomain>` | Airflow API server, port 8080 | App-native OAuth |
| `<release>-nebari-data-engineering-pack-marquez` | `lineage.<baseDomain>` | Marquez Web, port 80 | Gateway |
| `<release>-nebari-data-engineering-pack-marquez-api` | `api.lineage.<baseDomain>` | Marquez API, port 80 | Gateway |

`global.nebari.baseDomain` has no default. Set it, or set every hostname
explicitly under `nebariapp.<component>.hostname`.

If you turn off a component, turn off its route too, unless the route points at
a service you run elsewhere:

```yaml
marquez:
  enabled: false
nebariapp:
  marquez:
    enabled: false
  marquezApi:
    enabled: false
```

## Auth configuration

Marquez Web and the Marquez API use gateway auth. Envoy Gateway runs the
Keycloak login before any request reaches the Service.

Airflow uses its own Keycloak OAuth login, so its RBAC knows who the user is.
The operator provisions the Keycloak client and writes its credentials to a
Secret named `<NebariApp name>-oidc-client`. The demo profile turns this on
with `defaultRole: Admin`, so every Keycloak user is an Airflow admin. Lower it
on any shared cluster:

```yaml
airflow:
  keycloakWebSSO:
    enabled: true
    oidcClientSecretName: "{{ .Release.Name }}-nebari-data-engineering-pack-airflow-oidc-client"
    defaultRole: Viewer
```

Rendering fails if `oidcClientSecretName` does not match the Secret the operator
will create, and the error names the expected value.

See [Auth Flow](/auth-flow/) for how the two models differ, and
[Airflow Keycloak SSO](/airflow/#keycloak-sso) for role mapping and the other
supported setups.

## Verify the install

```bash
kubectl -n data-engineering get nebariapp
./scripts/emit-openlineage-smoke.sh
```

For a full browser check against a real cluster, see
[Local E2E Validation](/operations/#local-e2e-validation).

## Known limitations

- The demo profile keeps state in the cluster. It is not a production setup.
- Operator CI covers resource reconciliation only. Browser login and group-based
  access still need checking in your environment.
- Airflow and Marquez are the only integrated tools today. Adding another tool
  needs integration work around the shared platform and metadata contracts.
- Keycloak groups do not grant Airflow roles yet. The operator sends full group
  paths such as `/airflow-admin`, so every user gets `defaultRole`
  ([#26](https://github.com/nebari-dev/data-engineering-pack/issues/26)).
- Airflow does not trust private or self-signed certificate authorities. On
  such clusters, for example NIC with `certificate.type: selfsigned`, Airflow
  login fails with `CERTIFICATE_VERIFY_FAILED`
  ([#24](https://github.com/nebari-dev/data-engineering-pack/issues/24)).
- The gateway must serve HTTPS on port 443. nebari-operator v0.2.0 creates
  per-app listeners on 443 and Keycloak redirect URIs without a port. On other
  ports, the pack hostnames return 404 and login fails.
