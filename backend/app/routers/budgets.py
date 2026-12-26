from __future__ import annotations

from fastapi import APIRouter, Body, Depends

from ..auth import require_auth
from ..db import get_db
from ..services import get_budget, put_budget

router = APIRouter(prefix="/api/v1/budgets", tags=["budgets"], dependencies=[Depends(require_auth)])


@router.get("/{month}")
def get_budget_route(month: str):
    with get_db() as conn:
        return get_budget(conn, month)


@router.put("/{month}")
def put_budget_route(month: str, payload: dict = Body(...)):
    with get_db() as conn:
        return put_budget(conn, month, payload)
