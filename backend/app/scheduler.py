from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Optional

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from . import notifier, services
from .config import (
    TZ,
    biz_date_of,
    current_month,
    iso,
    month_days,
    next_month,
    now_dt,
    now_iso,
    parse_iso,
)
from .db import get_db
from .sync_service import run_sync

log = logging.getLogger("ledger.scheduler")
_scheduler: Optional[BackgroundScheduler] = None


def _due_datetime(month: str, day_of_month: int) -> datetime:
    last = month_days(month)
    day = last if day_of_month == -1 else min(day_of_month, last)
    y, m = int(month[:4]), int(month[5:7])
    return datetime(y, m, day, 4, 5, 0, tzinfo=TZ)


def _next_future(day_of_month: int, after_month: str, now: datetime) -> str:
    month = after_month
    target = _due_datetime(month, day_of_month)
    while target <= now:
        month = next_month(month)
        target = _due_datetime(month, day_of_month)
    return iso(target)


def run_due_recurring(conn, now: Optional[datetime] = None) -> list[dict]:
    """"Daily 04:05 recurring billing with missed-skip, anti-double-book and atomic claim."""
    now = now or now_dt()
    now_s = iso(now)
    rows = conn.execute(
        "SELECT * FROM recurring_rules WHERE is_active = 1 AND next_run_at <= ? ORDER BY id ASC", (now_s,)
    ).fetchall()
    results: list[dict] = []
    for rule in rows:
        rule_id = int(rule["id"])
        due_iso = rule["next_run_at"]
        due_dt = parse_iso(due_iso)
        due_date = due_dt.date().isoformat()
        due_month = due_date[:7]
        next_target = _next_future(int(rule["day_of_month"]), next_month(due_month), now)
        status: str = "booked"
        if (now - due_dt).total_seconds() > 86400:
            status = "skipped_missed"
        else:
            amount = int(rule["amount_cents"])
            tolerance = max(100, int(round(amount * 0.01)))
            d_from = (due_dt.date() - timedelta(days=1)).isoformat()
            d_to = (due_dt.date() + timedelta(days=1)).isoformat()
            dup = conn.execute(
                """
                SELECT id FROM bills
                WHERE deleted_at IS NULL AND tx_type = 'expense' AND category_code = ? AND direction = ?
                  AND biz_date BETWEEN ? AND ? AND ABS(amount_cents - ?) <= ?
                LIMIT 1
                """,
                (rule["category_code"], rule["direction"], d_from, d_to, amount, tolerance),
            ).fetchone()
            if dup is not None:
                status = "skipped_duplicate"
        # Claim the rule atomically; only the winner writes the bill.
        cur = conn.execute(
            """
            UPDATE recurring_rules SET next_run_at = ?, last_run_at = ?, last_run_status = ?, updated_at = ?
            WHERE id = ? AND next_run_at = ?
            """,
            (next_target, now_s, status, now_s, rule_id, due_iso),
        )
        if cur.rowcount == 0:
            continue
        entry = {"rule_id": rule_id, "status": status, "due_date": due_date, "next_run_at": next_target}
        if status == "booked":
            bill_fields = {
                "channel": "recurring",
                "source_type": "recurring",
                "direction": rule["direction"],
                "tx_type": rule["tx_type"],
                "amount_cents": int(rule["amount_cents"]),
                "currency": "CNY",
                "raw_payee": "",
                "raw_text": "",
                "category_code": rule["category_code"],
                "sub_tag": rule["sub_tag"],
                "biz_date": due_date,
                "pay_time": f"{due_date}T04:05:00+08:00",
                "account_from": None,
                "account_to": None,
                "note": rule["note"] if rule["note"] else rule["name"],
                "related_bill_id": None,
                "suggested_related_bill_id": None,
                "possible_duplicate_of": None,
                "rule_source": "recurring",
                "is_low_confidence": 0,
                "is_manual_locked": 0,
                "reviewed_at": None,
                "source_bill_id": None,
                "external_txn_id": None,
                "source_ref": None,
                "recurring_rule_id": rule_id,
                "deleted_at": None,
                "created_at": now_s,
                "updated_at": now_s,
            }
            bill_id = services.insert_bill(conn, bill_fields)
            entry["bill_id"] = bill_id
        results.append(entry)
    return results


def cleanup_raw_text(conn, now: Optional[datetime] = None) -> int:
    now = now or now_dt()
    keep_raw = services.get_setting(conn, "raw_text_keep_days", "90") or "90"
    try:
        days = int(keep_raw)
    except ValueError:
        days = 90
    if days <= 0:
        return 0
    cutoff = iso(now - timedelta(days=days))
    cur = conn.execute(
        "UPDATE bills SET raw_text = '', updated_at = ? WHERE raw_text <> '' AND created_at < ?",
        (iso(now), cutoff),
    )
    return int(cur.rowcount or 0)


def close_observation_modes(conn, now: Optional[datetime] = None) -> int:
    now = now or now_dt()
    cur_month = current_month(now)
    cur = conn.execute(
        "UPDATE budgets SET observation_mode = 0, updated_at = ? WHERE observation_mode = 1 AND month < ?",
        (iso(now), cur_month),
    )
    return int(cur.rowcount or 0)


# ---- job wrappers (own DB connection per tick) ----


def job_sync_scheduled() -> None:
    try:
        run_sync("scheduled")
    except Exception as exc:  # never kill scheduler
        log.error("scheduled sync job error: %s", type(exc).__name__)


def job_midnight() -> None:
    try:
        with get_db() as conn:
            cleanup_raw_text(conn)
            close_observation_modes(conn)
    except Exception as exc:
        log.error("midnight job error: %s", type(exc).__name__)


def job_recurring() -> None:
    try:
        with get_db() as conn:
            run_due_recurring(conn)
    except Exception as exc:
        log.error("recurring job error: %s", type(exc).__name__)


def job_alerts() -> None:
    try:
        with get_db() as conn:
            notifier.check_alerts(conn)
    except Exception as exc:
        log.error("alert job error: %s", type(exc).__name__)


def start_scheduler() -> Optional[BackgroundScheduler]:
    global _scheduler
    if _scheduler is not None:
        return _scheduler
    sched = BackgroundScheduler(timezone="Asia/Shanghai")
    sched.add_job(job_midnight, CronTrigger(hour=4, minute=0, timezone="Asia/Shanghai"), id="midnight", max_instances=1, coalesce=True)
    sched.add_job(job_recurring, CronTrigger(hour=4, minute=5, timezone="Asia/Shanghai"), id="recurring", max_instances=1, coalesce=True)
    sched.add_job(job_sync_scheduled, CronTrigger(hour=4, minute=10, timezone="Asia/Shanghai"), id="sync", max_instances=1, coalesce=True)
    sched.add_job(job_alerts, IntervalTrigger(hours=1), id="alerts", max_instances=1, coalesce=True)
    sched.start()
    _scheduler = sched
    log.info("scheduler started (Asia/Shanghai: 04:00 cleanup, 04:05 recurring, 04:10 sync, hourly alerts)")
    return sched


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
