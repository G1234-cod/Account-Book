from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sqlite3
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Optional

from . import classifier, services
from .config import TZ, biz_date_of, iso, now_iso, parse_iso
from .errors import bad_request, not_found
from .sanitizer import join_raw_text


def _norm(text: Any) -> str:
    s = str(text or "").replace("\ufeff", "")
    s = s.replace("（", "(").replace("）", ")").replace("　", "")
    s = re.sub(r"[\s\t]", "", s)
    return s


def _decode(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    for enc in ("utf-8", "gb18030", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    raise bad_request("CSV encoding not supported")


def _parse_time(text: str) -> Optional[datetime]:
    s = str(text or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=TZ)
        except ValueError:
            continue
    try:
        return parse_iso(s)
    except Exception:
        return None


def _find_col(norm_headers: list[str], aliases: list[str]) -> Optional[int]:
    for alias in aliases:
        a = _norm(alias)
        if a in norm_headers:
            return norm_headers.index(a)
    # loose match on base alias without "(元)"
    for alias in aliases:
        a = _norm(alias)
        for idx, h in enumerate(norm_headers):
            if h and (h == a or h.startswith(a)):
                return idx
    return None


def _parse_csv_rows(text: str, explicit_channel: str) -> dict:
    reader = list(csv.reader(io.StringIO(text)))
    header_idx = None
    cols: dict[str, Optional[int]] = {}
    channel = explicit_channel if explicit_channel in ("wechat", "alipay") else None
    norm_headers: list[str] = []
    for i, row in enumerate(reader[:60]):
        if not row:
            continue
        nh = [_norm(c) for c in row]
        c_pay = _find_col(nh, ["交易时间", "付款时间", "交易创建时间"])
        c_payee = _find_col(nh, ["交易对方"])
        c_amt = _find_col(nh, ["金额(元)", "交易金额", "金额"])
        c_dir = _find_col(nh, ["收/支", "收支"])
        if None not in (c_pay, c_payee, c_amt, c_dir):
            header_idx = i
            norm_headers = nh
            c_ext = _find_col(nh, ["交易单号", "交易号", "交易订单号"])
            c_acc = _find_col(nh, ["支付方式", "收/付款方式"])
            cols = {
                "pay_time": c_pay,
                "payee": c_payee,
                "amount": c_amt,
                "direction": c_dir,
                "external": c_ext,
                "account_from": c_acc,
                "pay_time_alt": None,
            }
            # Alipay: 付款时间 may be empty; fall back to 交易创建时间
            alt = _find_col(nh, ["交易创建时间"])
            if alt is not None and alt != c_pay:
                cols["pay_time_alt"] = alt
            # raw_text columns
            for key, aliases in (
                ("goods", ["商品", "商品名称"]),
                ("type", ["交易类型", "类型"]),
                ("status", ["当前状态", "交易状态"]),
                ("remark", ["备注"]),
            ):
                cols[key] = _find_col(nh, aliases)
            if channel is None:
                if _find_col(nh, ["交易单号"]) is not None or _find_col(nh, ["当前状态"]) is not None:
                    channel = "wechat"
                elif _find_col(nh, ["交易号"]) is not None or _find_col(nh, ["交易状态"]) is not None:
                    channel = "alipay"
                else:
                    channel = "other"
            break
    if header_idx is None:
        raise bad_request("CSV header not found")
    if channel not in ("wechat", "alipay", "other"):
        channel = "other"

    data_rows = reader[header_idx + 1 :]
    parsed: list[dict] = []
    csv_rows = 0
    ignored_rows = 0
    invalid_rows = 0
    row_no = 0
    occ: dict[tuple, int] = {}

    def cell(row: list[str], idx: Optional[int]) -> str:
        if idx is None or idx >= len(row):
            return ""
        return str(row[idx]).strip()

    for row in data_rows:
        if not row or all(not str(c).strip() for c in row):
            continue
        joined = " ".join(str(c) for c in row)
        first = str(row[0]).strip()
        if first.startswith(("---", "—", "===")):
            continue
        if first.startswith(("共", "合计", "总计", "收入合计", "支出合计", "导出")) or ("合计" in joined and len(row) < 4):
            break
        direction_raw = _norm(cell(row, cols["direction"]))
        if direction_raw == "支出":
            direction = "out"
        elif direction_raw == "收入":
            direction = "in"
        elif direction_raw == "不计收支":
            row_no += 1
            csv_rows += 1
            ignored_rows += 1
            continue
        else:
            invalid_rows += 1
            continue
        row_no += 1
        raw_time = cell(row, cols["pay_time"])
        if not raw_time and cols.get("pay_time_alt") is not None:
            raw_time = cell(row, cols["pay_time_alt"])
        pay_dt = _parse_time(raw_time)
        if pay_dt is None:
            invalid_rows += 1
            continue
        amount_raw = cell(row, cols["amount"])
        try:
            amount_cents = services.yuan_to_cents(amount_raw)
        except (ValueError, InvalidOperation):
            invalid_rows += 1
            continue
        if amount_cents <= 0:
            invalid_rows += 1
            continue
        csv_rows += 1
        biz_date = biz_date_of(pay_dt)
        raw_payee = cell(row, cols["payee"])[:200]
        raw_text = join_raw_text(
            [cell(row, cols.get(k)) for k in ("goods", "type", "status", "remark")]
        )
        external = cell(row, cols["external"]) or None
        account_from = cell(row, cols["account_from"]) or None
        normalized_payee = re.sub(r"\s+", "", raw_payee).lower()
        key = (channel, biz_date, amount_cents, direction, normalized_payee, external or "")
        occ[key] = occ.get(key, 0) + 1
        occurrence_index = occ[key]
        raw_ref = f"{channel}|{biz_date}|{amount_cents}|{direction}|{normalized_payee}|{external or ''}|{occurrence_index}"
        source_ref = "csv:" + hashlib.sha256(raw_ref.encode("utf-8")).hexdigest()
        parsed.append(
            {
                "source_ref": source_ref,
                "row_no": row_no,
                "pay_time": iso(pay_dt),
                "biz_date": biz_date,
                "amount_cents": amount_cents,
                "direction": direction,
                "raw_payee": raw_payee,
                "raw_text": raw_text,
                "external_txn_id": external,
                "account_from": account_from,
                "suggested_channel": channel if channel != "other" else "other",
            }
        )
    return {
        "channel": channel,
        "rows": parsed,
        "csv_rows": csv_rows,
        "ignored_rows": ignored_rows,
        "invalid_rows": invalid_rows,
    }


def reconcile_csv(
    conn: sqlite3.Connection, raw: bytes, filename: str, file_sha256: str, channel_param: str = "auto"
) -> dict:
    if channel_param not in ("auto", "wechat", "alipay"):
        raise bad_request("channel must be auto, wechat or alipay")
    text = _decode(raw)
    parsed = _parse_csv_rows(text, channel_param)
    rows = parsed["rows"]
    if not rows:
        raise bad_request("no valid transaction rows found in CSV")
    channel = parsed["channel"]
    date_from = min(r["biz_date"] for r in rows)
    date_to = max(r["biz_date"] for r in rows)

    db_rows = conn.execute(
        """
        SELECT id, biz_date, amount_cents, direction, channel, raw_payee, note
        FROM bills
        WHERE deleted_at IS NULL AND channel IN (?, 'csv')
          AND tx_type IN ('expense', 'split_in', 'refund', 'income')
          AND biz_date BETWEEN ? AND ?
        ORDER BY id ASC
        """,
        (channel, date_from, date_to),
    ).fetchall()

    csv_groups: dict[tuple, list[dict]] = {}
    for r in rows:
        key = (r["biz_date"], r["amount_cents"], r["direction"])
        csv_groups.setdefault(key, []).append(r)
    db_groups: dict[tuple, list[sqlite3.Row]] = {}
    for r in db_rows:
        key = (r["biz_date"], int(r["amount_cents"]), r["direction"])
        db_groups.setdefault(key, []).append(r)

    missing: list[dict] = []
    extra_in_db: list[dict] = []
    matched_rows = 0
    for key in sorted(set(csv_groups) | set(db_groups)):
        c_list = csv_groups.get(key, [])
        d_list = db_groups.get(key, [])
        m = min(len(c_list), len(d_list))
        matched_rows += m
        if len(c_list) > len(d_list):
            shortage = len(c_list) - len(d_list)
            for item in c_list[:shortage]:
                missing.append(
                    {
                        "source_ref": item["source_ref"],
                        "row_no": item["row_no"],
                        "pay_time": item["pay_time"],
                        "biz_date": item["biz_date"],
                        "amount_cents": item["amount_cents"],
                        "direction": item["direction"],
                        "raw_payee": item["raw_payee"],
                        "raw_text": item["raw_text"],
                        "suggested_channel": item["suggested_channel"],
                    }
                )
        elif len(d_list) > len(c_list):
            for d in d_list[len(c_list) :]:
                extra_in_db.append(
                    {
                        "bill_id": int(d["id"]),
                        "biz_date": d["biz_date"],
                        "amount_cents": int(d["amount_cents"]),
                        "direction": d["direction"],
                        "channel": d["channel"],
                        "raw_payee": d["raw_payee"],
                        "note": d["note"],
                    }
                )
    # deterministic ordering of missing by CSV appearance
    missing.sort(key=lambda x: x["row_no"])
    now_s = now_iso()
    cur = conn.execute(
        """
        INSERT INTO reconcile_runs(channel, filename, file_sha256, date_from, date_to, csv_rows, ignored_rows,
            db_rows, matched_rows, missing_count, extra_count, missing_payload_json, created_at)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            channel,
            filename,
            file_sha256,
            date_from,
            date_to,
            parsed["csv_rows"],
            parsed["ignored_rows"],
            len(db_rows),
            matched_rows,
            len(missing),
            len(extra_in_db),
            json.dumps(missing, ensure_ascii=False),
            now_s,
        ),
    )
    reconcile_id = int(cur.lastrowid)
    return {
        "reconcile_id": reconcile_id,
        "channel": channel,
        "filename": filename,
        "file_sha256": file_sha256,
        "date_from": date_from,
        "date_to": date_to,
        "csv_rows": parsed["csv_rows"],
        "ignored_rows": parsed["ignored_rows"],
        "db_rows": len(db_rows),
        "matched_rows": matched_rows,
        "missing_count": len(missing),
        "extra_count": len(extra_in_db),
        "missing": missing,
        "extra_in_db": extra_in_db,
    }


def batch_import(conn: sqlite3.Connection, payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise bad_request("invalid request body")
    extra = set(payload.keys()) - {"reconcile_id", "source_refs"}
    if extra:
        raise bad_request(f"unsupported fields: {', '.join(sorted(extra))}")
    reconcile_id = payload.get("reconcile_id")
    refs = payload.get("source_refs")
    if isinstance(reconcile_id, bool) or not isinstance(reconcile_id, int) or reconcile_id <= 0:
        raise bad_request("reconcile_id must be a positive integer")
    if not isinstance(refs, list) or not refs or not all(isinstance(r, str) and r for r in refs):
        raise bad_request("source_refs must be a non-empty list of strings")
    run = conn.execute("SELECT * FROM reconcile_runs WHERE id = ?", (reconcile_id,)).fetchone()
    if run is None:
        raise not_found(f"reconcile run {reconcile_id} not found")
    try:
        rows = json.loads(run["missing_payload_json"] or "[]")
    except Exception:
        rows = []
    by_ref = {r["source_ref"]: r for r in rows if isinstance(r, dict) and r.get("source_ref")}
    for ref in refs:
        if ref not in by_ref:
            raise bad_request("source_ref not found in reconcile run")

    inserted_ids: list[int] = []
    skipped = 0
    now_s = now_iso()
    for ref in refs:
        exists = conn.execute("SELECT id FROM bills WHERE source_ref = ?", (ref,)).fetchone()
        if exists is not None:
            skipped += 1
            continue
        r = by_ref[ref]
        pay_dt = parse_iso(r["pay_time"])
        channel = r.get("suggested_channel") or run["channel"]
        if channel not in ("wechat", "alipay", "bank_sms", "manual", "recurring", "csv", "other"):
            channel = "other"
        res = classifier.classify(
            conn,
            direction=r["direction"],
            amount_cents=int(r["amount_cents"]),
            pay_time=pay_dt,
            raw_payee=r.get("raw_payee", ""),
            raw_text=r.get("raw_text", ""),
            channel=channel,
        )
        fields = {
            "channel": channel,
            "source_type": "csv_diff",
            "direction": r["direction"],
            "tx_type": res["tx_type"],
            "amount_cents": int(r["amount_cents"]),
            "currency": "CNY",
            "raw_payee": r.get("raw_payee", ""),
            "raw_text": r.get("raw_text", ""),
            "category_code": res["category_code"],
            "sub_tag": res["sub_tag"],
            "biz_date": r["biz_date"],
            "pay_time": r["pay_time"],
            "account_from": None,
            "account_to": None,
            "note": "",
            "related_bill_id": None,
            "suggested_related_bill_id": res["suggested_related_bill_id"],
            "possible_duplicate_of": None,
            "rule_source": "import",
            "is_low_confidence": int(res["is_low_confidence"]),
            "is_manual_locked": 0,
            "reviewed_at": None,
            "source_bill_id": None,
            "external_txn_id": None,
            "source_ref": ref,
            "recurring_rule_id": None,
            "deleted_at": None,
            "created_at": now_s,
            "updated_at": now_s,
        }
        bill_id = services.insert_bill(conn, fields, event_type="csv_import", actor="user")
        inserted_ids.append(bill_id)

    bills = [services.bill_dict(services.get_bill_row(conn, i)) for i in inserted_ids]
    return {
        "reconcile_id": reconcile_id,
        "requested": len(refs),
        "inserted": len(inserted_ids),
        "skipped_duplicates": skipped,
        "bills": bills,
    }
