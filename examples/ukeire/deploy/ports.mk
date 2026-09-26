PORT_FORWARD_ADDRESS := 127.0.0.1
AIRFLOW_LOCAL_PORT ?= 18080
MARQUEZ_LOCAL_PORT ?= 13000
MARQUEZ_API_LOCAL_PORT ?= 15000
STORE_LOCAL_PORT ?= 15432

.PHONY: port-forwards airflow-port-forward marquez-port-forward marquez-api-port-forward store-port-forward

port-forwards:
	@$(MAKE) -j4 airflow-port-forward marquez-port-forward marquez-api-port-forward store-port-forward

airflow-port-forward:
	kubectl --context "$(KUBE_CONTEXT)" -n "$(AIRFLOW_NAMESPACE)" port-forward --address "$(PORT_FORWARD_ADDRESS)" service/"$(AIRFLOW_RELEASE)"-api-server "$(AIRFLOW_LOCAL_PORT):8080"

marquez-port-forward:
	kubectl --context "$(KUBE_CONTEXT)" -n "$(AIRFLOW_NAMESPACE)" port-forward --address "$(PORT_FORWARD_ADDRESS)" service/"$(AIRFLOW_RELEASE)"-marquez-web "$(MARQUEZ_LOCAL_PORT):80"

marquez-api-port-forward:
	kubectl --context "$(KUBE_CONTEXT)" -n "$(AIRFLOW_NAMESPACE)" port-forward --address "$(PORT_FORWARD_ADDRESS)" service/"$(AIRFLOW_RELEASE)"-marquez "$(MARQUEZ_API_LOCAL_PORT):80"

store-port-forward:
	kubectl --context "$(KUBE_CONTEXT)" -n "$(STORE_NAMESPACE)" port-forward --address "$(PORT_FORWARD_ADDRESS)" service/ukeire-store "$(STORE_LOCAL_PORT):5432"
