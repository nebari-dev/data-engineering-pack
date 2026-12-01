# Upstream

Vendored from the Marquez Helm chart at:

```text
https://github.com/MarquezProject/marquez/tree/main/chart
```

Chart version: `0.51.1`

Local changes:

```text
Nebari parent-chart integration, digest-aware image values, and production-profile compatibility.
```

Marquez dependencies are committed under `charts/marquez/charts/`.
Root dependency builds use these bundled archives.

From pack root, use `helm dependency build charts/marquez` to restore
locked dependencies. For dependency upgrades, run
`helm dependency update charts/marquez` and commit updated dependency
declarations, lockfile and archives together.
