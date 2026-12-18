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

- Browser login and group-based access. Run
  [Local E2E Validation](/operations/#local-e2e-validation) against a real
  cluster.
- Argo CD sync behavior. Run `scripts/validate-local-argocd.sh`. See
  [ArgoCD / GitOps](/deployment/#argocd--gitops).
- Production profiles against real external databases and secrets.

## Releasing the chart

1. Update `version` in `Chart.yaml`. Use a SemVer pre-release suffix, such as
   `0.1.0-alpha.2`, while the pack is experimental.
2. If dependencies changed, rebuild and commit `Chart.lock`.
3. Add an entry to
   [`CHANGELOG.md`](https://github.com/nebari-dev/data-engineering-pack/blob/main/CHANGELOG.md).
4. Merge to `main`.

The Release Chart workflow then builds dependencies, packages the chart, and
creates a GitHub release named `nebari-data-engineering-pack-<version>` with the
`.tgz` attached and generated notes. It skips the release if one with that name
already exists, so re-running is safe.

The chart is not yet pushed to a Helm repository. See
[issue #6](https://github.com/nebari-dev/data-engineering-pack/issues/6).

## Docs deploys

The docs site deploys to the `data-engineering-pack` Cloudflare Pages project.

- **Pull requests** from branches in this repository build with `BASE=/` and
  deploy a preview to `https://<branch>.data-engineering-pack.pages.dev`. The
  workflow comments the preview URL on the PR. PRs from forks build and check
  links but do not deploy.
- **Merges to `main`** build with `BASE=/data-engineering-pack/` and deploy to
  production. [packs.nebari.dev](https://packs.nebari.dev/data-engineering-pack/)
  proxies that path to the Pages project.
- **Closed PRs** have their previews deleted by the cleanup workflow.

The workflows need the `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID`
repository secrets.
