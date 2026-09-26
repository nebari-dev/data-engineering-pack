from datetime import timedelta
from pathlib import Path

from airflow.providers.cncf.kubernetes.operators.pod import KubernetesPodOperator
from airflow.sdk import DAG, Param
from kubernetes.client import models as k8s

DEPLOYMENT_DIR = Path(__file__).parent
POD_IMAGE = (DEPLOYMENT_DIR / "image").read_text().strip()
POD_NAMESPACE = (DEPLOYMENT_DIR / "namespace").read_text().strip()
if not POD_IMAGE or not POD_NAMESPACE:
    raise ValueError("Deployment image and namespace must be set")

REQUEST_TEMPLATE = (
    "{{ {"
    "'reporting_month': params.reporting_month, "
    "'airflow_instance_id': var.value.ukeire_airflow_instance_id, "
    "'request_key': [dag.dag_id, run_id] | tojson"
    "} | tojson }}"
)

with DAG(
    "ukeire_orders",
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={
        "retry_delay": timedelta(seconds=30),
        "execution_timeout": timedelta(minutes=5),
    },
    params={
        "reporting_month": Param("1995-09", type="string", pattern="^[0-9]{4}-(0[1-9]|1[0-2])$"),
    },
) as dag:

    def delivery_task(task_id, command, secret="ukeire-runtime", *, retries=1):
        return KubernetesPodOperator(
            task_id=task_id,
            retries=retries,
            namespace=POD_NAMESPACE,
            image=POD_IMAGE,
            arguments=[
                command,
                REQUEST_TEMPLATE,
            ],
            env_vars={
                "OPENLINEAGE_PARENT_ID": (
                    "{{ macros.OpenLineageProviderPlugin.lineage_parent_id(task_instance) }}"
                ),
            },
            env_from=[
                k8s.V1EnvFromSource(
                    config_map_ref=k8s.V1ConfigMapEnvSource(name="ukeire-settings")
                ),
                k8s.V1EnvFromSource(secret_ref=k8s.V1SecretEnvSource(name=secret)),
            ],
            in_cluster=True,
            automount_service_account_token=False,
            deferrable=False,
            log_pod_spec_on_failure=False,
            termination_message_policy="FallbackToLogsOnError",
            container_resources=k8s.V1ResourceRequirements(
                requests={"cpu": "250m", "memory": "512Mi"},
                limits={"cpu": "1", "memory": "1Gi"},
            ),
        )

    prepare = delivery_task("prepare_delivery", "prepare")
    validate = delivery_task("validate_delivery", "validate", "ukeire-validator", retries=0)
    publish = delivery_task("publish_delivery", "publish")
    prepare >> validate >> publish
