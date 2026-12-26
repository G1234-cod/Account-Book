from __future__ import annotations

import csv
import io
import json
from typing import Optional

from fastapi import APIRouter, Depends, Query, Response

from ..auth import require_auth
from ..config import DATE_RE, now_iso
from ..db import get_db
from ..errors import bad_request
from ..services import BILL_COLUMNS, bill_dict, validate_month

router = APIRouter(prefix="/api/v1", tags=["export"], dependencies=[Depends(require_auth)])

EXPORT_CSV_COLUMNS = [
    "id",
    "pay_time",
    "biz_date",
    "channel",
    "source_type",
    "direction",
    "tx_type",
    "amount_cents",
    "currency",
    "raw_payee",
    "category_code",
    "sub_tag",
    "note",
    "related_bill_id",
    "rule_source",
    "is_low_confidence",
    "is_manual_locked",
    "reviewed_at",
    "account_from",
    "account_to",
    "created_at",
    "updated_at",
]


@router.get("/export")
def export_data(
    format: str = "csv",
    month: Optional[str] = None,
    from_: Optional[str] = Query(None, alias="from"),
    to: Optional[str] = None,
):
    if format not in ("csv", "json"):
        raise bad_request("format must be csv or json")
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

    where = ["deleted_at IS NULL"]
    params: list = []
    if month is not None:
        where.append("biz_date LIKE ?")
        params.append(f"{month}%")
    if from_ is not None:
        where.append("biz_date >= ?")
        params.append(from_)
    if to is not None:
        where.append("biz_date <= ?")
        params.append(to)
    suffix = month or (f"{from_ or 'start'}_{to or 'end'}" if (from_ or to) else "all")

    with get_db() as conn:
        rows = conn.execute(
            f"SELECT {BILL_COLUMNS} FROM bills WHERE {' AND '.join(where)} ORDER BY id ASC", params
        ).fetchall()
        bills = [bill_dict(r) for r in rows]

    if format == "json":
        body = json.dumps(
            {"exported_at": now_iso(), "month": month, "bills": bills},
            ensure_ascii=False,
            indent=2,
        )
        return Response(
            content=body.encode("utf-8"),
            media_type="application/json; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="ledger-export-{suffix}.json"'},
        )

    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(EXPORT_CSV_COLUMNS)
    for b in bills:
        row = []
        for col in EXPORT_CSV_COLUMNS:
            v = b.get(col)
            if isinstance(v, bool):
                v = "true" if v else "false"
            elif v is None:
                v = ""
            row.append(v)
        writer.writerow(row)
    content = ("\ufeff" + buf.getvalue()).encode("utf-8")
    return Response(
        content=content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="ledger-export-{suffix}.csv"'},
    )
