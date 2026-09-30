BUNDLED_CLUSTER_NAME := ukeire
KUBE_CONTEXT ?= kind-$(BUNDLED_CLUSTER_NAME)
OPERATOR_IMAGE ?= nebari-operator:latest

.PHONY: preflight de-up example-up up cluster-delete rebuild

preflight:
	@test "$(KUBE_CONTEXT)" = "kind-$(BUNDLED_CLUSTER_NAME)" || { printf 'Full setup supports %s only\n' "kind-$(BUNDLED_CLUSTER_NAME)" >&2; exit 1; }
	@for tool in bash docker kind kubectl helm uv python3; do command -v "$$tool" >/dev/null || { printf 'Missing command: %s\n' "$$tool" >&2; exit 1; }; done
	@docker info >/dev/null || { printf 'Cannot reach Docker daemon. Check Docker context and permissions\n' >&2; exit 1; }
	@for input in ../../Chart.yaml deploy/data-engineering-values.yaml deploy/airflow-values.yaml; do \
		test -f "$$input" && test -r "$$input" || { printf 'Cannot read deployment input: %s\n' "$$input" >&2; exit 1; }; \
	done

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
	@test "$(KUBE_CONTEXT)" = "kind-$(BUNDLED_CLUSTER_NAME)" || { printf 'Deletion supports %s only\n' "kind-$(BUNDLED_CLUSTER_NAME)" >&2; exit 1; }
	@test "$(CONFIRM_CLUSTER_DELETE)" = "$(KUBE_CONTEXT)" || { printf 'Set CONFIRM_CLUSTER_DELETE=%s to delete cluster\n' "$(KUBE_CONTEXT)" >&2; exit 1; }
	@kind delete cluster --name "$(BUNDLED_CLUSTER_NAME)"

rebuild: preflight
	@test -n "$(NEBARI_OPERATOR_DIR)" || { printf 'Set NEBARI_OPERATOR_DIR to nebari-operator checkout before rebuilding\n' >&2; exit 1; }
	@for input in Makefile dev/Makefile go.mod; do \
		test -f "$(NEBARI_OPERATOR_DIR)/$$input" && test -r "$(NEBARI_OPERATOR_DIR)/$$input" || { printf 'Cannot read operator input: %s\n' "$(NEBARI_OPERATOR_DIR)/$$input" >&2; exit 1; }; \
	done
	@for tool in go realpath; do command -v "$$tool" >/dev/null || { printf 'Missing rebuild command: %s\n' "$$tool" >&2; exit 1; }; done
	@clusters=$$(kind get clusters) || exit 1; \
	if printf '%s\n' "$$clusters" | grep -Fxq "$(BUNDLED_CLUSTER_NAME)"; then \
		test "$(CONFIRM_CLUSTER_REBUILD)" = "$(KUBE_CONTEXT)" || { printf 'Set CONFIRM_CLUSTER_REBUILD=%s to delete cluster\n' "$(KUBE_CONTEXT)" >&2; exit 1; }; \
		$(MAKE) setup || exit 1; \
		$(MAKE) cluster-delete CONFIRM_CLUSTER_DELETE="$(KUBE_CONTEXT)"; \
	fi
	@$(MAKE) -C "$(NEBARI_OPERATOR_DIR)/dev" setup CLUSTER_NAME="$(BUNDLED_CLUSTER_NAME)"
	@kubectl config use-context "$(KUBE_CONTEXT)" >/dev/null
	@$(MAKE) -C "$(NEBARI_OPERATOR_DIR)" docker-build IMG="$(OPERATOR_IMAGE)"
	@kind load docker-image --name "$(BUNDLED_CLUSTER_NAME)" "$(OPERATOR_IMAGE)"
	@$(MAKE) -C "$(NEBARI_OPERATOR_DIR)" deploy IMG="$(OPERATOR_IMAGE)"
	@$(MAKE) up
