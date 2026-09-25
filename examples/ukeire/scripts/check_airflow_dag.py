import ast
import hashlib
import sys
import time
from pathlib import Path

DAG_ID = "ukeire_orders"
EXPECTED_GRAPH = {
    "prepare_candidate": {"validate_contract"},
    "validate_contract": {"publish_accepted_data"},
    "publish_accepted_data": set(),
}


def reference_names(sources, key):
    if isinstance(sources, str):
        try:
            sources = ast.literal_eval(sources)
        except (SyntaxError, ValueError) as error:
            raise ValueError("Cannot decode serialized env_from") from error
    if sources is not None and not isinstance(sources, list):
        raise ValueError("Serialized env_from must contain a list")
    names = set()
    for source in sources or []:
        if isinstance(source, dict):
            reference = source.get(key) or source.get(
                {"config_map_ref": "configMapRef", "secret_ref": "secretRef"}[key]
            )
        else:
            reference = getattr(source, key, None)
        if reference:
            name = reference.get("name") if isinstance(reference, dict) else reference.name
            names.add(name)
    return names


def deployment_fields(dag):
    fields = {"dag_id": dag.dag_id, "params": set(dag.params)}
    for name in dag.params:
        param = dag.params.get_param(name)
        fields[f"params.{name}.default"] = param.value
        fields[f"params.{name}.schema"] = param.schema

    fields["tasks"] = {task.task_id for task in dag.tasks}
    for task in dag.tasks:
        prefix = f"tasks.{task.task_id}"
        fields[f"{prefix}.downstream"] = set(task.downstream_task_ids)
        fields[f"{prefix}.image"] = getattr(task, "image", None)
        fields[f"{prefix}.namespace"] = getattr(task, "namespace", None)
        fields[f"{prefix}.retries"] = getattr(task, "retries", None)
        fields[f"{prefix}.arguments"] = list(getattr(task, "arguments", None) or [])
        fields[f"{prefix}.configmaps"] = reference_names(
            getattr(task, "env_from", None), "config_map_ref"
        )
        fields[f"{prefix}.secrets"] = reference_names(getattr(task, "env_from", None), "secret_ref")
    return fields


def differences(expected, actual):
    expected_fields = deployment_fields(expected)
    actual_fields = deployment_fields(actual)
    absent = object()
    return sorted(
        name
        for name in expected_fields.keys() | actual_fields.keys()
        if expected_fields.get(name, absent) != actual_fields.get(name, absent)
    )


def mount_problem(dag_dir, checksum, image, namespace):
    for filename in (f"{DAG_ID}.py", "image", "namespace"):
        if not (dag_dir / filename).is_file():
            return f"mounted {filename} missing"
    try:
        if hashlib.sha256((dag_dir / f"{DAG_ID}.py").read_bytes()).hexdigest() != checksum:
            return "mounted DAG file checksum"
        if (dag_dir / "image").read_text().strip() != image:
            return "mounted image"
        if (dag_dir / "namespace").read_text().strip() != namespace:
            return "mounted namespace"
    except OSError:
        return "mounted files unreadable"
    return None


def main(arguments):
    if len(arguments) != 6:
        raise SystemExit("Expected mount, checksum, image, namespace, mode, and timeout")
    mount, checksum, image, namespace, mode, timeout_text = arguments
    if mode not in {"processor", "worker"}:
        raise SystemExit("Verification mode must be processor or worker")
    try:
        timeout = int(timeout_text)
    except ValueError:
        raise SystemExit("DAG_DEPLOY_TIMEOUT must be positive integer") from None
    if timeout <= 0:
        raise SystemExit("DAG_DEPLOY_TIMEOUT must be positive integer")

    deadline = time.monotonic() + timeout
    dag_dir = Path(mount)
    while problem := mount_problem(dag_dir, checksum, image, namespace):
        if time.monotonic() >= deadline:
            raise SystemExit(f"Timed out waiting for {problem}")
        time.sleep(5)

    from airflow.dag_processing.dagbag import DagBag

    bag = DagBag(dag_folder=dag_dir, include_examples=False, safe_mode=False)
    if bag.import_errors:
        errors = ", ".join(
            f"{path}: {trace.splitlines()[-1]}" for path, trace in bag.import_errors.items()
        )
        raise SystemExit(f"Ukeire DAG import failed: {errors}")
    dag = bag.dags.get(DAG_ID)
    if dag is None:
        raise SystemExit(f"Ukeire DAG {DAG_ID} not imported")
    local = deployment_fields(dag)
    graph = {task.task_id: set(task.downstream_task_ids) for task in dag.tasks}
    if graph != EXPECTED_GRAPH:
        raise SystemExit("Ukeire DAG task graph differs from expected")
    wrong = sorted(
        name
        for task_id in EXPECTED_GRAPH
        for name, value in (
            (f"tasks.{task_id}.image", image),
            (f"tasks.{task_id}.namespace", namespace),
        )
        if local[name] != value
    )
    if wrong:
        raise SystemExit(f"Imported DAG differs from requested fields: {', '.join(wrong)}")
    if mode == "worker":
        print(f"Ukeire worker DAG matches mounted files using {image}")
        return 0

    from airflow.models.serialized_dag import SerializedDagModel

    pending = ["registered DAG missing"]
    reported = None
    while True:
        registered = SerializedDagModel.get_dag(DAG_ID)
        if registered is not None:
            pending = differences(dag, registered)
            if not pending:
                print(f"Ukeire registered DAG matches mounted files using {image}")
                return 0
        if pending != reported:
            print(
                f"Waiting for registered DAG fields: {', '.join(pending)}",
                file=sys.stderr,
                flush=True,
            )
            reported = pending.copy()
        if time.monotonic() >= deadline:
            raise SystemExit(f"Timed out waiting for registered DAG fields: {', '.join(pending)}")
        time.sleep(5)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
