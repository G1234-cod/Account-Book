from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Optional

from . import classifier
from .config import (
    CHANNELS,
    COST_TYPES,
    DATE_RE,
    MONTH_RE,
    TX_DIRECTION,
    TX_TYPES,
    biz_date_of,
    current_biz_date,
    current_month,
    iso,
    month_days,
    month_last_date,
    next_month,
    now_dt,
    now_iso,
    parse_iso,
    prev_month,
)
from .errors import ApiError, bad_request, conflict, forbidden, not_found
from .sanitizer import join_raw_text, sanitize_text

BOOL_FIELDS = ("is_low_confidence", "is_manual_locked")
EDITABLE_BILL_FIELDS = (
    "tx_type",
    "category_code",
    "sub_tag",
    "note",
    "related_bill_id",
    "account_from",
    "account_to",
    "possible_duplicate_of",
)
BILL_COLUMNS = (
    "id,channel,source_type,direction,tx_type,amount_cents,currency,raw_payee,raw_text,"
    "category_code,sub_tag,biz_date,pay_time,account_from,account_to,note,related_bill_id,"
    "suggested_related_bill_id,possible_duplicate_of,rule_source,is_low_confidence,"
    "is_manual_locked,reviewed_at,source_bill_id,external_txn_id,source_ref,"
    "recurring_rule_id,deleted_at,created_at,updated_at"
)


# ---------------------------------------------------------------------------
# shared helpers
# ---------------------------------------------------------------------------


def bill_dict(row: sqlite3.Row | dict | None) -> dict | None:
    if row is None:
        return None
    data = dict(row)
    for key in BOOL_FIELDS:
        if key in data:
            data[key] = bool(data[key])
    return data


def get_bill_row(conn: sqlite3.Connection, bill_id: int, include_deleted: bool = False) -> sqlite3.Row | None:
    row = conn.execute(f"SELECT {BILL_COLUMNS} FROM bills WHERE id = ?", (bill_id,)).fetchone()
    if row is None:
        return None
    if row["deleted_at"] is not None and not include_deleted:
        return None
    return row


def add_event(
    conn: sqlite3.Connection,
    bill_id: int,
    event_type: str,
    actor: str,
    before: Any = None,
    after: Any = None,
    now: Optional[str] = None,
) -> None:
    conn.execute(
        "INSERT INTO bill_events(bill_id, event_type, actor, before_json, after_json, created_at) VALUES (?,?,?,?,?,?)",
        (
            bill_id,
            event_type,
            actor,
            json.dumps(before, ensure_ascii=False) if before is not None else None,
            json.dumps(after, ensure_ascii=False) if after is not None else None,
            now or now_iso(),
        ),
    )


def get_setting(conn: sqlite3.Connection, key: str, default: Optional[str] = None) -> Optional[str]:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn: sqlite3.Connection, key: str, value: str, now: Optional[str] = None) -> None:
    conn.execute(
        "INSERT INTO settings(key, value, updated_at) VALUES (?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (key, str(value), now or now_iso()),
    )


def validate_month(month: str | None, field: str = "month") -> str:
    if not month or not MONTH_RE.match(month):
        raise bad_request(f"{field} must be YYYY-MM")
    return month


def _to_cents(value: Any, field: str = "amount_cents") -> int:
    if isinstance(value, bool) or value is None:
        raise bad_request(f"{field} must be a positive integer")
    try:
        n = int(value)
    except (TypeError, ValueError):
        raise bad_request(f"{field} must be a positive integer")
    if isinstance(value, float) and value != n:
        raise bad_request(f"{field} must be an integer")
    if n <= 0:
        raise bad_request(f"{field} must be > 0")
    return n


def yuan_to_cents(text: str) -> int:
    s = str(text).strip()
    s = re.sub(r"[¥￥,，元\s]", "", s)
    if not s or not re.fullmatch(r"-?\d+(\.\d+)?", s):
        raise ValueError(f"invalid amount: {text}")
    d = Decimal(s)
    cents = int((d * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return cents


def dedup_window_seconds(conn: sqlite3.Connection) -> int:
    try:
        return max(0, int(get_setting(conn, "dedup_window_seconds", "10") or "10"))
    except ValueError:
        return 10


def find_possible_duplicate(
    conn: sqlite3.Connection,
    channel: str,
    direction: str,
    amount_cents: int,
    pay_time_iso: str,
    window_seconds: int,
    exclude_id: Optional[int] = None,
) -> Optional[int]:
    sql = """
        SELECT id FROM bills
        WHERE deleted_at IS NULL AND channel = ? AND direction = ? AND amount_cents = ?
          AND ABS((julianday(pay_time) - julianday(?)) * 86400.0) <= ?
    """
    params: list[Any] = [channel, direction, amount_cents, pay_time_iso, window_seconds]
    if exclude_id is not None:
        sql += " AND id <> ?"
        params.append(exclude_id)
    sql += " ORDER BY pay_time ASC, id ASC LIMIT 1"
    row = conn.execute(sql, params).fetchone()
    return int(row["id"]) if row else None


def insert_bill(conn: sqlite3.Connection, fields: dict, event_type: Optional[str] = None, actor: str = "user") -> int:
    cols = [c.strip() for c in BILL_COLUMNS.split(",")]
    values = [fields.get(c) for c in cols if c != "id"]
    col_sql = ",".join([c for c in cols if c != "id"])
    q = ",".join(["?"] * len(values))
    cur = conn.execute(f"INSERT INTO bills({col_sql}) VALUES ({q})", values)
    bill_id = int(cur.lastrowid)
    if event_type:
        add_event(conn, bill_id, event_type, actor, after={"bill_id": bill_id}, now=fields.get("created_at"))
    return bill_id


def _validate_related_bill(conn: sqlite3.Connection, bill_id: Optional[int], self_id: Optional[int]) -> None:
    if bill_id is None:
        return
    if not isinstance(bill_id, int):
        raise bad_request("related_bill_id must be an integer")
    if self_id is not None and bill_id == self_id:
        raise bad_request("related_bill_id cannot reference itself")
    target = conn.execute("SELECT id, tx_type, deleted_at FROM bills WHERE id = ?", (bill_id,)).fetchone()
    if target is None or target["deleted_at"] is not None or target["tx_type"] != "expense":
        raise bad_request("related_bill_id must reference an undeleted expense bill")


def _validate_possible_duplicate(conn: sqlite3.Connection, dup_id: Optional[int], self_id: Optional[int]) -> None:
    if dup_id is None:
        return
    if not isinstance(dup_id, int):
        raise bad_request("possible_duplicate_of must be an integer")
    if self_id is not None and dup_id == self_id:
        raise bad_request("possible_duplicate_of cannot reference itself")
    target = conn.execute("SELECT id FROM bills WHERE id = ?", (dup_id,)).fetchone()
    if target is None:
        raise bad_request("possible_duplicate_of must reference an existing bill")


# ---------------------------------------------------------------------------
# manual create / patch / delete / restore / reclassify
# ---------------------------------------------------------------------------


def create_manual_bill(conn: sqlite3.Connection, payload: dict) -> dict:
    allowed = {
        "pay_time",
        "amount_cents",
        "direction",
        "tx_type",
        "category_code",
        "sub_tag",
        "raw_payee",
        "raw_text",
        "note",
        "account_from",
        "account_to",
        "related_bill_id",
        "channel",
    }
    extra = set(payload.keys()) - allowed
    if extra:
        raise bad_request(f"unsupported fields: {', '.join(sorted(extra))}")
    if payload.get("channel") not in (None, "manual"):
        raise bad_request("channel must be 'manual'")
    amount_cents = _to_cents(payload.get("amount_cents"))
    direction = payload.get("direction")
    tx_type = payload.get("tx_type")
    category_code = payload.get("category_code")
    sub_tag = payload.get("sub_tag", "") or ""
    if direction not in ("out", "in"):
        raise bad_request("direction must be 'out' or 'in'")
    if tx_type not in TX_TYPES:
        raise bad_request("invalid tx_type")
    if not category_code:
        raise bad_request("category_code is required")
    try:
        classifier.classify_manual_fields(conn, direction, tx_type, category_code, sub_tag)
    except ValueError as exc:
        raise bad_request(str(exc))

    now = now_dt()
    now_s = iso(now)
    if payload.get("pay_time") is not None:
        try:
            pay_dt = parse_iso(str(payload["pay_time"]))
        except Exception:
            raise bad_request("pay_time must be ISO 8601")
    else:
        pay_dt = now
    pay_iso = iso(pay_dt)
    biz_date = biz_date_of(pay_dt)

    related = payload.get("related_bill_id")
    _validate_related_bill(conn, related, None)

    raw_payee = str(payload.get("raw_payee") or "").strip()[:200]
    raw_text = sanitize_text(payload.get("raw_text") or "")
    currency = "CNY"
    fields = {
        "channel": "manual",
        "source_type": "manual",
        "direction": direction,
        "tx_type": tx_type,
        "amount_cents": amount_cents,
        "currency": currency,
        "raw_payee": raw_payee,
        "raw_text": raw_text,
        "category_code": category_code if tx_type == "expense" else "other",
        "sub_tag": sub_tag if tx_type == "expense" else "",
        "biz_date": biz_date,
        "pay_time": pay_iso,
        "account_from": (str(payload["account_from"]).strip()[:100] if payload.get("account_from") else None),
        "account_to": (str(payload["account_to"]).strip()[:100] if payload.get("account_to") else None),
        "note": str(payload.get("note") or ""),
        "related_bill_id": related,
        "suggested_related_bill_id": None,
        "possible_duplicate_of": None,
        "rule_source": "manual",
        "is_low_confidence": 0,
        "is_manual_locked": 1,
        "reviewed_at": now_s,
        "source_bill_id": None,
        "external_txn_id": None,
        "source_ref": None,
        "recurring_rule_id": None,
        "deleted_at": None,
        "created_at": now_s,
        "updated_at": now_s,
    }
    bill_id = insert_bill(conn, fields, event_type="manual_create", actor="user")
    row = get_bill_row(conn, bill_id)
    return bill_dict(row)


def patch_bill(conn: sqlite3.Connection, bill_id: int, payload: dict) -> dict:
    if not isinstance(payload, dict) or not payload:
        raise bad_request("request body must contain at least one field")
    allowed = set(EDITABLE_BILL_FIELDS) | {"reviewed", "is_manual_locked"}
    unknown = set(payload.keys()) - allowed
    if unknown:
        raise bad_request(f"unsupported fields: {', '.join(sorted(unknown))}")

    row = get_bill_row(conn, bill_id)
    if row is None:
        raise not_found(f"bill {bill_id} not found")
    old = dict(row)
    now_s = now_iso()
    updated = dict(old)

    editable_present = [k for k in EDITABLE_BILL_FIELDS if k in payload]
    has_lock = "is_manual_locked" in payload
    lock_false = has_lock and payload["is_manual_locked"] is False
    if lock_false and (editable_present or (has_lock and len(payload) > 1 and set(payload) - {"is_manual_locked", "reviewed"})):
        raise bad_request("is_manual_locked=false cannot be combined with editable fields")
    if lock_false and ("reviewed" in payload and set(payload) - {"is_manual_locked", "reviewed"}):
        raise bad_request("is_manual_locked=false cannot be combined with editable fields")

    # Build candidate field changes
    if editable_present:
        new_tx = payload.get("tx_type", old["tx_type"])
        if new_tx not in TX_TYPES:
            raise bad_request("invalid tx_type")
        direction = old["direction"]
        if direction not in TX_DIRECTION.get(new_tx, ()):
            raise bad_request("direction is not allowed for tx_type")
        new_cat = payload.get("category_code", old["category_code"])
        new_sub = payload.get("sub_tag", old["sub_tag"])
        if new_tx != "expense":
            if "category_code" in payload and new_cat != "other":
                raise bad_request("category_code must be 'other' when tx_type != 'expense'")
            if "sub_tag" in payload and (new_sub or "") != "":
                raise bad_request("sub_tag must be empty when tx_type != 'expense'")
            new_cat, new_sub = "other", ""
        else:
            if new_cat is None:
                raise bad_request("category_code is required")
            if "category_code" in payload or new_tx != old["tx_type"]:
                cat = conn.execute("SELECT is_active FROM categories WHERE code = ?", (new_cat,)).fetchone()
                if cat is None or not cat["is_active"]:
                    raise bad_request("category_code must be an active category")
            sub = new_sub or ""
            if sub not in ("", "breakfast", "lunch", "dinner"):
                raise bad_request("invalid sub_tag")
            if new_cat != "meal" and sub != "":
                raise bad_request("sub_tag is only allowed for meal category")
            new_sub = sub
        updated["tx_type"] = new_tx
        updated["category_code"] = new_cat
        updated["sub_tag"] = new_sub

        if "related_bill_id" in payload:
            _validate_related_bill(conn, payload["related_bill_id"], bill_id)
            updated["related_bill_id"] = payload["related_bill_id"]
        if "possible_duplicate_of" in payload:
            _validate_possible_duplicate(conn, payload["possible_duplicate_of"], bill_id)
            updated["possible_duplicate_of"] = payload["possible_duplicate_of"]
        if "note" in payload:
            updated["note"] = str(payload["note"] or "")
        if "account_from" in payload:
            updated["account_from"] = (str(payload["account_from"]).strip()[:100] if payload["account_from"] else None)
        if "account_to" in payload:
            updated["account_to"] = (str(payload["account_to"]).strip()[:100] if payload["account_to"] else None)

    if "reviewed" in payload:
        if not isinstance(payload["reviewed"], bool):
            raise bad_request("reviewed must be a boolean")
        updated["reviewed_at"] = now_s if payload["reviewed"] else None

    need_unlock_recalc = False
    if "is_manual_locked" in payload:
        val = payload["is_manual_locked"]
        if not isinstance(val, bool):
            raise bad_request("is_manual_locked must be a boolean")
        if val is True:
            if not editable_present:
                updated["is_manual_locked"] = 1
        else:  # false -> unlock and recompute (only allowed alone, optionally with reviewed)
            need_unlock_recalc = True
            updated["is_manual_locked"] = 0
    if editable_present:
        updated["is_manual_locked"] = 1

    if need_unlock_recalc:
        res = classifier.classify(
            conn,
            direction=updated["direction"],
            amount_cents=updated["amount_cents"],
            pay_time=parse_iso(updated["pay_time"]),
            raw_payee=updated["raw_payee"],
            raw_text=updated["raw_text"],
            channel=updated["channel"],
            source_hint=old["tx_type"],
            exclude_bill_id=bill_id,
        )
        updated["tx_type"] = res["tx_type"]
        updated["category_code"] = res["category_code"]
        updated["sub_tag"] = res["sub_tag"]
        updated["rule_source"] = res["rule_source"]
        updated["is_low_confidence"] = int(res["is_low_confidence"])
        updated["suggested_related_bill_id"] = res["suggested_related_bill_id"]
        if res["note"] and not updated["note"]:
            updated["note"] = res["note"]
        if updated["tx_type"] not in ("split_in", "refund"):
            updated["related_bill_id"] = None

    updated["updated_at"] = now_s

    # Reviewed confirmation (alone or with classification fields during 抽检) -> review_update
    only_review = set(payload.keys()) == {"reviewed"}
    event_type = "review_update" if (only_review or payload.get("reviewed") is True) else "manual_patch"
    set_cols = [c for c in updated.keys() if c != "id" and updated[c] != old.get(c)]
    if updated["updated_at"] != old["updated_at"]:
        if "updated_at" not in set_cols:
            set_cols.append("updated_at")
    if set_cols:
        sql = "UPDATE bills SET " + ", ".join(f"{c} = ?" for c in set_cols) + " WHERE id = ?"
        conn.execute(sql, [updated[c] for c in set_cols] + [bill_id])
    before = {k: (bool(old[k]) if k in BOOL_FIELDS else old[k]) for k in set_cols if k != "updated_at"}
    after = {k: (bool(updated[k]) if k in BOOL_FIELDS else updated[k]) for k in set_cols if k != "updated_at"}
    add_event(conn, bill_id, event_type, "user", before=before, after=after, now=now_s)
    return bill_dict(get_bill_row(conn, bill_id))


def delete_bill(conn: sqlite3.Connection, bill_id: int) -> dict:
    row = conn.execute(f"SELECT {BILL_COLUMNS} FROM bills WHERE id = ?", (bill_id,)).fetchone()
    if row is None:
        raise not_found(f"bill {bill_id} not found")
    now_s = now_iso()
    deleted_at = row["deleted_at"]
    if deleted_at is None:
        deleted_at = now_s
        conn.execute("UPDATE bills SET deleted_at = ?, updated_at = ? WHERE id = ?", (deleted_at, now_s, bill_id))
        add_event(conn, bill_id, "delete", "user", before={"deleted_at": None}, after={"deleted_at": deleted_at}, now=now_s)
    related = conn.execute(
        "SELECT id FROM bills WHERE related_bill_id = ? AND deleted_at IS NULL AND id <> ? ORDER BY id",
        (bill_id, bill_id),
    ).fetchall()
    return {"id": bill_id, "deleted_at": deleted_at, "related_bill_ids": [int(r["id"]) for r in related]}


def restore_bill(conn: sqlite3.Connection, bill_id: int) -> dict:
    row = conn.execute(f"SELECT {BILL_COLUMNS} FROM bills WHERE id = ?", (bill_id,)).fetchone()
    if row is None:
        raise not_found(f"bill {bill_id} not found")
    if row["deleted_at"] is not None:
        now_s = now_iso()
        conn.execute("UPDATE bills SET deleted_at = NULL, updated_at = ? WHERE id = ?", (now_s, bill_id))
        add_event(conn, bill_id, "restore", "user", before={"deleted_at": row["deleted_at"]}, after={"deleted_at": None}, now=now_s)
    return bill_dict(get_bill_row(conn, bill_id, include_deleted=True))


def _recompute_payload(old: dict) -> dict:
    return {
        "tx_type": old["tx_type"],
        "category_code": old["category_code"],
        "sub_tag": old["sub_tag"],
        "rule_source": old["rule_source"],
        "is_low_confidence": bool(old["is_low_confidence"]),
        "suggested_related_bill_id": old["suggested_related_bill_id"],
    }


def reclassify_month(conn: sqlite3.Connection, month: str, dry_run: bool = True) -> dict:
    validate_month(month)
    rows = conn.execute(
        f"SELECT {BILL_COLUMNS} FROM bills WHERE deleted_at IS NULL AND biz_date LIKE ? ORDER BY id ASC",
        (f"{month}%",),
    ).fetchall()
    scanned = len(rows)
    skipped_locked = 0
    skipped_recurring = 0
    diff: list[dict] = []
    now_s = now_iso()
    for r in rows:
        old = dict(r)
        if old["source_type"] == "recurring":
            skipped_recurring += 1
            continue
        if old["is_manual_locked"]:
            skipped_locked += 1
            continue
        res = classifier.classify(
            conn,
            direction=old["direction"],
            amount_cents=old["amount_cents"],
            pay_time=parse_iso(old["pay_time"]),
            raw_payee=old["raw_payee"],
            raw_text=old["raw_text"],
            channel=old["channel"],
            source_hint=old["tx_type"],
            exclude_bill_id=old["id"],
        )
        before = _recompute_payload(old)
        after = {
            "tx_type": res["tx_type"],
            "category_code": res["category_code"],
            "sub_tag": res["sub_tag"],
            "rule_source": res["rule_source"],
            "is_low_confidence": bool(res["is_low_confidence"]),
            "suggested_related_bill_id": res["suggested_related_bill_id"],
        }
        if before == after:
            continue
        diff.append({"bill_id": int(old["id"]), "before": before, "after": after})
        if not dry_run:
            related = old["related_bill_id"]
            if after["tx_type"] not in ("split_in", "refund"):
                related = None
            conn.execute(
                "UPDATE bills SET tx_type=?, category_code=?, sub_tag=?, rule_source=?, is_low_confidence=?, "
                "suggested_related_bill_id=?, related_bill_id=?, updated_at=? WHERE id=?",
                (
                    after["tx_type"],
                    after["category_code"],
                    after["sub_tag"],
                    after["rule_source"],
                    int(after["is_low_confidence"]),
                    after["suggested_related_bill_id"],
                    related,
                    now_s,
                    old["id"],
                ),
            )
            add_event(conn, old["id"], "reclassify", "user", before=before, after=after, now=now_s)
    return {
        "month": month,
        "dry_run": bool(dry_run),
        "scanned": scanned,
        "changed": len(diff),
        "skipped_locked": skipped_locked,
        "skipped_recurring": skipped_recurring,
        "applied": bool(not dry_run),
        "diff": diff,
    }


# ---------------------------------------------------------------------------
# statistics / budgets / recurring helpers
# ---------------------------------------------------------------------------


def _month_bills(conn: sqlite3.Connection, month: str) -> list[sqlite3.Row]:
    return conn.execute(
        f"SELECT {BILL_COLUMNS} FROM bills WHERE deleted_at IS NULL AND biz_date LIKE ? ORDER BY id ASC",
        (f"{month}%",),
    ).fetchall()


def _attributed_bills(conn: sqlite3.Connection, month: str) -> list[dict]:
    """Return expense/split_in/refund rows with attribution category_code and signed cents."""
    rows = _month_bills(conn, month)
    result: list[dict] = []
    for r in rows:
        if r["tx_type"] == "expense":
            result.append({"category_code": r["category_code"], "signed": r["amount_cents"], "id": r["id"]})
        elif r["tx_type"] in ("split_in", "refund"):
            cat = r["category_code"]
            related_id = r["related_bill_id"]
            if related_id is not None:
                rel = conn.execute(
                    "SELECT id, tx_type, category_code, deleted_at FROM bills WHERE id = ?", (related_id,)
                ).fetchone()
                if rel is not None and rel["deleted_at"] is None and rel["tx_type"] == "expense":
                    cat = rel["category_code"]
            result.append({"category_code": cat, "signed": -r["amount_cents"], "id": r["id"]})
    return result


def compute_today_spent(conn: sqlite3.Connection, biz_date: Optional[str] = None) -> int:
    d = biz_date or current_biz_date()
    row = conn.execute(
        """
        SELECT COALESCE(SUM(CASE tx_type
            WHEN 'expense' THEN amount_cents
            WHEN 'split_in' THEN -amount_cents
            WHEN 'refund' THEN -amount_cents
            ELSE 0 END), 0) AS net
        FROM bills WHERE deleted_at IS NULL AND biz_date = ?
        """,
        (d,),
    ).fetchone()
    return int(row["net"] or 0)


def ensure_budget_row(conn: sqlite3.Connection, month: str, now_s: Optional[str] = None) -> sqlite3.Row | None:
    """Return budget row for month; inherit latest earlier limit (obs=0) when absent."""
    row = conn.execute("SELECT * FROM budgets WHERE month = ?", (month,)).fetchone()
    if row is not None:
        return row
    earlier = conn.execute(
        "SELECT month, total_elastic_limit_cents FROM budgets WHERE month < ? ORDER BY month DESC LIMIT 1",
        (month,),
    ).fetchone()
    if earlier is None:
        return None
    ts = now_s or now_iso()
    conn.execute(
        "INSERT INTO budgets(month, total_elastic_limit_cents, observation_mode, created_at, updated_at) VALUES (?,?,0,?,?)",
        (month, earlier["total_elastic_limit_cents"], ts, ts),
    )
    return conn.execute("SELECT * FROM budgets WHERE month = ?", (month,)).fetchone()


def budget_to_dict(row: sqlite3.Row | None, month: str) -> dict:
    if row is None:
        return {
            "month": month,
            "has_budget": False,
            "total_elastic_limit_cents": None,
            "observation_mode": False,
            "created_at": None,
            "updated_at": None,
        }
    return {
        "month": row["month"],
        "has_budget": True,
        "total_elastic_limit_cents": int(row["total_elastic_limit_cents"]),
        "observation_mode": bool(row["observation_mode"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def get_budget(conn: sqlite3.Connection, month: str) -> dict:
    validate_month(month)
    row = ensure_budget_row(conn, month)
    return budget_to_dict(row, month)


def put_budget(conn: sqlite3.Connection, month: str, payload: dict) -> dict:
    validate_month(month)
    allowed = {"total_elastic_limit_cents", "observation_mode"}
    if set(payload.keys()) - allowed:
        raise bad_request(f"unsupported fields: {', '.join(sorted(set(payload.keys()) - allowed))}")
    if not payload:
        raise bad_request("at least one field is required")
    if "total_elastic_limit_cents" in payload:
        val = payload["total_elastic_limit_cents"]
        if isinstance(val, bool) or not isinstance(val, int) or val < 0:
            raise bad_request("total_elastic_limit_cents must be >= 0")
    if "observation_mode" in payload and not isinstance(payload["observation_mode"], bool):
        raise bad_request("observation_mode must be a boolean")

    now_s = now_iso()
    row = conn.execute("SELECT * FROM budgets WHERE month = ?", (month,)).fetchone()
    if row is None:
        since_any = conn.execute("SELECT COUNT(*) AS c FROM budgets").fetchone()["c"]
        earlier = conn.execute(
            "SELECT total_elastic_limit_cents FROM budgets WHERE month < ? ORDER BY month DESC LIMIT 1", (month,)
        ).fetchone()
        total = payload.get(
            "total_elastic_limit_cents",
            int(earlier["total_elastic_limit_cents"]) if earlier is not None else 0,
        )
        if "observation_mode" in payload:
            obs = 1 if payload["observation_mode"] else 0
        else:
            obs = 1 if int(since_any) == 0 else 0
        conn.execute(
            "INSERT INTO budgets(month, total_elastic_limit_cents, observation_mode, created_at, updated_at) VALUES (?,?,?,?,?)",
            (month, int(total), obs, now_s, now_s),
        )
    else:
        total = payload.get("total_elastic_limit_cents", row["total_elastic_limit_cents"])
        obs = (1 if payload["observation_mode"] else 0) if "observation_mode" in payload else row["observation_mode"]
        conn.execute(
            "UPDATE budgets SET total_elastic_limit_cents = ?, observation_mode = ?, updated_at = ? WHERE month = ?",
            (int(total), int(obs), now_s, month),
        )
    return budget_to_dict(conn.execute("SELECT * FROM budgets WHERE month = ?", (month,)).fetchone(), month)


def monthly_stats(conn: sqlite3.Connection, month: Optional[str] = None, now: Optional[datetime] = None) -> dict:
    now_dt_v = now or now_dt()
    month = month or current_month(now_dt_v)
    validate_month(month)
    cur_month = current_month(now_dt_v)
    today = current_biz_date(now_dt_v)

    rows = _month_bills(conn, month)
    cats = {r["code"]: r for r in conn.execute("SELECT * FROM categories").fetchall()}

    net_expense = 0
    income_cents = 0
    small_count = 0
    small_cents = 0
    by_cat: dict[str, dict] = {}
    for r in rows:
        if r["tx_type"] == "income":
            income_cents += int(r["amount_cents"])
        elif r["tx_type"] == "expense" and r["amount_cents"] <= 3000:
            small_count += 1
            small_cents += int(r["amount_cents"])

    attributed = _attributed_bills(conn, month)
    by_cost = {c: 0 for c in COST_TYPES}
    for item in attributed:
        sign = item["signed"]
        net_expense += sign
        code = item["category_code"]
        cat = cats.get(code)
        cost_type = cat["cost_type"] if cat else "elastic"
        by_cost[cost_type] = by_cost.get(cost_type, 0) + sign
        if code not in by_cat:
            by_cat[code] = {
                "category_code": code,
                "name": cat["name"] if cat else code,
                "cost_type": cost_type,
                "net_expense_cents": 0,
                "count": 0,
                "_sort": cat["sort_order"] if cat else 999,
            }
        by_cat[code]["net_expense_cents"] += sign
        by_cat[code]["count"] += 1

    by_category = sorted(by_cat.values(), key=lambda x: (x["_sort"], x["category_code"]))
    for item in by_category:
        item.pop("_sort", None)

    # ---- budget status ----
    budget_row = ensure_budget_row(conn, month, now_s=iso(now_dt_v))
    if budget_row is None:
        budget_status = {
            "has_budget": False,
            "observation_mode": False,
            "total_elastic_limit_cents": None,
            "elastic_net_expense_cents": None,
            "scheduled_elastic_pending_cents": None,
            "remaining_elastic_cents": None,
            "remaining_days": 0,
            "today_safety_line_cents": None,
            "today_spent_cents": None,
            "over_budget": False,
            "warning_level": "normal",
        }
    else:
        total_limit = int(budget_row["total_elastic_limit_cents"])
        obs = bool(budget_row["observation_mode"])
        elastic_net = by_cost["elastic"]
        is_current = month == cur_month
        pending = 0
        if is_current:
            last_day = month_last_date(month)
            rec_rows = conn.execute(
                """
                SELECT rr.amount_cents, rr.next_run_at, c.cost_type
                FROM recurring_rules rr JOIN categories c ON c.code = rr.category_code
                WHERE rr.is_active = 1 AND rr.direction = 'out' AND rr.tx_type = 'expense' AND c.cost_type = 'elastic'
                """
            ).fetchall()
            for rr in rec_rows:
                d = biz_date_of(parse_iso(rr["next_run_at"]))
                if d[:7] == month and today < d <= last_day:
                    pending += int(rr["amount_cents"])
        remaining = max(0, total_limit - elastic_net - pending)
        if is_current:
            y, m, dday = (int(x) for x in today.split("-"))
            remaining_days = month_days(month) - dday + 1
            today_spent = compute_today_spent(conn, today)
        else:
            remaining_days = 0
            today_spent = None
        if is_current and remaining_days > 0 and not obs:
            safety = remaining // remaining_days
        else:
            safety = None
        over_budget = (elastic_net + pending) > total_limit
        if obs:
            warning = "normal"
        elif over_budget:
            warning = "over_budget"
        elif total_limit > 0 and remaining <= Decimal(total_limit) * Decimal("0.2"):
            warning = "near_limit"
        else:
            warning = "normal"
        budget_status = {
            "has_budget": True,
            "observation_mode": obs,
            "total_elastic_limit_cents": total_limit,
            "elastic_net_expense_cents": elastic_net,
            "scheduled_elastic_pending_cents": pending,
            "remaining_elastic_cents": remaining,
            "remaining_days": remaining_days,
            "today_safety_line_cents": safety,
            "today_spent_cents": today_spent,
            "over_budget": bool(over_budget),
            "warning_level": warning,
        }

    return {
        "month": month,
        "as_of_biz_date": today,
        "net_expense_cents": net_expense,
        "income_cents": income_cents,
        "by_cost_type": by_cost,
        "by_category": by_category,
        "budget_status": budget_status,
        "today": {"biz_date": today, "spent_cents": compute_today_spent(conn, today)},
        "small_freq_summary": {"threshold_cents": 3000, "count": small_count, "cents": small_cents},
    }


def stats_rules(conn: sqlite3.Connection, month: Optional[str] = None) -> dict:
    month = month or current_month()
    validate_month(month)
    rows = _month_bills(conn, month)
    rule_sources = ["keyword", "payee_map", "time_guess", "default", "manual", "recurring", "import"]
    tx_types = list(TX_TYPES)
    by_rule = {k: 0 for k in rule_sources}
    by_tx = {k: 0 for k in tx_types}
    low = 0
    unreviewed = 0
    for r in rows:
        if r["rule_source"] in by_rule:
            by_rule[r["rule_source"]] += 1
        if r["tx_type"] in by_tx:
            by_tx[r["tx_type"]] += 1
        if r["is_low_confidence"]:
            low += 1
        if r["reviewed_at"] is None and (r["rule_source"] in ("time_guess", "default") or r["is_low_confidence"]):
            unreviewed += 1
    return {
        "month": month,
        "total_bills": len(rows),
        "low_confidence_count": low,
        "unreviewed_count": unreviewed,
        "by_rule_source": by_rule,
        "by_tx_type": by_tx,
    }


# ---------------------------------------------------------------------------
# recurring rules
# ---------------------------------------------------------------------------


def recurring_to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "amount_cents": int(row["amount_cents"]),
        "direction": row["direction"],
        "tx_type": row["tx_type"],
        "category_code": row["category_code"],
        "sub_tag": row["sub_tag"],
        "day_of_month": int(row["day_of_month"]),
        "next_run_at": row["next_run_at"],
        "last_run_at": row["last_run_at"],
        "last_run_status": row["last_run_status"],
        "is_active": bool(row["is_active"]),
        "note": row["note"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _due_datetime(month: str, day_of_month: int) -> datetime:
    last = month_days(month)
    day = last if day_of_month == -1 else min(day_of_month, last)
    y, m = int(month[:4]), int(month[5:7])
    return datetime(y, m, day, 4, 5, 0, tzinfo=now_dt().tzinfo)


def compute_next_run(day_of_month: int, now: Optional[datetime] = None) -> str:
    now = now or now_dt()
    cur = current_month(now)
    target = _due_datetime(cur, day_of_month)
    if target <= now:
        target = _due_datetime(next_month(cur), day_of_month)
    return iso(target)


def _validate_recurring_fields(conn: sqlite3.Connection, data: dict) -> None:
    if not isinstance(data.get("name"), str) or not data["name"].strip():
        raise bad_request("name is required")
    amt = data.get("amount_cents")
    if isinstance(amt, bool) or not isinstance(amt, int) or amt <= 0:
        raise bad_request("amount_cents must be > 0")
    direction = data.get("direction", "out")
    tx_type = data.get("tx_type", "expense")
    if direction not in ("out", "in"):
        raise bad_request("invalid direction")
    if tx_type not in TX_TYPES:
        raise bad_request("invalid tx_type")
    if direction not in TX_DIRECTION.get(tx_type, ()):
        raise bad_request("direction is not allowed for tx_type")
    dom = data.get("day_of_month")
    if isinstance(dom, bool) or not isinstance(dom, int) or not (dom == -1 or 1 <= dom <= 31):
        raise bad_request("day_of_month must be 1-31 or -1")
    cat = data.get("category_code")
    sub = data.get("sub_tag", "") or ""
    try:
        classifier.classify_manual_fields(conn, direction, tx_type, cat, sub)
    except ValueError as exc:
        raise bad_request(str(exc))
    if not isinstance(data.get("note", ""), str):
        raise bad_request("note must be a string")
    if "is_active" in data and not isinstance(data["is_active"], bool):
        raise bad_request("is_active must be a boolean")


def create_recurring(conn: sqlite3.Connection, payload: dict) -> dict:
    allowed = {
        "name",
        "amount_cents",
        "direction",
        "tx_type",
        "category_code",
        "sub_tag",
        "day_of_month",
        "is_active",
        "note",
    }
    extra = set(payload.keys()) - allowed
    if extra:
        raise bad_request(f"unsupported fields: {', '.join(sorted(extra))}")
    data = {
        "name": payload.get("name"),
        "amount_cents": payload.get("amount_cents"),
        "direction": payload.get("direction", "out"),
        "tx_type": payload.get("tx_type", "expense"),
        "category_code": payload.get("category_code"),
        "sub_tag": payload.get("sub_tag", ""),
        "day_of_month": payload.get("day_of_month"),
        "is_active": payload.get("is_active", True),
        "note": payload.get("note", "") or "",
    }
    _validate_recurring_fields(conn, data)
    now_s = now_iso()
    next_run = compute_next_run(data["day_of_month"])
    cur = conn.execute(
        """
        INSERT INTO recurring_rules(name, amount_cents, direction, tx_type, category_code, sub_tag, day_of_month,
            next_run_at, last_run_at, last_run_status, is_active, note, created_at, updated_at)
        VALUES (?,?,?,?,?,?,?,?,NULL,NULL,?,?,?,?)
        """,
        (
            data["name"].strip(),
            int(data["amount_cents"]),
            data["direction"],
            data["tx_type"],
            data["category_code"],
            data["sub_tag"] if data["tx_type"] == "expense" else "",
            int(data["day_of_month"]),
            next_run,
            1 if data["is_active"] else 0,
            data["note"],
            now_s,
            now_s,
        ),
    )
    row = conn.execute("SELECT * FROM recurring_rules WHERE id = ?", (cur.lastrowid,)).fetchone()
    return recurring_to_dict(row)


def list_recurring(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM recurring_rules ORDER BY id ASC").fetchall()
    return [recurring_to_dict(r) for r in rows]


def patch_recurring(conn: sqlite3.Connection, rule_id: int, payload: dict) -> dict:
    row = conn.execute("SELECT * FROM recurring_rules WHERE id = ?", (rule_id,)).fetchone()
    if row is None:
        raise not_found(f"recurring rule {rule_id} not found")
    allowed = {"name", "amount_cents", "direction", "tx_type", "category_code", "sub_tag", "day_of_month", "is_active", "note"}
    if not payload:
        raise bad_request("request body must contain at least one field")
    extra = set(payload.keys()) - allowed
    if extra:
        raise bad_request(f"unsupported fields: {', '.join(sorted(extra))}")
    old = dict(row)
    data = {
        "name": payload.get("name", old["name"]),
        "amount_cents": payload.get("amount_cents", old["amount_cents"]),
        "direction": payload.get("direction", old["direction"]),
        "tx_type": payload.get("tx_type", old["tx_type"]),
        "category_code": payload.get("category_code", old["category_code"]),
        "sub_tag": payload.get("sub_tag", old["sub_tag"]),
        "day_of_month": payload.get("day_of_month", old["day_of_month"]),
        "is_active": payload.get("is_active", bool(old["is_active"])),
        "note": payload.get("note", old["note"]),
    }
    _validate_recurring_fields(conn, data)
    now_s = now_iso()
    next_run = old["next_run_at"]
    if "day_of_month" in payload and int(payload["day_of_month"]) != int(old["day_of_month"]):
        next_run = compute_next_run(int(data["day_of_month"]))
    conn.execute(
        """
        UPDATE recurring_rules SET name=?, amount_cents=?, direction=?, tx_type=?, category_code=?, sub_tag=?,
            day_of_month=?, next_run_at=?, is_active=?, note=?, updated_at=? WHERE id=?
        """,
        (
            data["name"].strip(),
            int(data["amount_cents"]),
            data["direction"],
            data["tx_type"],
            data["category_code"],
            data["sub_tag"] if data["tx_type"] == "expense" else "",
            int(data["day_of_month"]),
            next_run,
            1 if data["is_active"] else 0,
            data["note"],
            now_s,
            rule_id,
        ),
    )
    return recurring_to_dict(conn.execute("SELECT * FROM recurring_rules WHERE id = ?", (rule_id,)).fetchone())


def delete_recurring(conn: sqlite3.Connection, rule_id: int) -> dict:
    row = conn.execute("SELECT id FROM recurring_rules WHERE id = ?", (rule_id,)).fetchone()
    if row is None:
        raise not_found(f"recurring rule {rule_id} not found")
    conn.execute("DELETE FROM recurring_rules WHERE id = ?", (rule_id,))
    return {"id": rule_id, "deleted": True}


def group_meals_items(bills: list[dict]) -> list[dict]:
    """Presentation-level folding: only tx_type=expense and category_code=meal.

    Input (already sorted) is a list of bill dicts. Non-meal entries become
    {"item_type": "bill", "bill": bill}; meal entries fold by
    (biz_date, category_code, sub_tag) and stay at the position of first encounter.
    """
    entries: list[dict] = []
    groups: dict[tuple, dict] = {}
    for b in bills:
        if b.get("tx_type") == "expense" and b.get("category_code") == "meal":
            key = (b.get("biz_date"), b.get("sub_tag") or "")
            g = groups.get(key)
            if g is None:
                g = {
                    "item_type": "meal_group",
                    "group_key": f"meal:{b.get('biz_date')}:{b.get('sub_tag') or ''}",
                    "biz_date": b.get("biz_date"),
                    "category_code": "meal",
                    "sub_tag": b.get("sub_tag") or "",
                    "total_amount_cents": 0,
                    "count": 0,
                    "items": [],
                }
                groups[key] = g
                entries.append(g)
            g["total_amount_cents"] += int(b.get("amount_cents") or 0)
            g["count"] += 1
            g["items"].append(b)
        else:
            entries.append({"item_type": "bill", "bill": b})
    return entries
