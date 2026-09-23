#!/usr/bin/env bash
# Apply branch protection to main. Run this once the repo is public (or the
# org is on a paid plan) — branch protection on private repos is not
# available on the GitHub Free plan. Requires admin permission on the repo.
#
# Enforces:
#   - merge into main only via pull request
#   - at least one approving review
#   - main cannot be deleted (or force-pushed)
set -euo pipefail

REPO="${1:-nebari-dev/data-engineering-pack}"

gh api -X PUT "repos/${REPO}/branches/main/protection" --input - <<'EOF'
{
  "required_pull_request_reviews": {
    "required_approving_review_count": 1,
    "require_code_owner_reviews": true,
    "dismiss_stale_reviews": true
  },
  "required_status_checks": null,
  "enforce_admins": true,
  "restrictions": null,
  "allow_deletions": false,
  "allow_force_pushes": false
}
EOF

echo "Branch protection applied to ${REPO}:main"
echo "You can now delete .github/workflows/protect-main.yaml (advisory stopgap)."
