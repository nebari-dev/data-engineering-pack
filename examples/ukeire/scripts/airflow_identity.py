import os
import sys
from uuid import UUID, uuid4

KEY = "ukeire_airflow_instance_id"
DAG_ID = "ukeire_orders"


def identity(variable):
    if variable is None:
        raise ValueError(f"Missing Airflow Variable {KEY}")
    try:
        return str(UUID(variable.val))
    except (TypeError, ValueError) as error:
        raise ValueError(f"Invalid Airflow Variable {KEY}") from error


def active_run(session, dag_run, states):
    return (
        session.query(dag_run).filter(dag_run.dag_id == DAG_ID, dag_run.state.in_(states)).first()
        is not None
    )


def operate(mode, expected=None):
    from airflow.models.variable import Variable

    if mode == "verify":
        if expected is None:
            raise ValueError("Expected Airflow identity is required")
        if "AIRFLOW_VAR_UKEIRE_AIRFLOW_INSTANCE_ID" in os.environ:
            raise ValueError("Worker environment overrides Ukeire Airflow identity")
        try:
            resolved = str(UUID(Variable.get(KEY)))
        except (KeyError, ValueError) as error:
            raise ValueError(f"Worker cannot resolve Ukeire identity: {error}") from error
        if resolved != str(UUID(expected)):
            raise ValueError("Worker resolved identity differs from expected identity")
        return None

    from airflow.utils.session import create_session

    if mode == "ensure":
        with create_session() as session:
            variable = session.query(Variable).filter(Variable.key == KEY).one_or_none()
            if variable is None:
                variable = Variable(key=KEY, val=str(uuid4()))
                session.add(variable)
            value = identity(variable)
        with create_session() as session:
            persisted = session.query(Variable).filter(Variable.key == KEY).one_or_none()
            if identity(persisted) != value:
                raise ValueError("Airflow identity changed during deployment")
        return value

    if mode == "rotate":
        from airflow.models.dag import DagModel
        from airflow.models.dagrun import DagRun
        from airflow.utils.state import DagRunState

        states = (DagRunState.QUEUED, DagRunState.RUNNING)
        with create_session() as session:
            dag = session.query(DagModel).filter(DagModel.dag_id == DAG_ID).one_or_none()
            variable = session.query(Variable).filter(Variable.key == KEY).one_or_none()
            if dag is None:
                raise ValueError(f"Dag {DAG_ID} is not registered")
            identity(variable)
            if active_run(session, DagRun, states):
                raise ValueError("Ukeire has queued or running Dag runs")
            dag.is_paused = True
            if hasattr(dag, "is_draining"):
                dag.is_draining = False
        with create_session() as session:
            if active_run(session, DagRun, states):
                raise ValueError("Ukeire became active after pause")
            variable = session.query(Variable).filter(Variable.key == KEY).one()
            identity(variable)
            value = str(uuid4())
            variable.val = value
        with create_session() as session:
            variable = session.query(Variable).filter(Variable.key == KEY).one()
            if identity(variable) != value:
                raise ValueError("Airflow identity rotation did not persist")
        return value

    raise ValueError(f"Unsupported identity operation: {mode}")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit("Expected ensure, rotate, or verify with identity")
    with os.fdopen(os.dup(1), "w") as response:
        os.dup2(2, 1)
        result = operate(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None)
        if result is not None:
            print(result, file=response)
