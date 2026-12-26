from __future__ import annotations

import json
import re
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Optional

from .config import TZ, biz_date_of, iso
from .sanitizer import join_raw_text

BACKUP_NAME_RE = re.compile(r"_(\d{13})\.pk$", re.IGNORECASE)

TYPE_MAP = {
    "Expend": ("out", "expense", False),
    "ExpendReimbursement": ("out", "expense", False),
    "ExpendLending": ("out", "lend", False),
    "ExpendRepayment": ("out", "transfer", False),
    "Transfer": ("out", "transfer", True),
    "Income": ("in", None, False),
    "IncomeRefund": ("in", "refund", False),
    "IncomeReimbursement": ("in", "split_in", False),
    "IncomeLending": ("in", "transfer", False),
    "IncomeRepayment": ("in", "repay", False),
}


class BackupError(Exception):
    pass


@dataclass
class ParseResult:
    index: dict
    rows: list[dict] = field(default_factory=list)
    total_rows: int = 0
    skipped_non_cny: int = 0
    skipped_other_book: int = 0
    skipped_invalid: int = 0
    skipped_pending: int = 0


def timestamp_from_filename(filename: str) -> Optional[str]:
    m = BACKUP_NAME_RE.search(filename or "")
    if not m:
        return None
    try:
        ms = int(m.group(1))
        from datetime import datetime

        return iso(datetime.fromtimestamp(ms / 1000.0, TZ))
    except Exception:
        return None


def _parse_currency(raw: Any) -> Optional[str]:
    """Return currency code, default CNY for empty. Handles plain string or JSON object."""
    if raw is None:
        return "CNY"
    s = str(raw).strip()
    if not s:
        return "CNY"
    if s.startswith("{"):
        try:
            data = json.loads(s)
            code = str(data.get("code") or "").strip().upper()
            return code or "CNY"
        except Exception:
            return None
    # e.g. "CNY" or JSON-ish string
    return s.upper()


def _map_channel(app: Any, channel: Any) -> str:
    text = f"{app or ''} {channel or ''}".lower()
    if any(k in text for k in ("wechat", "微信", "com.tencent.mm")):
        return "wechat"
    if any(k in text for k in ("alipay", "支付宝")):
        return "alipay"
    if any(k in text for k in ("sms", "银行", "银行短信")):
        return "bank_sms"
    return "other"


def _to_cents(money: Any) -> Optional[int]:
    if money is None or isinstance(money, bool):
        return None
    try:
        d = Decimal(str(money))
    except (InvalidOperation, ValueError):
        return None
    if not d.is_finite():
        return None
    cents = int((abs(d) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return cents


def _to_pay_time(raw: Any) -> Optional[str]:
    if raw is None or isinstance(raw, bool):
        return None
    try:
        if isinstance(raw, str):
            raw = raw.strip()
            if not raw:
                return None
            ms = float(raw)
        else:
            ms = float(raw)
        if ms < 946684800000 or ms > 4102444800000:  # 2000-01-01 .. 2100-01-01 (ms)
            return None
        from datetime import datetime

        return iso(datetime.fromtimestamp(ms / 1000.0, TZ))
    except Exception:
        return None


def _clean_opt(value: Any, max_len: int) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    return s[:max_len]


def parse_backup(file_path: str | Path, source_book_name: str = "默认账本") -> ParseResult:
    path = Path(file_path)
    if not zipfile.is_zipfile(path):
        raise BackupError("UNSUPPORTED_BACKUP: file is not a zip archive")
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            if "auto.index" not in names or "auto.db" not in names:
                raise BackupError("UNSUPPORTED_BACKUP: missing auto.index or auto.db")
            try:
                index = json.loads(zf.read("auto.index").decode("utf-8"))
            except Exception as exc:
                raise BackupError(f"UNSUPPORTED_BACKUP: invalid auto.index: {exc}")
            if not isinstance(index, dict) or index.get("version") != 202 or index.get("packageName") != "net.ankio.auto":
                raise BackupError("UNSUPPORTED_BACKUP: unsupported auto.index version or package")
            with tempfile.TemporaryDirectory(prefix="ledger_pk_") as tmp:
                db_file = Path(tmp) / "auto.db"
                with zf.open("auto.db") as src, open(db_file, "wb") as dst:
                    while True:
                        chunk = src.read(1024 * 256)
                        if not chunk:
                            break
                        dst.write(chunk)
                result = _parse_db(db_file, index, source_book_name)
                result.index = index
                return result
    except BackupError:
        raise
    except zipfile.BadZipFile as exc:
        raise BackupError(f"UNSUPPORTED_BACKUP: bad zip file: {exc}")


def _parse_db(db_file: Path, index: dict, source_book_name: str) -> ParseResult:
    result = ParseResult(index=index)
    try:
        conn = sqlite3.connect(f"file:{db_file.as_posix()}?mode=ro&immutable=1", uri=True)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error as exc:
        raise BackupError(f"UNSUPPORTED_BACKUP: cannot open auto.db: {exc}")
    try:
        try:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(BillInfoModel)").fetchall()}
        except sqlite3.Error as exc:
            raise BackupError(f"UNSUPPORTED_BACKUP: invalid auto.db: {exc}")
        if not cols:
            raise BackupError("UNSUPPORTED_BACKUP: BillInfoModel table not found")
        required = {"id", "type", "money", "time"}
        if not required.issubset(cols):
            missing = ", ".join(sorted(required - cols))
            raise BackupError(f"UNSUPPORTED_BACKUP: missing columns: {missing}")
        try:
            raw_rows = conn.execute("SELECT * FROM BillInfoModel ORDER BY id ASC").fetchall()
        except sqlite3.Error as exc:
            raise BackupError(f"UNSUPPORTED_BACKUP: query failed: {exc}")

        def get(row: sqlite3.Row, key: str, default: Any = None) -> Any:
            return row[key] if key in cols else default

        for row in raw_rows:
            result.total_rows += 1
            book = get(row, "bookName", "")
            book_s = str(book).strip() if book is not None else ""
            if book_s and book_s != source_book_name:
                result.skipped_other_book += 1
                continue
            currency = _parse_currency(get(row, "currency", None))
            if currency is None:
                result.skipped_invalid += 1
                continue
            if currency != "CNY":
                result.skipped_non_cny += 1
                continue
            state = get(row, "state", "")
            state_s = str(state).strip() if state is not None else ""
            if state_s == "Wait2Edit":
                result.skipped_pending += 1
                continue
            if state_s not in ("", "Synced", "Edited"):
                result.skipped_invalid += 1
                continue
            type_raw = get(row, "type", "")
            type_s = str(type_raw).strip() if type_raw is not None else ""
            mapping = TYPE_MAP.get(type_s)
            if mapping is None:
                result.skipped_invalid += 1
                continue
            direction, hint_tx, hint_low = mapping

            pay_time = _to_pay_time(get(row, "time", None))
            if pay_time is None:
                result.skipped_invalid += 1
                continue
            amount_cents = _to_cents(get(row, "money", None))
            if amount_cents is None or amount_cents <= 0:
                result.skipped_invalid += 1
                continue
            source_bill_id = get(row, "id", None)
            if source_bill_id is None or str(source_bill_id).strip() == "":
                result.skipped_invalid += 1
                continue
            shop_name = get(row, "shopName", "") or ""
            raw_payee = str(shop_name).strip()[:200]
            raw_text = join_raw_text(
                [get(row, "shopItem", ""), get(row, "remark", ""), get(row, "tags", "")]
            )
            channel = _map_channel(get(row, "app", ""), get(row, "channel", ""))
            from datetime import datetime

            pay_dt = datetime.fromisoformat(pay_time)
            result.rows.append(
                {
                    "source_bill_id": str(source_bill_id).strip(),
                    "channel": channel,
                    "direction": direction,
                    "hint_tx_type": hint_tx,
                    "hint_low_confidence": hint_low,
                    "amount_cents": amount_cents,
                    "currency": "CNY",
                    "raw_payee": raw_payee,
                    "raw_text": raw_text,
                    "pay_time": pay_time,
                    "biz_date": biz_date_of(pay_dt),
                    "account_from": _clean_opt(get(row, "accountNameFrom", None), 100),
                    "account_to": _clean_opt(get(row, "accountNameTo", None), 100),
                }
            )
        return result
    finally:
        conn.close()
