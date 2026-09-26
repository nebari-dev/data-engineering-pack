import os
import re
from hashlib import sha256
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

ROOT = Path(__file__).resolve().parents[2]
READ_BATCH_SIZE = 512


def _connect(location, role, **options):
    database = f"{location}_DB"
    return psycopg.connect(
        **(
            {
                "host": os.environ[f"{database}_HOST"],
                "port": os.environ[f"{database}_PORT"],
                "dbname": os.environ[f"{database}_NAME"],
                "user": os.environ[f"{role}_USER"],
                "password": os.environ[f"{role}_PASSWORD"],
            }
            | options
        )
    )


def connect_source(**options):
    return _connect("SOURCE", "SOURCE_DB", **({"row_factory": dict_row} | options))


def connect_target(**options):
    return _connect("TARGET", "TARGET_DB", **({"cursor_factory": psycopg.ClientCursor} | options))


def connect_store_admin(**options):
    return _connect(
        "TARGET",
        "STORE_ADMIN",
        **({"dbname": "postgres", "cursor_factory": psycopg.ClientCursor} | options),
    )


def connect_source_admin(**options):
    return _connect(
        "SOURCE", "SOURCE_ADMIN", **({"cursor_factory": psycopg.ClientCursor} | options)
    )


def statement(filename, parameters=None, **identifiers):
    schema = os.environ["TARGET_DB_SCHEMA"]
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", schema):
        raise ValueError("Staging schema must be simple PostgreSQL identifier")
    return sql.SQL((ROOT / filename).read_text()).format(
        schema=sql.Identifier(schema),
        **{key: sql.Placeholder(key) for key in (parameters or {})},
        **{key: sql.Identifier(value) for key, value in identifiers.items()},
    )


def execute(connection, filename, parameters=None, **identifiers):
    return connection.execute(statement(filename, parameters, **identifiers), parameters)


def initialize(connection):
    with connection.transaction():
        execute(
            connection,
            "sql/owner_role.sql",
            target_owner=os.environ["TARGET_DB_OWNER_ROLE"],
        )
        execute(connection, "sql/tpch_functions.sql")
        execute(connection, "sql/staging.sql")
        execute(connection, "sql/publication.sql")
        execute(connection, "sql/delivery_functions.sql")
        execute(connection, "sql/decision_function.sql")
        execute(
            connection,
            "sql/target_access.sql",
            target_database=os.environ["TARGET_DB_NAME"],
            target_user=os.environ["TARGET_DB_USER"],
            target_reader=os.environ["TARGET_DB_READER_USER"],
            target_validator=os.environ["TARGET_VALIDATOR_USER"],
        )


def provision():
    """Provision disposable store roles and schemas. Reset store after partial failure."""
    with connect_store_admin() as connection:
        execute(
            connection,
            "sql/target_roles.sql",
            {
                "target_password": os.environ["TARGET_DB_PASSWORD"],
                "target_reader_password": os.environ["TARGET_DB_READER_PASSWORD"],
                "target_validator_password": os.environ["TARGET_VALIDATOR_PASSWORD"],
            },
            target_owner=os.environ["TARGET_DB_OWNER_ROLE"],
            target_user=os.environ["TARGET_DB_USER"],
            target_reader=os.environ["TARGET_DB_READER_USER"],
            target_validator=os.environ["TARGET_VALIDATOR_USER"],
        )
        execute(
            connection,
            "sql/target_ownership.sql",
            target_database=os.environ["TARGET_DB_NAME"],
            target_owner=os.environ["TARGET_DB_OWNER_ROLE"],
        )
    with connect_store_admin(dbname=os.environ["TARGET_DB_NAME"]) as connection:
        initialize(connection)
    with connect_source_admin() as connection:
        execute(
            connection,
            "sql/source_role.sql",
            {"source_password": os.environ["SOURCE_DB_PASSWORD"]},
            source_user=os.environ["SOURCE_DB_USER"],
        )
        execute(
            connection,
            "sql/source_access.sql",
            source_database=os.environ["SOURCE_DB_NAME"],
            source_schema=os.environ["SOURCE_DB_SCHEMA"],
            source_user=os.environ["SOURCE_DB_USER"],
        )


def source_digest(source_connection, source_schema, month_start, next_month_start):
    digest = sha256()
    period = {"month_start": month_start, "next_month_start": next_month_start}
    with source_connection.cursor("ukeire_digest") as cursor:
        cursor.execute(
            statement(
                "sql/source_digest.sql",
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
    source_connection,
    target_connection,
    identity,
    source_schema,
    month_start,
    next_month_start,
):
    period = {"month_start": month_start, "next_month_start": next_month_start}
    for select_file, insert_file in (
        ("sql/select_orders.sql", "sql/insert_order.sql"),
        ("sql/select_lineitems.sql", "sql/insert_lineitem.sql"),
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
