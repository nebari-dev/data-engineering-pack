from datetime import UTC, datetime
from typing import NamedTuple


class Snapshot(NamedTuple):
    name: str
    orders_schema: str
    items_schema: str
    source_snapshot_at: datetime


REVISION_SNAPSHOTS = {
    0: Snapshot("Original order data", "tpch_raw", "tpch_raw", datetime(2026, 9, 14, tzinfo=UTC)),
    1: Snapshot(
        "Order total updated, item charges unchanged",
        "tpch_corrected_source",
        "tpch_raw",
        datetime(2026, 9, 15, tzinfo=UTC),
    ),
    2: Snapshot(
        "Order total and item charges updated",
        "tpch_corrected_source",
        "tpch_corrected_source",
        datetime(2026, 9, 16, tzinfo=UTC),
    ),
}


def snapshot_for_revision(revision: int) -> Snapshot:
    try:
        return REVISION_SNAPSHOTS[revision]
    except KeyError as error:
        raise ValueError(f"Fixture has no candidate revision {revision}") from error


def sources_for_revision(revision: int) -> tuple[str, str]:
    snapshot = snapshot_for_revision(revision)
    return snapshot.orders_schema, snapshot.items_schema
