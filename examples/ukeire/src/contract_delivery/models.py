import re
from datetime import date, datetime
from typing import NamedTuple
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field, model_validator


def delivery_id(reporting_month, candidate_revision):
    return uuid5(
        NAMESPACE_URL,
        f"urn:openteams:order-contract:{reporting_month}:{candidate_revision}",
    )


class DeliveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    reporting_month: str
    candidate_revision: int = Field(ge=0, le=2**31 - 1, strict=True)

    @model_validator(mode="after")
    def valid_period(self):
        if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", self.reporting_month):
            raise ValueError("reporting_month must be YYYY-MM")
        month = date.fromisoformat(f"{self.reporting_month}-01")
        if month.year == 9999 and month.month == 12:
            raise ValueError("reporting_month cannot be final representable month")
        return self

    @property
    def month_start(self):
        return date.fromisoformat(f"{self.reporting_month}-01")

    @property
    def next_month_start(self):
        month = self.month_start
        return date(month.year + (month.month == 12), month.month % 12 + 1, 1)

    @property
    def delivery_id(self) -> UUID:
        return delivery_id(self.reporting_month, self.candidate_revision)


class Snapshot(NamedTuple):
    name: str
    orders_schema: str
    items_schema: str
    source_snapshot_at: datetime
