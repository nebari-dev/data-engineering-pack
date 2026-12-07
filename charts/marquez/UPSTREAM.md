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

From pack root, register Bitnami repository before restoring locked dependencies:

```bash
helm repo add bitnami https://charts.bitnami.com/bitnami
helm dependency build charts/marquez
```

For dependency upgrades, run
`helm dependency update charts/marquez` and commit updated dependency
declarations, lockfile and archives together.

The Marquez pod template has a `checksum/config` annotation with the SHA-256 of
`config.yml`, so Marquez restarts when its configuration changes. Upstream has
no such annotation.

Database retention guard backported from [Marquez PR #3119](https://github.com/MarquezProject/marquez/pull/3119),
commit `85d8845b6f3e4aefd45f83006b0b8f736402064a`.
