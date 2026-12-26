from __future__ import annotations

import hashlib
import sqlite3
import threading
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import classifier, services
from .backup_parser import BackupError, parse_backup, timestamp_from_filename
from .config import iso, now_dt, parse_iso
from .db import get_db
from .errors import bad_request, conflict
from .sync_webdav import WebDavClient, WebDavError

_sync_lock = threading.Lock()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 256), b""):
            h.update(chunk)
    return h.hexdigest()


def _upsert_sync_row(conn: sqlite3.Connection, row: dict, now_s: str) -> str:
    """Upsert one parsed backup row. Returns inserted|updated|skipped."""
    channel = row["channel"]
    source_bill_id = row["source_bill_id"]
    existing = conn.execute(
        "SELECT * FROM bills WHERE channel = ? AND source_bill_id = ?", (channel, source_bill_id)
    ).fetchone()
    pay_dt = parse_iso(row["pay_time"])
    if existing is not None:
        if existing["deleted_at"] is not None:
            return "skipped"
        old = dict(existing)
        source_fields = {
            "pay_time": row["pay_time"],
            "biz_date": row["biz_date"],
            "amount_cents": row["amount_cents"],
            "direction": row["direction"],
            "raw_payee": row["raw_payee"],
            "raw_text": row["raw_text"],
            "account_from": row["account_from"],
            "account_to": row["account_to"],
            "currency": row["currency"],
        }
        changed = False
        for k, v in source_fields.items():
            ov = old.get(k)
            if ov is None and v is None:
                continue
            if ov != v:
                changed = True
                break
        if not changed:
            return "skipped"
        update_cols = dict(source_fields)

        if not old["is_manual_locked"]:
            res = classifier.classify(
                conn,
                direction=row["direction"],
                amount_cents=row["amount_cents"],
                pay_time=pay_dt,
                raw_payee=row["raw_payee"],
                raw_text=row["raw_text"],
                channel=channel,
                source_hint=row.get("hint_tx_type"),
                hint_low_confidence=bool(row.get("hint_low_confidence")),
                exclude_bill_id=old["id"],
            )
            new_vals = {
                "tx_type": res["tx_type"],
                "category_code": res["category_code"],
                "sub_tag": res["sub_tag"],
                "rule_source": res["rule_source"],
                "is_low_confidence": int(res["is_low_confidence"]),
                "suggested_related_bill_id": res["suggested_related_bill_id"],
            }
            if new_vals != {k: old[k] for k in new_vals}:
                update_cols.update(new_vals)
                changed = True
            if res["tx_type"] not in ("split_in", "refund") and old["related_bill_id"] is not None:
                update_cols["related_bill_id"] = None
                changed = True

        if not changed:
            return "skipped"
        update_cols["updated_at"] = now_s
        set_sql = ", ".join(f"{k} = ?" for k in update_cols)
        conn.execute(f"UPDATE bills SET {set_sql} WHERE id = ?", list(update_cols.values()) + [old["id"]])
        services.add_event(
            conn,
            old["id"],
            "sync_update",
            "system",
            before={k: old[k] for k in update_cols if k != "updated_at"},
            after={k: update_cols[k] for k in update_cols if k != "updated_at"},
            now=now_s,
        )
        return "updated"

    # New row: external_txn_id idempotency (sync parsed rows have none; future-proof)
    external = row.get("external_txn_id")
    if external:
        dup = conn.execute("SELECT id FROM bills WHERE external_txn_id = ?", (external,)).fetchone()
        if dup is not None:
            return "skipped"

    res = classifier.classify(
        conn,
        direction=row["direction"],
        amount_cents=row["amount_cents"],
        pay_time=pay_dt,
        raw_payee=row["raw_payee"],
        raw_text=row["raw_text"],
        channel=channel,
        source_hint=row.get("hint_tx_type"),
        hint_low_confidence=bool(row.get("hint_low_confidence")),
    )
    dup_of = None
    if not external:
        dup_of = services.find_possible_duplicate(
            conn,
            channel,
            row["direction"],
            row["amount_cents"],
            row["pay_time"],
            services.dedup_window_seconds(conn),
        )
    fields = {
        "channel": channel,
        "source_type": "sync",
        "direction": row["direction"],
        "tx_type": res["tx_type"],
        "amount_cents": row["amount_cents"],
        "currency": "CNY",
        "raw_payee": row["raw_payee"],
        "raw_text": row["raw_text"],
        "category_code": res["category_code"],
        "sub_tag": res["sub_tag"],
        "biz_date": row["biz_date"],
        "pay_time": row["pay_time"],
        "account_from": row.get("account_from"),
        "account_to": row.get("account_to"),
        "note": res.get("note") or "",
        "related_bill_id": None,
        "suggested_related_bill_id": res["suggested_related_bill_id"],
        "possible_duplicate_of": dup_of,
        "rule_source": res["rule_source"],
        "is_low_confidence": int(res["is_low_confidence"]),
        "is_manual_locked": 0,
        "reviewed_at": None,
        "source_bill_id": source_bill_id,
        "external_txn_id": None,
        "source_ref": None,
        "recurring_rule_id": None,
        "deleted_at": None,
        "created_at": now_s,
        "updated_at": now_s,
    }
    services.insert_bill(conn, fields, event_type="sync_insert", actor="system")
    return "inserted"


def _get_webdav_config(conn: sqlite3.Connection) -> tuple[str, str, str, str]:
    url = services.get_setting(conn, "webdav_url", "") or ""
    username = services.get_setting(conn, "webdav_username", "") or ""
    password = services.get_setting(conn, "webdav_password", "") or ""
    remote = services.get_setting(conn, "remote_dir", "AutoAccounting") or "AutoAccounting"
    return url, username, password, remote


def run_sync(trigger_type: str, upload_path: Optional[str] = None, upload_filename: Optional[str] = None) -> dict:
    """Execute one sync run. Returns the response object; failure still returns status=failed."""
    if trigger_type not in ("scheduled", "manual", "upload"):
        raise bad_request("invalid trigger_type")
    if not _sync_lock.acquire(blocking=False):
        raise conflict("sync already running")
    started_dt = now_dt()
    started_s = iso(started_dt)
    finished_s = started_s
    filename: Optional[str] = None
    sha256: Optional[str] = None
    total_rows = inserted = updated = skipped = skipped_non_cny = skipped_other_book = skipped_invalid = 0
    status = "failed"
    error_message: Optional[str] = None
    run_id: Optional[int] = None
    local_tmp: Optional[Path] = None
    try:
        with get_db() as conn:
            cur = conn.execute(
                "INSERT INTO sync_runs(trigger_type, status, started_at) VALUES (?, 'failed', ?)",
                (trigger_type, started_s),
            )
            run_id = int(cur.lastrowid)
            try:
                if trigger_type == "upload":
                    if not upload_path or not upload_filename:
                        raise BackupError("UNSUPPORTED_BACKUP: missing upload file")
                    file_path = Path(upload_path)
                    filename = Path(upload_filename).name
                    if not file_path.exists():
                        raise BackupError("UNSUPPORTED_BACKUP: uploaded file not found")
                else:
                    url, username, password, remote = _get_webdav_config(conn)
                    if not url or not username or not password:
                        raise WebDavError("WEBDAV_NOT_CONFIGURED: missing webdav_url/username/password")
                    client = WebDavClient(url, username, password, remote)
                    filename, _download_url, content = client.latest_pk()
                    import tempfile

                    tmp = tempfile.NamedTemporaryFile(prefix="ledger_sync_", suffix=".pk", delete=False)
                    tmp.write(content)
                    tmp.close()
                    local_tmp = Path(tmp.name)
                    file_path = local_tmp

                sha256 = _sha256_file(file_path)
                source_book = services.get_setting(conn, "source_book_name", "默认账本") or "默认账本"
                parsed = parse_backup(file_path, source_book)
                total_rows = parsed.total_rows
                skipped_non_cny = parsed.skipped_non_cny
                skipped_other_book = parsed.skipped_other_book
                skipped_invalid = parsed.skipped_invalid
                skipped += parsed.skipped_pending
                finished_s_for_rows = iso(now_dt())
                for row in parsed.rows:
                    outcome = _upsert_sync_row(conn, row, finished_s_for_rows)
                    if outcome == "inserted":
                        inserted += 1
                    elif outcome == "updated":
                        updated += 1
                    else:
                        skipped += 1
                status = "partial" if skipped_invalid > 0 else "success"
            except (WebDavError, BackupError) as exc:
                status = "failed"
                error_message = str(exc)
            except Exception as exc:  # keep the run recorded
                status = "failed"
                error_message = f"SYNC_FAILED: {type(exc).__name__}: {exc}"

            finished_s = iso(now_dt())
            conn.execute(
                """
                UPDATE sync_runs SET status=?, backup_filename=?, backup_sha256=?, total_rows=?, inserted=?, updated=?,
                    skipped=?, skipped_non_cny=?, skipped_other_book=?, skipped_invalid=?, error_message=?, finished_at=?
                WHERE id=?
                """,
                (
                    status,
                    filename,
                    sha256,
                    total_rows,
                    inserted,
                    updated,
                    skipped,
                    skipped_non_cny,
                    skipped_other_book,
                    skipped_invalid,
                    error_message,
                    finished_s,
                    run_id,
                ),
            )
            state = conn.execute("SELECT * FROM sync_state WHERE id = 1").fetchone()
            prev_failures = int(state["consecutive_failures"]) if state else 0
            if status == "failed":
                failures = prev_failures + 1
                conn.execute(
                    """
                    UPDATE sync_state SET last_attempt_at=?, last_status='failed', last_error=?, consecutive_failures=?, updated_at=?
                    WHERE id=1
                    """,
                    (finished_s, error_message, failures, finished_s),
                )
            else:
                backup_at = timestamp_from_filename(filename or "") if filename else None
                conn.execute(
                    """
                    UPDATE sync_state SET last_attempt_at=?, last_status=?, last_error=NULL, consecutive_failures=0,
                        last_success_at=?, last_backup_filename=?, last_backup_at=?, last_backup_sha256=?, updated_at=?
                    WHERE id=1
                    """,
                    (finished_s, status, finished_s, filename, backup_at, sha256, finished_s),
                )
            return {
                "sync_run_id": run_id,
                "trigger_type": trigger_type,
                "status": status,
                "backup_filename": filename,
                "backup_sha256": sha256,
                "total_rows": total_rows,
                "inserted": inserted,
                "updated": updated,
                "skipped": skipped,
                "skipped_non_cny": skipped_non_cny,
                "skipped_other_book": skipped_other_book,
                "skipped_invalid": skipped_invalid,
                "error_message": error_message,
                "started_at": started_s,
                "finished_at": finished_s,
            }
    finally:
        if local_tmp is not None:
            try:
                local_tmp.unlink(missing_ok=True)
            except OSError:
                pass
        _sync_lock.release()


def _hours_between(later: datetime, earlier_iso: Optional[str]) -> Optional[float]:
    if not earlier_iso:
        return None
    try:
        earlier = parse_iso(earlier_iso)
        return round((later - earlier).total_seconds() / 3600.0, 2)
    except Exception:
        return None


def sync_status(conn: sqlite3.Connection, now: Optional[datetime] = None) -> dict:
    now = now or now_dt()
    state = conn.execute("SELECT * FROM sync_state WHERE id = 1").fetchone()
    try:
        alert_hours = int(services.get_setting(conn, "alert_threshold_hours", "40") or "40")
    except ValueError:
        alert_hours = 40
    try:
        stale_hours = int(services.get_setting(conn, "backup_stale_threshold_hours", "168") or "168")
    except ValueError:
        stale_hours = 168
    last_success_at = state["last_success_at"] if state else None
    last_backup_at = state["last_backup_at"] if state else None
    hours_since_success = _hours_between(now, last_success_at)
    backup_age = _hours_between(now, last_backup_at)
    backup_stale = backup_age is not None and backup_age > stale_hours
    reasons: list[str] = []
    if state is not None:
        if int(state["consecutive_failures"]) >= 2:
            reasons.append("sync_failed_consecutive")
        if hours_since_success is not None and hours_since_success > alert_hours:
            reasons.append("no_success_overdue")
        if backup_stale:
            reasons.append("backup_file_stale")
    return {
        "last_success_at": last_success_at,
        "last_attempt_at": state["last_attempt_at"] if state else None,
        "last_status": state["last_status"] if state else None,
        "last_error": state["last_error"] if state else None,
        "consecutive_failures": int(state["consecutive_failures"]) if state else 0,
        "last_backup_filename": state["last_backup_filename"] if state else None,
        "last_backup_at": last_backup_at,
        "last_backup_sha256": state["last_backup_sha256"] if state else None,
        "hours_since_last_success": hours_since_success,
        "backup_file_age_hours": backup_age,
        "backup_stale": bool(backup_stale),
        "alert_threshold_hours": alert_hours,
        "backup_stale_threshold_hours": stale_hours,
        "alert_active": bool(reasons),
        "alert_reasons": reasons,
    }
