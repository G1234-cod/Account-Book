from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from typing import Optional

from .config import TX_DIRECTION, parse_iso
from .rules_loader import get_rules


def _text(raw_payee: str, raw_text: str) -> str:
    return f"{raw_payee or ''} {raw_text or ''}".strip()


def _lower(s: str) -> str:
    return s.lower()


def _meal_sub_tag(pay_time: datetime, rules: dict) -> str:
    hhmm = pay_time.strftime("%H:%M")
    for w in rules.get("meal_sub_tag_windows", []):
        s, e = w["start"], w["end"]
        if s <= e:
            if s <= hhmm <= e:
                return w["sub_tag"]
        else:
            if hhmm >= s or hhmm <= e:
                return w["sub_tag"]
    return ""


def _find_aa_candidate(
    conn: sqlite3.Connection,
    amount_cents: int,
    pay_time: datetime,
    window_hours: int,
    exclude_bill_id: Optional[int] = None,
) -> Optional[int]:
    """Nearby prior expense bill: amount >= incoming amount, within window hours."""
    if amount_cents <= 0:
        return None
    start = (pay_time - timedelta(hours=window_hours)).isoformat(timespec="seconds")
    end = pay_time.isoformat(timespec="seconds")
    sql = """
        SELECT id FROM bills
        WHERE deleted_at IS NULL AND tx_type = 'expense' AND direction = 'out'
          AND amount_cents >= ? AND pay_time >= ? AND pay_time <= ?
    """
    params: list = [amount_cents, start, end]
    if exclude_bill_id is not None:
        sql += " AND id <> ?"
        params.append(exclude_bill_id)
    sql += " ORDER BY ABS(amount_cents - ?) ASC, ABS(julianday(pay_time) - julianday(?)) ASC, id DESC LIMIT 1"
    params.extend([amount_cents, end])
    row = conn.execute(sql, params).fetchone()
    return int(row["id"]) if row else None


def _match_l0(rules: dict, text_lower: str) -> Optional[dict]:
    candidates: list[tuple[int, int, int, dict]] = []
    for idx, rule in enumerate(rules.get("l0_rules", [])):
        excludes = rule.get("exclude") or []
        if any(_lower(x) in text_lower for x in excludes if x):
            continue
        hits = [kw for kw in rule.get("keywords", []) if _lower(kw) in text_lower]
        if not hits:
            continue
        longest = max(len(k) for k in hits)
        candidates.append((int(rule["priority"]), -longest, idx, rule))
    if not candidates:
        return None
    candidates.sort(key=lambda x: (x[0], x[1], x[2]))
    return candidates[0][3]


def _match_l1(
    conn: sqlite3.Connection, channel: str, raw_payee: str, text_lower: str
) -> Optional[sqlite3.Row]:
    rows = conn.execute(
        """
        SELECT pm.*, c.is_active AS cat_active
        FROM payee_mappings pm JOIN categories c ON c.code = pm.default_category
        WHERE pm.is_active = 1 AND (pm.channel = ? OR pm.channel = '')
        ORDER BY CASE WHEN pm.channel = ? THEN 0 ELSE 1 END, pm.priority ASC, pm.id ASC
        """,
        (channel or "", channel or ""),
    ).fetchall()
    payee_l = _lower((raw_payee or "").strip())
    for m in rows:
        if not m["cat_active"]:
            continue
        keys = [str(m["raw_payee"]).strip(), str(m["alias"]).strip()]
        for key in keys:
            if key and (_lower(key) in payee_l or _lower(key) in text_lower):
                return m
    return None


def _match_l2(rules: dict, pay_time: datetime, amount_cents: int) -> Optional[dict]:
    hhmm = pay_time.strftime("%H:%M")
    for w in rules.get("l2_windows", []):
        s, e = w["start"], w["end"]
        in_time = (s <= hhmm <= e) if s <= e else (hhmm >= s or hhmm <= e)
        if in_time and w["amount_min_cents"] <= amount_cents <= w["amount_max_cents"]:
            return w
    return None


def classify(
    conn: sqlite3.Connection,
    *,
    direction: str,
    amount_cents: int,
    pay_time: datetime,
    raw_payee: str = "",
    raw_text: str = "",
    channel: str = "",
    source_hint: Optional[str] = None,
    hint_low_confidence: bool = False,
    exclude_bill_id: Optional[int] = None,
    rules: Optional[dict] = None,
) -> dict:
    """Return tx_type/category_code/sub_tag/rule_source/is_low_confidence/suggested_related_bill_id (+note).

    Order follows PRD §4.3: tx_type_rules -> source hint / default branch -> L0 -> L1 -> L2 -> L3.
    """
    rules = rules or get_rules()
    text = _text(raw_payee, raw_text)
    text_lower = _lower(text)
    tx_hit = False
    tx_type: Optional[str] = None
    rule_note: Optional[str] = None

    # Step 2: tx_type_rules (priority asc, id asc as tie-break)
    tx_rules = sorted(rules.get("tx_type_rules", []), key=lambda r: (int(r["priority"]), str(r["id"])))
    for r in tx_rules:
        if r.get("direction") not in ("any", direction):
            continue
        if any(_lower(k) in text_lower for k in r.get("keywords", [])):
            tx_type = r["tx_type"]
            rule_note = r.get("note")
            tx_hit = True
            break

    # Step 3: no tx_type_rule hit
    if tx_type is None:
        if source_hint:
            tx_type = source_hint
        elif direction == "out":
            tx_type = "expense"
        else:
            # incoming with no rule: AA candidate within window or transfer placeholder
            try:
                aa_hours = int(conn.execute("SELECT value FROM settings WHERE key='aa_link_window_hours'").fetchone()[0])
            except Exception:
                aa_hours = 48
            cand = _find_aa_candidate(conn, amount_cents, pay_time, aa_hours, exclude_bill_id)
            if cand is not None:
                return {
                    "tx_type": "split_in",
                    "category_code": "other",
                    "sub_tag": "",
                    "rule_source": "default",
                    "is_low_confidence": 1,
                    "suggested_related_bill_id": cand,
                    "note": "",
                }
            return {
                "tx_type": "transfer",
                "category_code": "other",
                "sub_tag": "",
                "rule_source": "default",
                "is_low_confidence": 1,
                "suggested_related_bill_id": None,
                "note": "",
            }

    # Validate direction x tx_type (safety; rules are direction-filtered)
    if direction not in TX_DIRECTION.get(tx_type, ()):
        # fall back to default branch semantics
        if direction == "out":
            tx_type = "expense"
        else:
            tx_type = "transfer"

    if tx_type != "expense":
        low = 1 if (source_hint == "transfer" and hint_low_confidence and tx_type == "transfer") else 0
        return {
            "tx_type": tx_type,
            "category_code": "other",
            "sub_tag": "",
            "rule_source": "keyword" if tx_hit else "default",
            "is_low_confidence": low,
            "suggested_related_bill_id": None,
            "note": rule_note or "",
        }

    # Step 4: classification for expense
    l0 = _match_l0(rules, text_lower)
    if l0 is not None:
        cat = l0["category"]
        sub = _meal_sub_tag(pay_time, rules) if cat == "meal" else ""
        return {
            "tx_type": "expense",
            "category_code": cat,
            "sub_tag": sub,
            "rule_source": "keyword",
            "is_low_confidence": 0,
            "suggested_related_bill_id": None,
            "note": rule_note or "",
        }

    l1 = _match_l1(conn, channel, raw_payee, text_lower)
    if l1 is not None:
        cat = l1["default_category"]
        sub = l1["sub_tag"] if cat == "meal" else ""
        return {
            "tx_type": "expense",
            "category_code": cat,
            "sub_tag": sub,
            "rule_source": "payee_map",
            "is_low_confidence": 0,
            "suggested_related_bill_id": None,
            "note": rule_note or "",
        }

    l2 = _match_l2(rules, pay_time, amount_cents)
    if l2 is not None:
        return {
            "tx_type": "expense",
            "category_code": l2["category"],
            "sub_tag": l2.get("sub_tag", "") if l2["category"] == "meal" else "",
            "rule_source": "time_guess",
            "is_low_confidence": 0,
            "suggested_related_bill_id": None,
            "note": rule_note or "",
        }

    l3 = rules.get("l3_default", {"category": "other", "sub_tag": "", "is_low_confidence": True})
    return {
        "tx_type": "expense",
        "category_code": l3.get("category", "other"),
        "sub_tag": l3.get("sub_tag", "") if l3.get("category") == "meal" else "",
        "rule_source": "default",
        "is_low_confidence": 1 if l3.get("is_low_confidence", True) else 0,
        "suggested_related_bill_id": None,
        "note": rule_note or "",
    }


def classify_manual_fields(
    conn: sqlite3.Connection, direction: str, tx_type: str, category_code: str, sub_tag: str
) -> None:
    """Raise ValueError with message when manual category constraints are violated."""
    if tx_type not in TX_DIRECTION:
        raise ValueError("invalid tx_type")
    if direction not in TX_DIRECTION[tx_type]:
        raise ValueError("direction is not allowed for tx_type")
    if tx_type != "expense":
        if category_code != "other" or (sub_tag or "") != "":
            raise ValueError("category_code must be 'other' when tx_type != 'expense'")
        return
    row = conn.execute("SELECT is_active FROM categories WHERE code = ?", (category_code,)).fetchone()
    if not row or not row["is_active"]:
        raise ValueError("category_code must be an active category")
    if sub_tag not in ("", "breakfast", "lunch", "dinner"):
        raise ValueError("invalid sub_tag")
    if category_code != "meal" and sub_tag != "":
        raise ValueError("sub_tag is only allowed for meal category")
