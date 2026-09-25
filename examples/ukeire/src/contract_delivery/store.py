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
        execute(connection, "sql/staging.sql")
        execute(connection, "sql/publication.sql")
        execute(
            connection,
            "sql/decision_function.sql",
            target_validator=os.environ["TARGET_VALIDATOR_USER"],
        )
        execute(
            connection,
            "sql/validation_access.sql",
            target_database=os.environ["TARGET_DB_NAME"],
            target_reader=os.environ["TARGET_DB_READER_USER"],
            target_validator=os.environ["TARGET_VALIDATOR_USER"],
        )


def source_digest(source_connection, sources, month_start, next_month_start):
    digest = sha256()
    period = {"month_start": month_start, "next_month_start": next_month_start}
    with source_connection.cursor("ukeire_digest") as cursor:
        cursor.execute(
            statement(
                "sql/source_digest.sql",
                period,
                orders_schema=sources[0],
                lines_schema=sources[1],
            ),
            period,
        )
        while rows := cursor.fetchmany(READ_BATCH_SIZE):
            for row in rows:
                digest.update(bytes((row["source_kind"],)))
                digest.update(row["row_hash"])
    return f"sha256-rows-v1:{digest.hexdigest()}"


def stage(source_connection, target_connection, identity, sources, month_start, next_month_start):
    period = {"month_start": month_start, "next_month_start": next_month_start}
    for select_file, insert_file, source_schema, identifiers in (
        ("sql/select_orders.sql", "sql/insert_order.sql", sources[0], {}),
        (
            "sql/select_lineitems.sql",
            "sql/insert_lineitem.sql",
            sources[1],
            {"orders_schema": sources[0]},
        ),
    ):
        with (
            source_connection.cursor("ukeire_stage") as reader,
            target_connection.cursor() as writer,
        ):
            reader.execute(
                statement(select_file, period, source_schema=source_schema, **identifiers),
                period,
            )
            while rows := reader.fetchmany(READ_BATCH_SIZE):
                writer.executemany(
                    statement(insert_file, {"delivery_id": identity, **rows[0]}),
                    ({"delivery_id": identity, **row} for row in rows),
                )
