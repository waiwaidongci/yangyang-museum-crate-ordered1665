from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from src.enums import OrderState


class RecognitionInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    first_id: str = Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")
    second_id: str = Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")
    note: str = Field(default="", max_length=300)


class RecognitionItem(BaseModel):
    id: int
    dataset_id: UUID
    first_id: str
    second_id: str
    note: str
    created_at: datetime


class RecognitionResult(BaseModel):
    recognition: RecognitionItem
    created: bool
    cross_group_run_ids: list[UUID]
    halted_order_ids: list[UUID]
    settled_order_ids: list[UUID]


class CuttingOrderInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capacity: int = Field(ge=0, le=500)


class CuttingOrderItem(BaseModel):
    id: UUID
    run_id: UUID
    dataset_id: UUID
    state: OrderState
    capacity: int
    grouping_version: int
    item_count: int
    halt_reason: str | None
    created_at: datetime
    confirmed_at: datetime | None
    halted_at: datetime | None
    settled_at: datetime | None
    resumed_at: datetime | None
