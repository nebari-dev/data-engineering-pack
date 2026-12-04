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

Database retention guard backported from [Marquez PR #3119](https://github.com/MarquezProject/marquez/pull/3119),
commit `85d8845b6f3e4aefd45f83006b0b8f736402064a`.
