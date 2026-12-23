# shellcheck shell=bash

login_ghcr() {
  printf '%s' "${GHCR_TOKEN:?}" |
    skopeo login ghcr.io --username "${GITHUB_ACTOR:?}" --password-stdin
}

ghcr_ref() {
  printf '%s:%ssha-%.7s\n' "${GHCR_IMAGE:?}" "${1:-}" "${GITHUB_SHA:?}"
}

verify_published_image() {
  local ref=${1:?published tag required} expected_digest=${2:?expected digest required} digest
  digest=$(skopeo inspect --no-creds --no-tags --format '{{.Digest}}' "docker://$ref") || return
  if [[ ! "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
    printf 'Invalid digest for %s: %s\n' "$ref" "$digest" >&2
    return 1
  fi
  if [[ "$digest" != "$expected_digest" ]]; then
    printf 'Digest mismatch for %s: expected %s, got %s\n' "$ref" "$expected_digest" "$digest" >&2
    return 1
  fi
  printf '%s@%s\n' "${ref%:*}" "$digest"
}
