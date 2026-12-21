---
title: CI/CD and Releasing
description: "What each CI workflow checks, and how chart releases and docs deploys happen."
---

## Workflows

See [Local Development](/local-development/) for commands to lint, render and test the pack.
See [CI coverage](https://github.com/nebari-dev/data-engineering-pack/blob/main/ci/README.md)
for validation scope and [workflow files](https://github.com/nebari-dev/data-engineering-pack/tree/main/.github/workflows)
for triggers and tool pins.

### What CI does not cover

- Browser login and Airflow roles. [Verify access](/operations/#browser-validation)
  on target cluster.
- Argo CD synchronization and recovery. See [Argo CD deployment](/deployment/#argocd--gitops).
- Production profiles against real external databases and secrets.

## Releasing the chart

1. Update `version` in `Chart.yaml` following
   [pack version conventions](https://github.com/nebari-dev/software-pack-template/blob/main/docs/release-readiness-checklist.md#version-tagging-convention).
2. If dependencies changed, rebuild and commit `Chart.lock`.
3. Add an entry to
   [`CHANGELOG.md`](https://github.com/nebari-dev/data-engineering-pack/blob/main/CHANGELOG.md).
4. Merge to `main`.

Changes to `Chart.yaml` or `Chart.lock` on `main` trigger
[Release Chart](https://github.com/nebari-dev/data-engineering-pack/blob/main/.github/workflows/release.yaml).
It attaches packaged chart to GitHub release `nebari-data-engineering-pack-<version>`
and updates `index.yaml` on `gh-pages`. If release already exists, workflow
skips both steps. Check index separately after partial publication.

## Docs deploys

Changes under `docs/`, to `scripts/check-links.sh` or to
[Docs workflow](https://github.com/nebari-dev/data-engineering-pack/blob/main/.github/workflows/docs.yml)
trigger builds and link checks.

- Pull requests from this repository publish Cloudflare Pages previews and
  update one preview comment. Forks run build and link checks only.
- Pushes to `main` publish [pack documentation](https://packs.nebari.dev/data-engineering-pack/).
- Closing pull requests triggers preview cleanup for branches in this repository.

Deployment requires `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`.
