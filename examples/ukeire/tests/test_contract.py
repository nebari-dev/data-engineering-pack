import re
from types import SimpleNamespace
from uuid import UUID

import pytest
from datacontract.model.exceptions import DataContractException
from pydantic import ValidationError

from contract_delivery.models import DeliveryRequest
from contract_delivery.validation import (
    CONTRACT_PATH,
    bind_contract,
    contract_server,
    load_contract,
)

INSTANCE = UUID("2aa2e12b-8194-4d32-9fe5-bbf1ba6e3ef9")


@pytest.mark.parametrize(
    "payload",
    [
        {"reporting_month": "1995-13", "airflow_instance_id": str(INSTANCE), "request_key": "a"},
        {"reporting_month": "0000-01", "airflow_instance_id": str(INSTANCE), "request_key": "a"},
        {"reporting_month": "9999-12", "airflow_instance_id": str(INSTANCE), "request_key": "a"},
        {
            "reporting_month": "1995-09' OR 1=1",
            "airflow_instance_id": str(INSTANCE),
            "request_key": "a",
        },
        {"reporting_month": "1995-09", "airflow_instance_id": "wrong", "request_key": "a"},
        {"reporting_month": "1995-09", "airflow_instance_id": str(INSTANCE), "request_key": ""},
        {
            "reporting_month": "1995-09",
            "airflow_instance_id": str(INSTANCE),
            "request_key": "é" * 513,
        },
        {
            "reporting_month": "1995-09",
            "airflow_instance_id": str(INSTANCE),
            "request_key": "a",
            "candidate_revision": 1,
        },
    ],
)
def test_request_rejects_invalid_scope(payload):
    with pytest.raises(ValidationError):
        DeliveryRequest.model_validate(payload)


def test_request_preserves_explicit_identity():
    request = DeliveryRequest(
        reporting_month="1995-09", airflow_instance_id=INSTANCE, request_key='["dag","run"]'
    )
    assert request.month_start.isoformat() == "1995-09-01"
    assert request.next_month_start.isoformat() == "1995-10-01"
    assert request.airflow_instance_id == INSTANCE


def test_contract_server_requires_one_named_server():
    for servers in ([], [SimpleNamespace(server=None)], [SimpleNamespace(server="a")] * 2):
        with pytest.raises(ValueError, match="exactly one named server"):
            contract_server(SimpleNamespace(servers=servers))


def test_required_business_rules(tmp_path):
    contract = tmp_path / "orders.yaml"
    contract.write_text(CONTRACT_PATH.read_text().replace("id: order-charge-match", "id: other"))
    expected = f"{contract}: Missing required quality IDs: order-charge-match"
    with pytest.raises(ValueError, match=rf"^{re.escape(expected)}$"):
        load_contract(contract)


def test_duplicate_quality_ids(tmp_path):
    contract = tmp_path / "orders.yaml"
    contract.write_text(CONTRACT_PATH.read_text().replace("id: nonempty", "id: order-charge-match"))
    with pytest.raises(ValueError, match="Duplicate quality IDs: order-charge-match"):
        load_contract(contract)


def test_sql_rule_requires_delivery_binding(tmp_path):
    contract = tmp_path / "orders.yaml"
    contract.write_text(
        CONTRACT_PATH.read_text().replace(
            "WHERE o.delivery_id = '${DELIVERY_ID}'::uuid", "WHERE TRUE", 1
        )
    )
    with pytest.raises(ValueError, match="SQL quality rule nonempty needs"):
        load_contract(contract)


@pytest.mark.parametrize(
    "change",
    [
        lambda text: text.replace(
            "FROM violations\n        mustBe:", "FROM violations; SELECT 1\n        mustBe:"
        ),
        lambda text: text.replace(
            "SELECT COUNT(*)\n          FROM violations",
            "SELECT order_key\n          FROM violations",
        ),
        lambda text: text.replace(
            "FROM evaluated\n              WHERE",
            "FROM evaluated\n              LIMIT 1\n              WHERE",
        ),
        lambda text: text.replace(
            'FROM "${schema}".staged_order AS o',
            'FROM "${schema}".staged_order AS o TABLESAMPLE SYSTEM (50)',
        ),
        lambda text: text.replace(
            "WHERE o.delivery_id = '${DELIVERY_ID}'::uuid\n              GROUP BY",
            "WHERE o.delivery_id IS NOT NULL -- ${DELIVERY_ID}\n              GROUP BY",
        ),
    ],
)
def test_reconciliation_rejects_unsupported_scope_or_shape(tmp_path, change):
    contract = tmp_path / "orders.yaml"
    contract.write_text(change(CONTRACT_PATH.read_text()))
    with pytest.raises(ValueError, match=r"order-charge-match|SQL quality rule"):
        load_contract(contract)


def test_reconciliation_accepts_harmless_sql_whitespace(tmp_path):
    contract = tmp_path / "orders.yaml"
    contract.write_text(
        CONTRACT_PATH.read_text().replace(
            "WITH evaluated AS (", "WITH\n              evaluated AS ("
        )
    )
    load_contract(contract)


def test_query_rule_requires_sql_type(tmp_path):
    contract = tmp_path / "orders.yaml"
    contract.write_text(CONTRACT_PATH.read_text().replace("type: sql", "type: text", 1))
    with pytest.raises(ValueError, match="Query rule nonempty must have type sql"):
        load_contract(contract)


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
)
def test_contract_loader_rejects_invalid_contracts(tmp_path, contract_text, error):
    contract = tmp_path / "orders.yaml"
    contract.write_text(contract_text)
    with pytest.raises(error):
        load_contract(contract)


def test_delivery_scope_replaces_only_registered_uuid():
    identity = UUID("6a0d116e-c6ac-457e-83a4-f68ccce61675")
    _, contract = load_contract()
    bind_contract(contract, identity)
    for rule in contract.schema_[0].quality:
        assert str(identity) in rule.query
        assert "${DELIVERY_ID}" not in rule.query


def test_contract_fingerprint_tracks_executable_change(tmp_path):
    fingerprint, _ = load_contract()
    contract = tmp_path / "orders.yaml"
    contract.write_text(CONTRACT_PATH.read_text().replace("mustBe: 0", "mustBe: 1", 1))
    changed, _ = load_contract(contract)
    assert changed != fingerprint


def test_contract_wording_does_not_change_fingerprint(tmp_path):
    fingerprint, _ = load_contract()
    contract = tmp_path / "orders.yaml"
    contract.write_text(
        CONTRACT_PATH.read_text().replace(
            "name: Order total reconciliation", "name: Monthly reconciliation", 1
        )
    )
    changed, _ = load_contract(contract)
    assert changed == fingerprint
