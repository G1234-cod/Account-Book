from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

import pytest

from app.classifier import classify
from app.config import TZ, biz_date_of
from app.sanitizer import join_raw_text, sanitize_text


def _dt(day: int, hh: int, mm: int = 0, ss: int = 0, month: int = 12, year: int = 2026) -> datetime:
    return datetime(year, month, day, hh, mm, ss, tzinfo=TZ)


def test_biz_date_boundaries():
    assert biz_date_of(_dt(27, 3, 59, 59)) == "2026-12-26"
    assert biz_date_of(_dt(27, 4, 0, 0)) == "2026-12-27"
    assert biz_date_of(_dt(27, 0, 30)) == "2026-12-26"
    # cross month/year
    assert biz_date_of(_dt(1, 2, 0, 0, month=1, year=2027)) == "2026-12-31"
    assert biz_date_of(_dt(1, 4, 0, 0, month=1, year=2027)) == "2027-01-01"


def test_l0_conflicts_and_exclude(db_conn):
    # 罗森 咖啡: snack (priority 20 咖啡) beats shopping (priority 30 罗森)
    r = classify(db_conn, direction="out", amount_cents=1500, pay_time=_dt(27, 15, 0), raw_payee="罗森", raw_text="咖啡")
    assert (r["tx_type"], r["category_code"], r["rule_source"]) == ("expense", "snack", "keyword")
    # 超市 奶茶 -> snack
    r = classify(db_conn, direction="out", amount_cents=1500, pay_time=_dt(27, 15, 0), raw_payee="超市", raw_text="奶茶")
    assert r["category_code"] == "snack"
    # 美团外卖 奶茶: meal excludes 奶茶 -> snack rule
    r = classify(db_conn, direction="out", amount_cents=2500, pay_time=_dt(27, 12, 0), raw_payee="美团外卖", raw_text="奶茶")
    assert r["category_code"] == "snack"
    # 星巴克 咖啡豆: snack excluded; other L0 miss -> L2 miss (amount huge) -> L3 other
    r = classify(db_conn, direction="out", amount_cents=999900, pay_time=_dt(27, 12, 0), raw_payee="星巴克", raw_text="咖啡豆")
    assert (r["category_code"], r["rule_source"], r["is_low_confidence"]) == ("other", "default", 1)
    # meal exclude 咖啡 but snack 咖啡 hits (exclude of meal shouldn't block snack)
    r = classify(db_conn, direction="out", amount_cents=1500, pay_time=_dt(27, 8, 0), raw_payee="瑞幸咖啡", raw_text="")
    assert r["category_code"] == "snack"
    # meal L0 hit and sub_tag by time: 12:00 lunch
    r = classify(db_conn, direction="out", amount_cents=2500, pay_time=_dt(27, 12, 0), raw_payee="美团外卖", raw_text="黄焖鸡")
    assert (r["category_code"], r["sub_tag"], r["rule_source"]) == ("meal", "lunch", "keyword")
    # meal at 16:00 -> sub_tag ''
    r = classify(db_conn, direction="out", amount_cents=2500, pay_time=_dt(27, 16, 0), raw_payee="美团外卖", raw_text="黄焖鸡")
    assert (r["category_code"], r["sub_tag"]) == ("meal", "")


@pytest.mark.parametrize(
    "hh,mm,amount,cat,sub,source",
    [
        (3, 59, 500, "snack", "", "time_guess"),
        (4, 0, 100, "meal", "breakfast", "time_guess"),
        (5, 59, 2000, "meal", "breakfast", "time_guess"),
        (6, 0, 1000, "meal", "breakfast", "time_guess"),
        (9, 59, 2000, "meal", "breakfast", "time_guess"),
        (10, 0, 800, "meal", "lunch", "time_guess"),
        (14, 29, 4500, "meal", "lunch", "time_guess"),
        (14, 30, 500, "snack", "", "time_guess"),
        (16, 59, 3500, "snack", "", "time_guess"),
        (17, 0, 800, "meal", "dinner", "time_guess"),
        (21, 29, 5000, "meal", "dinner", "time_guess"),
        (21, 30, 3500, "snack", "", "time_guess"),
    ],
)
def test_l2_boundaries(db_conn, hh, mm, amount, cat, sub, source):
    r = classify(db_conn, direction="out", amount_cents=amount, pay_time=_dt(27, hh, mm), raw_payee="个人码", raw_text="")
    assert (r["tx_type"], r["category_code"], r["sub_tag"], r["rule_source"]) == ("expense", cat, sub, source)
    assert r["is_low_confidence"] == 0


def test_l2_amount_out_of_range_falls_l3(db_conn):
    for amount, hh, mm in [(99, 4, 0), (2001, 9, 59), (499, 14, 30), (4501, 14, 29), (5001, 17, 0), (3501, 21, 30)]:
        r = classify(db_conn, direction="out", amount_cents=amount, pay_time=_dt(27, hh, mm), raw_payee="个人码", raw_text="")
        assert (r["category_code"], r["rule_source"], r["is_low_confidence"]) == ("other", "default", 1)


def test_tx_type_rules(db_conn):
    r = classify(db_conn, direction="in", amount_cents=500, pay_time=_dt(27, 12, 0), raw_text="退款成功")
    assert (r["tx_type"], r["category_code"], r["sub_tag"], r["rule_source"]) == ("refund", "other", "", "keyword")
    r = classify(db_conn, direction="in", amount_cents=50000, pay_time=_dt(27, 12, 0), raw_text="12月工资")
    assert (r["tx_type"], r["category_code"]) == ("income", "other")
    r = classify(db_conn, direction="in", amount_cents=500, pay_time=_dt(27, 12, 0), raw_text="工资退款")
    # refund priority 5 before income 10
    assert r["tx_type"] == "refund"
    # direction filter: out + keyword 退款 does not hit refund rule -> default expense (L2/L3)
    r = classify(db_conn, direction="out", amount_cents=1500, pay_time=_dt(27, 12, 0), raw_text="退款")
    assert r["tx_type"] == "expense"
    r = classify(db_conn, direction="out", amount_cents=5000, pay_time=_dt(27, 12, 0), raw_text="借出")
    assert (r["tx_type"], r["category_code"]) == ("lend", "other")
    r = classify(db_conn, direction="out", amount_cents=5000, pay_time=_dt(27, 12, 0), raw_text="花呗还款")
    assert (r["tx_type"], r["category_code"]) == ("transfer", "other")
    r = classify(db_conn, direction="out", amount_cents=2500, pay_time=_dt(27, 12, 0), raw_text="同学代付 午饭")
    assert r["tx_type"] == "expense" and r["note"] == "同学代付"
    r = classify(db_conn, direction="out", amount_cents=5000, pay_time=_dt(27, 12, 0), raw_text="还款")
    assert r["tx_type"] == "transfer"


def test_default_branch_aa_candidates(db_conn):
    # no candidate incoming -> transfer placeholder low confidence
    r = classify(db_conn, direction="in", amount_cents=3000, pay_time=_dt(27, 12, 0), raw_text="张三")
    assert (r["tx_type"], r["category_code"], r["is_low_confidence"], r["rule_source"]) == (
        "transfer",
        "other",
        1,
        "default",
    )
    assert r["suggested_related_bill_id"] is None
    # add an earlier expense 2h before (12000), incoming 3000 -> split_in candidate
    now = "2026-12-27T10:00:00+08:00"
    db_conn.execute(
        """INSERT INTO bills(channel,source_type,direction,tx_type,amount_cents,raw_payee,category_code,biz_date,pay_time,
           rule_source,created_at,updated_at) VALUES ('wechat','sync','out','expense',12000,'饭店','meal','2026-12-27',?,'keyword',?,?)""",
        (now, now, now),
    )
    exp_id = db_conn.execute("SELECT id FROM bills").fetchone()[0]
    r = classify(db_conn, direction="in", amount_cents=3000, pay_time=_dt(27, 12, 0), raw_text="张三")
    assert (r["tx_type"], r["is_low_confidence"], r["suggested_related_bill_id"]) == ("split_in", 1, exp_id)
    # beyond 48h -> no candidate
    r = classify(db_conn, direction="in", amount_cents=3000, pay_time=_dt(29, 13, 0), raw_text="张三")
    assert (r["tx_type"], r["suggested_related_bill_id"]) == ("transfer", None)
    # candidate must have amount >= incoming
    r = classify(db_conn, direction="in", amount_cents=50000, pay_time=_dt(27, 12, 0), raw_text="张三")
    assert r["tx_type"] == "transfer"


def test_l1_payee_mapping(db_conn):
    now = "2026-12-27T00:00:00+08:00"
    db_conn.execute(
        """INSERT INTO payee_mappings(channel, raw_payee, alias, default_tx_type, default_category, sub_tag, priority, is_active, created_at, updated_at)
           VALUES ('', '老王烧烤', '', 'expense', 'social', '', 10, 1, ?, ?)""",
        (now, now),
    )
    db_conn.execute(
        """INSERT INTO payee_mappings(channel, raw_payee, alias, default_tx_type, default_category, sub_tag, priority, is_active, created_at, updated_at)
           VALUES ('wechat', '老王烧烤', '', 'expense', 'shopping', '', 10, 1, ?, ?)""",
        (now, now),
    )
    r = classify(db_conn, direction="out", amount_cents=5000, pay_time=_dt(27, 12, 0), raw_payee="老王烧烤", channel="wechat")
    assert (r["category_code"], r["rule_source"]) == ("shopping", "payee_map")
    r = classify(db_conn, direction="out", amount_cents=5000, pay_time=_dt(27, 12, 0), raw_payee="老王烧烤", channel="alipay")
    assert (r["category_code"], r["rule_source"]) == ("social", "payee_map")


def test_direction_constraint_table_check(db_conn):
    now = "2026-12-27T00:00:00+08:00"
    with pytest.raises(sqlite3.IntegrityError):
        db_conn.execute(
            """INSERT INTO bills(channel,source_type,direction,tx_type,amount_cents,raw_payee,category_code,biz_date,pay_time,rule_source,created_at,updated_at)
               VALUES ('wechat','sync','in','expense',100,'x','other','2026-12-27',?,'keyword',?,?)""",
            (now, now, now),
        )


def test_sanitizer_and_truncation():
    s = sanitize_text("消费 6222 0212 3456 7890 验证码 123456 完成")
    assert "6222 0212" not in s and "7890" in s
    assert "123456" not in s and "******" in s
    s2 = sanitize_text("卡号6222021234567890123,校验码：A1B2C3")
    assert "6222021234567890123" not in s2 and "0123" in s2 and "A1B2C3" not in s2
    long = join_raw_text(["x" * 5000])
    assert len(long) == 4096
    assert join_raw_text(["A", "", "B", None]) == "A | B"
