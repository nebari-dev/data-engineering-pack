#!/usr/bin/env bash
set -euo pipefail

case "$1" in
    dagster-deploy)
        export HELM_KUBECONTEXT="${KUBE_CONTEXT:?}" HELM_NAMESPACE="${DAGSTER_NAMESPACE:?}"
        read -r -a validation_flags <<< "${HELM_VALIDATION_FLAGS:-}"
        image="${DAGSTER_IMAGE:?Supply image with explicit tag or digest}"
        if [[ $image == *@sha256:* ]]; then
            repository=${image%@*}
            selector="digest=${image##*@}"
        elif [[ ${image##*/} == *:?* && $image != *@* ]]; then
            repository=${image%:*}
            selector="tag=${image##*:}"
        else
            echo 'Supply DAGSTER_IMAGE with explicit tag or sha256 digest' >&2
            exit 1
        fi
        version=$(helm dependency list "../../addons/dagster" | awk '$1=="dagster" {print $2}')
        secret=$(helm get values "$DAGSTER_RELEASE" --all -o json | jq -er '.dagster.global.postgresqlSecretName | select(length > 0)')
        helm upgrade --install ukeire-code dagster/dagster-user-deployments --version "${version:?}" \
          -f deploy/dagster/values.yaml --set-string "postgresqlSecretName=$secret" \
          --set-string "deployments[0].image.repository=$repository,deployments[0].image.$selector" \
          ${validation_flags[@]+"${validation_flags[@]}"} --wait
        ;;
    dagster-check)
        kube=(kubectl --context "${KUBE_CONTEXT:?}" -n "${DAGSTER_NAMESPACE:?}")
        service=$("${kube[@]}" get nebariapp "$DAGSTER_RELEASE" -o jsonpath='{.spec.service.name}:{.spec.service.port}')
        query=$(jq -nr --arg q '{repositoriesOrError{... on RepositoryConnection{nodes{location{name} pipelines{name}}}}}' '$q|@uri')
        "${kube[@]}" get --raw "/api/v1/namespaces/$DAGSTER_NAMESPACE/services/http:$service/proxy/graphql?query=$query" | \
          jq -er 'first(.data.repositoriesOrError.nodes[]? | select(.location.name == "ukeire") | .pipelines[] | select(.name == "ukeire_orders") | .name) // error("Dagster workspace has not loaded ukeire_orders")'
        ;;
    *) exit 2 ;;
esac
