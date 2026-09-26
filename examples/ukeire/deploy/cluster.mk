CLUSTER_NAME ?= ukeire
KUBE_CONTEXT ?= kind-$(CLUSTER_NAME)
OPERATOR_IMAGE ?= nebari-operator:latest

.PHONY: preflight de-up example-up up cluster-delete rebuild

preflight:
	@test "$(KUBE_CONTEXT)" = "kind-$(CLUSTER_NAME)" || { printf 'KUBE_CONTEXT must match CLUSTER_NAME\n' >&2; exit 1; }
	@for tool in docker kind kubectl helm uv python3; do command -v "$$tool" >/dev/null || { printf 'Missing command: %s\n' "$$tool" >&2; exit 1; }; done
	@test -f ../../Chart.yaml && test -f deploy/data-engineering-values.yaml && test -f deploy/airflow-values.yaml
	@test -f "$(DUMP_FILE)" && test -f "$(PREPARE_SQL_FILE)" || { printf 'Missing Ukeire initialization input\n' >&2; exit 1; }

de-up:
	@helm repo add apache-airflow https://airflow.apache.org --force-update
	@helm repo add bitnami https://charts.bitnami.com/bitnami --force-update
	@helm repo update apache-airflow bitnami
	@helm dependency build ../../charts/marquez
	@helm dependency build ../..
	@kubectl --context "$(KUBE_CONTEXT)" create namespace "$(AIRFLOW_NAMESPACE)" --dry-run=client -o yaml | kubectl --context "$(KUBE_CONTEXT)" apply -f -
	@kubectl --context "$(KUBE_CONTEXT)" label namespace "$(AIRFLOW_NAMESPACE)" nebari.dev/managed=true --overwrite
	@$(MAKE) dag-bootstrap
	@helm upgrade --install "$(AIRFLOW_RELEASE)" ../.. \
		--kube-context "$(KUBE_CONTEXT)" --namespace "$(AIRFLOW_NAMESPACE)" \
		--values deploy/data-engineering-values.yaml \
		--values deploy/airflow-values.yaml --wait --timeout 20m

example-up:
	@$(MAKE) setup
	@$(MAKE) image
	@$(MAKE) image-load
	@$(MAKE) store-up
	@$(MAKE) store-init
	@$(MAKE) dag-deploy

up: preflight
	@kubectl --context "$(KUBE_CONTEXT)" wait deployment/nebari-operator-controller-manager -n nebari-operator-system --for=condition=Available --timeout=180s
	@$(MAKE) de-up
	@$(MAKE) example-up

cluster-delete:
	@test "$(CLUSTER_NAME)" = ukeire && test "$(KUBE_CONTEXT)" = kind-ukeire || { printf 'Deletion supports kind-ukeire only\n' >&2; exit 1; }
	@test "$(CONFIRM_CLUSTER_DELETE)" = kind-ukeire || { printf 'Set CONFIRM_CLUSTER_DELETE=kind-ukeire to delete cluster\n' >&2; exit 1; }
	@kind delete cluster --name ukeire

rebuild: preflight
	@test "$(CLUSTER_NAME)" = ukeire && test "$(KUBE_CONTEXT)" = kind-ukeire || { printf 'Rebuild supports kind-ukeire only\n' >&2; exit 1; }
	@test -n "$(NEBARI_OPERATOR_DIR)" && test -f "$(NEBARI_OPERATOR_DIR)/Makefile" || { printf 'Set NEBARI_OPERATOR_DIR to nebari-operator checkout before rebuilding\n' >&2; exit 1; }
	@clusters=$$(kind get clusters) || exit 1; \
	if printf '%s\n' "$$clusters" | grep -Fxq ukeire; then \
		test "$(CONFIRM_CLUSTER_REBUILD)" = kind-ukeire || { printf 'Set CONFIRM_CLUSTER_REBUILD=kind-ukeire to delete cluster\n' >&2; exit 1; }; \
		$(MAKE) cluster-delete CONFIRM_CLUSTER_DELETE=kind-ukeire; \
	fi
	@$(MAKE) -C "$(NEBARI_OPERATOR_DIR)/dev" setup CLUSTER_NAME=ukeire
	@kubectl config use-context kind-ukeire >/dev/null
	@$(MAKE) -C "$(NEBARI_OPERATOR_DIR)" docker-build IMG="$(OPERATOR_IMAGE)"
	@kind load docker-image --name ukeire "$(OPERATOR_IMAGE)"
	@$(MAKE) -C "$(NEBARI_OPERATOR_DIR)" deploy IMG="$(OPERATOR_IMAGE)"
	@$(MAKE) up
