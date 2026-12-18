import os

import pytest

from contract_delivery.store import (
    connect_source,
    connect_source_admin,
    connect_store_admin,
    connect_target,
    execute,
    initialize,
)


@pytest.fixture(scope="session")
def database():
    with connect_target(autocommit=True) as connection:
        yield connection


@pytest.fixture(scope="session")
def source_database():
    with connect_source(autocommit=True) as connection:
        yield connection


@pytest.fixture(scope="session")
def source_admin_database():
    with connect_source_admin(autocommit=True) as connection:
        yield connection


@pytest.fixture
def source_state(source_admin_database):
    yield source_admin_database
    execute(source_admin_database, "deploy/sql/reset_source.sql")


@pytest.fixture
def runtime_database(database, monkeypatch):
    monkeypatch.setenv(
        "TARGET_DB_SCHEMA",
        os.environ["TARGET_DB_SCHEMA"] + "_runtime",
    )
    with connect_store_admin(dbname=os.environ["TARGET_DB_NAME"], autocommit=True) as admin:
        initialize(admin)
    try:
        yield database
    finally:
        with connect_store_admin(dbname=os.environ["TARGET_DB_NAME"]) as admin:
            execute(admin, "tests/sql/drop_schema.sql")
