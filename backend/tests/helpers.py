from __future__ import annotations

from typing import Any, Optional

from app.config import TX_DIRECTION, biz_date_of, iso, parse_iso

DEFAULT_NOW = "2026-12-27T12:00:00+08:00"


def insert_bill(
    conn,
    *,
    amount_cents: int,
    category_code: str = "other",
    tx_type: str = "expense",
    direction: Optional[str] = None,
    pay_time: str = "2026-12-27T12:00:00+08:00",
    channel: str = "wechat",
    source_type: str = "sync",
    rule_source: str = "keyword",
    is_low_confidence: int = 0,
    is_manual_locked: int = 0,
    reviewed_at: Optional[str] = None,
    related_bill_id: Optional[int] = None,
    sub_tag: str = "",
    raw_payee: str = "测试商户",
    raw_text: str = "",
    note: str = "",
    deleted_at: Optional[str] = None,
    created_at: Optional[str] = None,
    biz_date: Optional[str] = None,
    source_bill_id: Optional[str] = None,
    external_txn_id: Optional[str] = None,
    source_ref: Optional[str] = None,
) -> int:
    if direction is None:
        direction = TX_DIRECTION[tx_type][0]
    if biz_date is None:
        biz_date = biz_date_of(parse_iso(pay_time))
    ts = created_at or DEFAULT_NOW
    cur = conn.execute(
        """
        INSERT INTO bills(channel, source_type, direction, tx_type, amount_cents, currency, raw_payee, raw_text,
            category_code, sub_tag, biz_date, pay_time, account_from, account_to, note, related_bill_id,
            suggested_related_bill_id, possible_duplicate_of, rule_source, is_low_confidence, is_manual_locked,
            reviewed_at, source_bill_id, external_txn_id, source_ref, recurring_rule_id, deleted_at, created_at, updated_at)
        VALUES (?,?,?,?,?,'CNY',?,?,?,?,?,?,NULL,NULL,?,?,NULL,NULL,?,?,?,?,?,?,?,NULL,?,?,?)
        """,
        (
            channel,
            source_type,
            direction,
            tx_type,
            amount_cents,
            raw_payee,
            raw_text,
            category_code,
            sub_tag,
            biz_date,
            pay_time,
            note,
            related_bill_id,
            rule_source,
            is_low_confidence,
            is_manual_locked,
            reviewed_at,
            source_bill_id,
            external_txn_id,
            source_ref,
            deleted_at,
            ts,
            ts,
        ),
    )
    return int(cur.lastrowid)
