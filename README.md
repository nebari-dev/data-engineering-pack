# data-engineering-pack

> **Experimental** — for contributor development. Installation and behavior are
> not yet guaranteed. See the [maturity levels](https://github.com/nebari-dev/software-pack-template/blob/main/docs/release-readiness-checklist.md#maturity-levels).

A Nebari software pack for standing up a data-engineering workspace with
orchestration, lineage, metadata, and Nebari-native access patterns.

The pack is organized around data-engineering concerns rather than a fixed
toolset. It is intentionally modular: operators can enable or disable individual
components, and integrations should use open standards such as OpenLineage so
tools serving the same concern can be interchanged as the pack evolves. Airflow
is the current orchestration engine; the pack is intended to support other
orchestrators too.

## Get started

- [Quickstart](https://packs.nebari.dev/data-engineering-pack/quickstart/) for Airflow and Marquez on Nebari.
- [Configuration](https://packs.nebari.dev/data-engineering-pack/configuration/#profiles) for available profiles.
- [Argo CD example](examples/argocd/README.md) for GitOps installation.

## Known Limitations

- The demo profile stores state in the cluster and is not a production setup.
  Production profiles require external databases, durable secrets, and backup
  procedures; see [deployment profiles](https://packs.nebari.dev/data-engineering-pack/deployment/).
- Minimum cluster sizing has not been established. Resource needs depend on
  DAG concurrency, task memory, and metadata volume.
- Operator CI covers resource reconciliation. Browser login and group-based
  access must still be verified in the target environment using the
  [end-to-end validation procedure](https://packs.nebari.dev/data-engineering-pack/operations/#local-e2e-validation).
- Airflow and Marquez are the current tool integrations. Adding another tool
  requires integration work around the shared platform and metadata contracts.

## Documentation

[Pack documentation](https://packs.nebari.dev/data-engineering-pack/)

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for issue and pull request guidance.

## Repository Layout

- `templates/` - chart-owned Kubernetes resources and helpers
- `examples/` - ArgoCD, Airflow DAG and [data contract gated delivery](examples/ukeire/README.md) examples
- `ci/` - lint rules and CI coverage documentation
- `docs/` - Astro and Starlight source for the [docs site](https://packs.nebari.dev/data-engineering-pack/)
- `scripts/` - chart and example lint, operator and workload validation, browser checks, and backup helpers
- `values*.yaml` - install profiles and operational overlays
