from __future__ import annotations

from fastapi import APIRouter, Body, Depends

from ..auth import require_auth
from ..db import get_db
from ..services import (
    create_recurring,
    delete_recurring,
    list_recurring,
    patch_recurring,
)

router = APIRouter(prefix="/api/v1/recurring", tags=["recurring"], dependencies=[Depends(require_auth)])


@router.get("")
def get_recurring():
    with get_db() as conn:
        return {"items": list_recurring(conn)}


@router.post("", status_code=201)
def post_recurring(payload: dict = Body(...)):
    with get_db() as conn:
        return create_recurring(conn, payload)


@router.patch("/{rule_id}")
def patch_recurring_route(rule_id: int, payload: dict = Body(...)):
    with get_db() as conn:
        return patch_recurring(conn, rule_id, payload)


@router.delete("/{rule_id}")
def delete_recurring_route(rule_id: int):
    with get_db() as conn:
        return delete_recurring(conn, rule_id)
