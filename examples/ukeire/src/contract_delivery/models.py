import re
from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class DeliveryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    reporting_month: str
    airflow_instance_id: UUID
    request_key: str = Field(min_length=1)

    @model_validator(mode="after")
    def valid_request(self):
        if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", self.reporting_month):
            raise ValueError("reporting_month must be YYYY-MM")
        _ = self.next_month_start
        if len(self.request_key.encode("utf-8")) > 1024:
            raise ValueError("request_key exceeds 1024 UTF8 bytes")
        return self

    @property
    def month_start(self):
        return date.fromisoformat(f"{self.reporting_month}-01")

    @property
    def next_month_start(self):
        month = self.month_start
        return date(month.year + (month.month == 12), month.month % 12 + 1, 1)
