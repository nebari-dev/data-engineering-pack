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

Nested dependencies are bundled under `charts/` according to `Chart.lock`.
After dependency updates, run `helm dependency build charts/marquez` from pack
root and commit refreshed archives with lockfile. Root dependency preparation
uses bundled archives during Git deployments.
