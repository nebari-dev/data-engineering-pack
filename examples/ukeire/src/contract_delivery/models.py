import re
from datetime import date, datetime
from typing import Literal, Self, TypedDict
from uuid import UUID

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator

type DeliveryStatus = Literal["pending", "validated", "held", "published", "stale"]
PASSED_CONTRACT_STATUSES = ("validated", "published", "stale")


class DeliveryRow(TypedDict):
    delivery_id: UUID
    reporting_month: date
    observation_sequence: int
    registered_at: datetime
    input_digest: str
    execution_digest: str
    status: DeliveryStatus
    report: dict[str, object] | None
    evidence: dict[str, object] | None


class PreparedDelivery(DeliveryRow):
    delivery_created: bool
    source_read: bool


class PublishedDelivery(DeliveryRow):
    publication_changed: bool
    is_current: bool


class DeliveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    reporting_month: str
    instance_id: UUID = Field(validation_alias=AliasChoices("instance_id", "airflow_instance_id"))
    request_key: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid_request(self) -> Self:
        if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", self.reporting_month):
            raise ValueError("reporting_month must be YYYY-MM")
        _ = self.next_month_start
        if len(self.request_key.encode("utf-8")) > 1024:
            raise ValueError("request_key exceeds 1024 UTF8 bytes")
        return self

    @property
    def month_start(self) -> date:
        return date.fromisoformat(f"{self.reporting_month}-01")

    @property
    def next_month_start(self) -> date:
        month = self.month_start
        return date(month.year + (month.month == 12), month.month % 12 + 1, 1)
