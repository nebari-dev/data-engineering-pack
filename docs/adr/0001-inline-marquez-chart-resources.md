# ADR-0001: Inline Marquez Chart Resources

## Status

Proposed

## Date

2026-05-19

## Context

This pack deploys Airflow through the upstream Apache Airflow Helm chart, then
adds Nebari-specific integration around it. Marquez is different in the current
implementation: the pack renders Marquez API, Marquez Web, optional in-cluster
PostgreSQL, migration jobs, service accounts, network policies, and PDBs
directly.

Marquez also has an upstream Helm chart. The question is whether this pack
should depend on that chart and keep only NebariApp, NetworkPolicy, and
validation glue locally.

## Decision Drivers

- Keep the initial pack reviewable and predictable for Nebari-specific routing,
  auth, lineage, and production guardrails.
- Preserve tight control over Marquez API/Web split routing through NebariApp:
  `lineage.<baseDomain>` for Web and `api.lineage.<baseDomain>` for API.
- Keep Airflow OpenLineage defaults, Marquez service names, migration behavior,
  and production validation in one chart-level contract.
- Avoid introducing a second dependency integration before the first production
  profiles and e2e validation are proven.

## Considered Options

1. Use the upstream Marquez Helm chart as a dependency.
2. Keep Marquez resources inline in this pack.

## Decision Outcome

Chosen option: **keep Marquez resources inline for the initial pack**.

This is a release-scoping decision, not a statement that the upstream chart
cannot satisfy the Nebari integration goals. The upstream chart already renders
separate Marquez API and Web Services, has configurable database settings, and
can be wrapped by a parent chart. A dependency-based implementation is likely
viable if the parent chart supplies the Nebari-specific NebariApp,
NetworkPolicy, PDB, validation, and migration glue.

The current inline implementation keeps the first release focused on proving the
Nebari contract before adding a second upstream dependency boundary. The inline
resources are not intended to be a permanent fork of Marquez packaging. They are
a local integration boundary while the pack validates:

- NebariApp routing for separate Marquez Web and API hostnames.
- Airflow-to-Marquez OpenLineage defaults.
- Production guardrails for external databases, image digests, and controlled
  migration jobs.
- NetworkPolicy behavior for gateway, Airflow, Marquez Web, Marquez API, and
  optional in-cluster PostgreSQL traffic.

## Consequences

Good:

- The pack owns the full Marquez operational contract it validates.
- Production guardrails can fail render before a partially compatible upstream
  chart configuration reaches a cluster.
- Service names and routing defaults stay stable for Airflow OpenLineage and
  NebariApp integration.

Bad:

- The pack must track Marquez Kubernetes changes directly.
- Upstream Marquez Helm chart improvements are not inherited automatically.
- Template surface area is larger than a thin dependency wrapper.
- This duplicates some behavior already available in the upstream chart.

## Follow-Up

Reevaluate this decision after the initial pack lands and has passing Nebari e2e
validation. A migration to the upstream Marquez chart should be preferred if the
wrapper can preserve the same rendered Nebari contract for hostnames, API/Web
service routing, Airflow OpenLineage defaults, migrations, external database
production mode, NetworkPolicies, PDBs, and validation failures with less local
template ownership.
