from datetime import datetime
from types import SimpleNamespace

import psycopg
import pytest
from datacontract.model.exceptions import DataContractException
from pydantic import ValidationError

from contract_delivery.delivery import prepare_candidate
from contract_delivery.models import DeliveryRequest, delivery_id
from contract_delivery.store import (
    connect_source,
    connect_source_admin,
    connect_store_admin,
    connect_target,
)
from contract_delivery.tpch_snapshots import snapshot_for_revision
from contract_delivery.validation import (
    CONTRACT_PATH,
    contract_server,
    load_active_contract,
)


@pytest.mark.parametrize(
    "payload",
    [
        {"reporting_month": "1995-13", "candidate_revision": 0},
        {"reporting_month": "1995-09' OR 1=1", "candidate_revision": 0},
        {"reporting_month": "1995-09", "candidate_revision": True},
        {"reporting_month": "1995-09", "candidate_revision": -1},
        {"reporting_month": "1995-09", "candidate_revision": 2**31},
        {"reporting_month": "1995-09", "candidate_revision": 2, "expected_revision": 0},
        {
            "reporting_month": "1995-09",
            "candidate_revision": 0,
            "bypass": True,
        },
    ],
)
def test_request_rejects_invalid_scope(payload):
    with pytest.raises(ValidationError):
        DeliveryRequest.model_validate(payload)


def test_request_identity_stays_out_of_payload():
    request = DeliveryRequest(reporting_month="1995-09", candidate_revision=2)
    assert request.delivery_id == delivery_id("1995-09", 2)
    assert request.model_dump() == {"reporting_month": "1995-09", "candidate_revision": 2}


@pytest.mark.parametrize("timestamp", [None, datetime(2026, 9, 14)])
def test_source_snapshot_requires_timezone(timestamp):
    snapshot = snapshot_for_revision(0)._replace(source_snapshot_at=timestamp)
    request = DeliveryRequest(reporting_month="1995-09", candidate_revision=0)
    with pytest.raises(ValueError, match="timezone"):
        prepare_candidate(request, snapshot)


def test_contract_server_requires_one_named_server():
    for servers in ([], [SimpleNamespace(server=None)], [SimpleNamespace(server="a")] * 2):
        with pytest.raises(ValueError, match="exactly one named server"):
            contract_server(SimpleNamespace(servers=servers))


def test_required_business_rules(tmp_path):
    contract = tmp_path / "orders.yaml"
    contract.write_text(CONTRACT_PATH.read_text().replace("id: order-charge-match", "id: other"))
    with pytest.raises(ValueError) as error:
        load_active_contract(contract)
    assert str(error.value) == f"{contract}: Missing required quality IDs: order-charge-match"


def test_duplicate_quality_ids(tmp_path):
    contract = tmp_path / "orders.yaml"
    contract.write_text(CONTRACT_PATH.read_text().replace("id: nonempty", "id: order-charge-match"))
    with pytest.raises(ValueError) as error:
        load_active_contract(contract)
    assert str(error.value) == (
        f"{contract}: Duplicate quality IDs: order-charge-match. "
        "Missing required quality IDs: nonempty"
    )


@pytest.mark.parametrize(
    ("contract_text", "error"),
    [
        ("apiVersion: [", DataContractException),
        (
            CONTRACT_PATH.read_text().replace("id: urn:openteams:order-reconciliation\n", ""),
            DataContractException,
        ),
        (CONTRACT_PATH.read_text().replace("status: active", "status: draft"), ValueError),
    ],
    ids=["malformed-yaml", "invalid-odcs", "inactive"],
)
def test_contract_loader_rejects_invalid_contracts(tmp_path, contract_text, error):
    contract = tmp_path / "orders.yaml"
    contract.write_text(contract_text)
    with pytest.raises(error):
        load_active_contract(contract)


def test_connection_settings_preserve_role_boundaries(monkeypatch):
    settings = {
        "SOURCE_DB_HOST": "source.example",
        "SOURCE_DB_PORT": "15432",
        "SOURCE_DB_NAME": "source_data",
        "SOURCE_DB_USER": "source_reader",
        "SOURCE_DB_PASSWORD": "source_password",
        "SOURCE_ADMIN_USER": "source_admin",
        "SOURCE_ADMIN_PASSWORD": "source_admin_password",
        "TARGET_DB_HOST": "target.example",
        "TARGET_DB_PORT": "25432",
        "TARGET_DB_NAME": "target_data",
        "TARGET_DB_USER": "target_publisher",
        "TARGET_DB_PASSWORD": "target_password",
        "STORE_ADMIN_USER": "store_admin",
        "STORE_ADMIN_PASSWORD": "store_admin_password",
    }
    for name, value in settings.items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(psycopg, "connect", lambda **options: options)

    for connect, location, role, database in (
        (connect_source, "SOURCE", "SOURCE_DB", "source_data"),
        (connect_target, "TARGET", "TARGET_DB", "target_data"),
        (connect_store_admin, "TARGET", "STORE_ADMIN", "postgres"),
        (connect_source_admin, "SOURCE", "SOURCE_ADMIN", "source_data"),
    ):
        options = connect()
        assert options["host"] == settings[f"{location}_DB_HOST"]
        assert options["port"] == settings[f"{location}_DB_PORT"]
        assert options["dbname"] == database
        assert options["user"] == settings[f"{role}_USER"]
        assert options["password"] == settings[f"{role}_PASSWORD"]


def test_selected_contract_preserves_fingerprint():
    request = DeliveryRequest(reporting_month="1995-09", candidate_revision=2)
    fingerprint, _ = load_active_contract()
    selected_fingerprint, contract = load_active_contract(request=request)
    assert selected_fingerprint == fingerprint
    assert "1995-09-01" in contract.schema_[0].quality[0].query
    assert "candidate_revision = 2" in contract.schema_[0].quality[0].query
    assert "${REPORTING_MONTH}" not in contract.schema_[0].quality[0].query


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("mustBe: 0", "mustBe: 1"),
        ("SUM(", "MAX("),
        ("name: staged_order", "name: different_orders"),
        ("version: 1.0.0", "version: 1.0.1"),
    ],
    ids=["threshold", "query", "model-name", "version"],
)
def test_contract_fingerprint_tracks_rule_and_identity_changes(tmp_path, before, after):
    fingerprint, _ = load_active_contract()
    original = CONTRACT_PATH.read_text()
    assert before in original
    contract_path = tmp_path / "orders.yaml"
    contract_path.write_text(original.replace(before, after, 1))
    changed_fingerprint, _ = load_active_contract(contract_path)
    assert changed_fingerprint != fingerprint
