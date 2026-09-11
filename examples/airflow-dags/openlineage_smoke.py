from __future__ import annotations

from pendulum import datetime

from airflow.sdk import DAG
from airflow.providers.standard.operators.bash import BashOperator


with DAG(
    dag_id="openlineage_smoke",
    start_date=datetime(2026, 1, 1, tz="UTC"),
    schedule=None,
    catchup=False,
    tags=["openlineage", "nebari", "smoke"],
) as dag:
    BashOperator(
        task_id="emit_marker",
        bash_command="echo nebari openlineage smoke",
    )
