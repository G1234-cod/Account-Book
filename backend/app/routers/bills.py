from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Body, Depends, Query

from ..auth import require_auth
from ..config import CHANNELS, DATE_RE, MONTH_RE, TX_TYPES
from ..db import get_db
from ..errors import bad_request, not_found
from ..services import (
    BILL_COLUMNS,
    bill_dict,
    create_manual_bill,
    delete_bill,
    get_bill_row,
    group_meals_items,
    patch_bill,
    reclassify_month,
    restore_bill,
    validate_month,
)
from ..csv_reconcile import batch_import

router = APIRouter(prefix="/api/v1", tags=["bills"], dependencies=[Depends(require_auth)])


@router.get("/bills")
def list_bills(
    month: Optional[str] = None,
    from_: Optional[str] = Query(None, alias="from"),
    to: Optional[str] = None,
    category_code: Optional[str] = None,
    tx_type: Optional[str] = None,
    channel: Optional[str] = None,
    review_only: bool = False,
    group_meals: bool = False,
    include_deleted: bool = False,
    page: int = 1,
    page_size: int = 50,
    sort: str = "biz_date_desc",
):
    if month is not None:
        validate_month(month)
        if from_ is not None or to is not None:
            raise bad_request("month and from/to are mutually exclusive")
    if from_ is not None and not DATE_RE.match(from_):
        raise bad_request("from must be YYYY-MM-DD")
    if to is not None and not DATE_RE.match(to):
        raise bad_request("to must be YYYY-MM-DD")
    if from_ and to and from_ > to:
        raise bad_request("from must be <= to")
    if tx_type is not None and tx_type not in TX_TYPES:
        raise bad_request("invalid tx_type")
    if channel is not None and channel not in CHANNELS:
        raise bad_request("invalid channel")
    if page < 1:
        raise bad_request("page must be >= 1")
    if not (1 <= page_size <= 200):
        raise bad_request("page_size must be between 1 and 200")
    if sort not in ("biz_date_desc", "biz_date_asc"):
        raise bad_request("sort must be biz_date_desc or biz_date_asc")

    where: list[str] = []
    params: list = []
    if review_only:
        where.append("deleted_at IS NULL")
        where.append("(rule_source IN ('time_guess', 'default') OR is_low_confidence = 1)")
        where.append("reviewed_at IS NULL")
    elif not include_deleted:
        where.append("deleted_at IS NULL")
    if month is not None:
        where.append("biz_date LIKE ?")
        params.append(f"{month}%")
    if from_ is not None:
        where.append("biz_date >= ?")
        params.append(from_)
    if to is not None:
        where.append("biz_date <= ?")
        params.append(to)
    if category_code is not None:
        where.append("category_code = ?")
        params.append(category_code)
    if tx_type is not None:
        where.append("tx_type = ?")
        params.append(tx_type)
    if channel is not None:
        where.append("channel = ?")
        params.append(channel)
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    order_sql = " ORDER BY biz_date DESC, pay_time DESC, id DESC" if sort == "biz_date_desc" else " ORDER BY biz_date ASC, pay_time ASC, id ASC"

    with get_db() as conn:
        rows = conn.execute(
            f"SELECT {BILL_COLUMNS} FROM bills{where_sql}{order_sql}", params
        ).fetchall()
        bills = [bill_dict(r) for r in rows]
        if group_meals and not review_only:
            all_items = group_meals_items(bills)
            total = len(all_items)
            start = (page - 1) * page_size
            items = all_items[start : start + page_size]
        else:
            total = len(bills)
            start = (page - 1) * page_size
            items = bills[start : start + page_size]
    return {"page": page, "page_size": page_size, "total": total, "items": items}


@router.get("/bills/{bill_id}")
def get_bill(bill_id: int, include_deleted: bool = False):
    with get_db() as conn:
        row = get_bill_row(conn, bill_id, include_deleted=include_deleted)
        if row is None:
            raise not_found(f"bill {bill_id} not found")
        return bill_dict(row)


@router.post("/bills", status_code=201)
def post_bill(payload: dict = Body(...)):
    with get_db() as conn:
        return create_manual_bill(conn, payload)


@router.patch("/bills/{bill_id}")
def patch_bill_route(bill_id: int, payload: dict = Body(...)):
    with get_db() as conn:
        return patch_bill(conn, bill_id, payload)


@router.delete("/bills/{bill_id}")
def delete_bill_route(bill_id: int):
    with get_db() as conn:
        return delete_bill(conn, bill_id)


@router.post("/bills/{bill_id}/restore")
def restore_bill_route(bill_id: int):
    with get_db() as conn:
        return restore_bill(conn, bill_id)


@router.post("/reclassify")
def reclassify_route(payload: dict = Body(...)):
    if not isinstance(payload, dict):
        raise bad_request("invalid request body")
    extra = set(payload.keys()) - {"month", "dry_run"}
    if extra:
        raise bad_request(f"unsupported fields: {', '.join(sorted(extra))}")
    month = validate_month(payload.get("month"))
    dry_run = payload.get("dry_run", True)
    if not isinstance(dry_run, bool):
        raise bad_request("dry_run must be a boolean")
    with get_db() as conn:
        return reclassify_month(conn, month, dry_run=dry_run)


@router.post("/bills/batch_import")
def batch_import_route(payload: dict = Body(...)):
    with get_db() as conn:
        return batch_import(conn, payload)
