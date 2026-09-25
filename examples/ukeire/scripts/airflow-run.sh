#!/usr/bin/env bash
set -euo pipefail

: "${KUBE_CONTEXT:?Set KUBE_CONTEXT explicitly}"

if [[ ! "$REPORTING_MONTH" =~ ^[0-9]{4}-(0[1-9]|1[0-2])$ ]]; then
    printf 'REPORTING_MONTH must be YYYY-MM\n' >&2
    exit 1
fi
if [[ ! "$CANDIDATE_REVISION" =~ ^(0|[1-9][0-9]*)$ ]]; then
    printf 'CANDIDATE_REVISION must be nonnegative integer\n' >&2
    exit 1
fi
if [[ "$EXPECTED_REVISION" != null && ! "$EXPECTED_REVISION" =~ ^(0|[1-9][0-9]*)$ ]]; then
    printf 'EXPECTED_REVISION must be null or nonnegative integer\n' >&2
    exit 1
fi

printf -v request '{"reporting_month":"%s","candidate_revision":%s,"expected_revision":%s}' \
    "$REPORTING_MONTH" "$CANDIDATE_REVISION" "$EXPECTED_REVISION"

kubectl_cmd=(kubectl --context "$KUBE_CONTEXT" -n "$AIRFLOW_NAMESPACE" exec \
    "deployment/$AIRFLOW_RELEASE-dag-processor" -c dag-processor -- airflow dags)
"${kubectl_cmd[@]}" unpause ukeire_orders >/dev/null
"${kubectl_cmd[@]}" trigger ukeire_orders -c "$request"
