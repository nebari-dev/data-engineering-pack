import os
import re
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from psycopg import Connection, Cursor, sql
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
READ_BATCH_SIZE = 512


def target_schema() -> str:
    schema = os.environ["TARGET_DB_SCHEMA"]
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", schema):
        raise ValueError("Staging schema must be simple PostgreSQL identifier")
    return schema


def _connect(location: str, role: str, **options: Any) -> Connection[Any]:
    database = f"{location}_DB"
    if "user" not in options:
        options.update(user=os.environ[f"{role}_USER"], password=os.environ[f"{role}_PASSWORD"])
    return psycopg.connect(
        **(
            {
                "host": os.environ[f"{database}_HOST"],
                "port": os.environ[f"{database}_PORT"],
                "dbname": os.environ[f"{database}_NAME"],
            }
            | options
        )
    )


def connect_source(**options: Any) -> Connection[Any]:
    return _connect("SOURCE", "SOURCE_DB", **({"row_factory": dict_row} | options))


def connect_target(*, role: str = "TARGET_PUBLISHER", **options: Any) -> Connection[Any]:
    return _connect("TARGET", role, **({"cursor_factory": psycopg.ClientCursor} | options))


def connect_store_admin(**options: Any) -> Connection[Any]:
    return _connect(
        "TARGET",
        "STORE_ADMIN",
        **({"dbname": "postgres", "cursor_factory": psycopg.ClientCursor} | options),
    )


def connect_source_admin(**options: Any) -> Connection[Any]:
    return _connect(
        "SOURCE", "SOURCE_ADMIN", **({"cursor_factory": psycopg.ClientCursor} | options)
    )


def statement(
    filename: str, parameters: dict[str, Any] | None = None, **identifiers: str
) -> sql.Composed:
    return sql.SQL((ROOT / filename).read_text()).format(
        schema=sql.Identifier(target_schema()),
        **{key: sql.Placeholder(key) for key in (parameters or {})},
        **{key: sql.Identifier(value) for key, value in identifiers.items()},
    )


def execute[RowT](
    connection: Connection[RowT],
    filename: str,
    parameters: dict[str, Any] | None = None,
    **identifiers: str,
) -> Cursor[RowT]:
    return connection.execute(statement(filename, parameters, **identifiers), parameters)


def initialize(connection: Connection[Any]) -> None:
    with connection.transaction():
        execute(
            connection,
            "sql/setup/owner_role.sql",
            target_owner=os.environ["TARGET_DB_OWNER_ROLE"],
        )
        execute(connection, "sql/setup/staging.sql")
        execute(connection, "sql/setup/publication.sql")
        execute(connection, "sql/setup/delivery_functions.sql")
        execute(connection, "sql/setup/decision_function.sql")
        execute(
            connection,
            "sql/setup/target_access.sql",
            target_database=os.environ["TARGET_DB_NAME"],
            target_publisher=os.environ["TARGET_PUBLISHER_USER"],
            target_reader=os.environ["TARGET_READER_USER"],
            target_validator=os.environ["TARGET_VALIDATOR_USER"],
        )


def provision() -> None:
    """Provision disposable store roles and schemas. Reset store after partial failure."""
    with connect_store_admin() as connection:
        execute(
            connection,
            "sql/setup/target_roles.sql",
            {
                "target_publisher_password": os.environ["TARGET_PUBLISHER_PASSWORD"],
                "target_reader_password": os.environ["TARGET_READER_PASSWORD"],
                "target_validator_password": os.environ["TARGET_VALIDATOR_PASSWORD"],
            },
            target_owner=os.environ["TARGET_DB_OWNER_ROLE"],
            target_publisher=os.environ["TARGET_PUBLISHER_USER"],
            target_reader=os.environ["TARGET_READER_USER"],
            target_validator=os.environ["TARGET_VALIDATOR_USER"],
        )
        execute(
            connection,
            "sql/setup/target_ownership.sql",
            target_database=os.environ["TARGET_DB_NAME"],
            target_owner=os.environ["TARGET_DB_OWNER_ROLE"],
        )
    with connect_store_admin(dbname=os.environ["TARGET_DB_NAME"]) as connection:
        initialize(connection)
    with connect_source_admin() as connection:
        execute(
            connection,
            "sql/setup/source_role.sql",
            {"source_password": os.environ["SOURCE_DB_PASSWORD"]},
            source_user=os.environ["SOURCE_DB_USER"],
        )
        execute(
            connection,
            "sql/setup/source_access.sql",
            source_database=os.environ["SOURCE_DB_NAME"],
            source_schema=os.environ["SOURCE_DB_SCHEMA"],
            source_user=os.environ["SOURCE_DB_USER"],
        )


def source_digest(
    source_connection: Connection[dict[str, Any]],
    source_schema: str,
    month_start: date,
    next_month_start: date,
) -> str:
    digest = sha256()
    period = {"month_start": month_start, "next_month_start": next_month_start}
    with source_connection.cursor("ukeire_digest") as cursor:
        cursor.execute(
            statement(
                "sql/orders/source_digest.sql",
                period,
                source_schema=source_schema,
            ),
            period,
        )
        while rows := cursor.fetchmany(READ_BATCH_SIZE):
            for row in rows:
                digest.update(bytes((row["source_kind"],)))
                digest.update(row["row_hash"])
    return f"sha256-rows-v1:{digest.hexdigest()}"


def stage(
    source_connection: Connection[dict[str, Any]],
    target_connection: Connection[Any],
    identity: UUID,
    source_schema: str,
    month_start: date,
    next_month_start: date,
) -> None:
    period = {"month_start": month_start, "next_month_start": next_month_start}
    for select_file, insert_file in (
        ("sql/orders/select_orders.sql", "sql/orders/insert_order.sql"),
        ("sql/orders/select_lineitems.sql", "sql/orders/insert_lineitem.sql"),
    ):
        with (
            source_connection.cursor("ukeire_stage") as reader,
            target_connection.cursor() as writer,
        ):
            reader.execute(
                statement(select_file, period, source_schema=source_schema),
                period,
            )
            while rows := reader.fetchmany(READ_BATCH_SIZE):
                writer.executemany(
                    statement(insert_file, {"delivery_id": identity, **rows[0]}),
                    ({"delivery_id": identity, **row} for row in rows),
                )
