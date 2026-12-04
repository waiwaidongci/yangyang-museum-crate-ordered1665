from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query

from src.cache import write_allowed
from src.domain.contract import RESOURCE
from src.enums import OrderState, Role
from src.errors import Problem
from src.schemas.cutting import (
    CuttingOrderInput,
    CuttingOrderItem,
    RecognitionInput,
    RecognitionItem,
    RecognitionResult,
)
from src.security import current_user, require
from src.services import cutting


recognitions_router = APIRouter(prefix=f"/{RESOURCE}", tags=["Crate recognition"])
run_orders_router = APIRouter(prefix="/runs/{run_id}", tags=["Cutting orders"])
orders_router = APIRouter(prefix="/cutting-orders", tags=["Cutting orders"])


@recognitions_router.post("/{dataset_id}/recognitions", response_model=RecognitionResult, status_code=201)
def register(dataset_id: UUID, data: RecognitionInput, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"recognize:{user['id']}", 12):
        raise Problem(429, "recognition_limited", "Recognition quota reached.")
    return cutting.register_recognition(dataset_id, data, user["id"])


@recognitions_router.get("/{dataset_id}/recognitions", response_model=list[RecognitionItem])
def list_recognitions(
    dataset_id: UUID,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return cutting.list_recognitions(dataset_id, limit, offset)


@run_orders_router.post("/cutting-orders", response_model=CuttingOrderItem, status_code=201)
def issue(
    run_id: UUID,
    data: CuttingOrderInput,
    key: Annotated[str | None, Header(alias="Idempotency-Key", min_length=1, max_length=96)] = None,
    user=Depends(require(Role.ANALYST)),
):
    if not write_allowed(f"cut-issue:{user['id']}", 20):
        raise Problem(429, "order_limited", "Cutting order quota reached.")
    return cutting.issue(run_id, data, user["id"], key)


@orders_router.get("", response_model=list[CuttingOrderItem])
def list_orders(
    state: OrderState | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
    _user=Depends(current_user),
):
    return cutting.list_orders(state, limit, offset)


@orders_router.get("/{order_id}")
def readback(order_id: UUID, _user=Depends(current_user)):
    return cutting.readback(order_id)


@orders_router.post("/{order_id}/confirm-cut", response_model=CuttingOrderItem)
def confirm(order_id: UUID, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"cut-confirm:{user['id']}", 20):
        raise Problem(429, "order_limited", "Cutting order quota reached.")
    return cutting.confirm_cut(order_id, user["id"])


@orders_router.post("/{order_id}/resume", response_model=CuttingOrderItem)
def resume(order_id: UUID, user=Depends(require(Role.ANALYST))):
    if not write_allowed(f"cut-resume:{user['id']}", 20):
        raise Problem(429, "order_limited", "Cutting order quota reached.")
    return cutting.resume(order_id, user["id"])
