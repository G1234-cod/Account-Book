from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends

from ..auth import require_auth
from ..db import get_db
from ..services import monthly_stats, stats_rules, validate_month

router = APIRouter(prefix="/api/v1/stats", tags=["stats"], dependencies=[Depends(require_auth)])


@router.get("/monthly")
def stats_monthly(month: Optional[str] = None):
    if month is not None:
        validate_month(month)
    with get_db() as conn:
        return monthly_stats(conn, month)


@router.get("/rules")
def stats_rules_route(month: Optional[str] = None):
    if month is not None:
        validate_month(month)
    with get_db() as conn:
        return stats_rules(conn, month)
