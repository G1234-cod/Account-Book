from __future__ import annotations

from datetime import datetime

from app.config import TZ
from app.scheduler import cleanup_raw_text, close_observation_modes, run_due_recurring
from app.services import (
    get_budget,
    monthly_stats,
    put_budget,
    reclassify_month,
    stats_rules,
)
from tests.helpers import insert_bill

NOW = datetime(2026, 12, 27, 12, 0, 0, tzinfo=TZ)
DEC = "2026-12"
NOV = "2026-11"


def test_three_color_identity_and_attribution(db_conn):
    meal = insert_bill(db_conn, amount_cents=10000, category_code="meal", sub_tag="lunch", pay_time="2026-12-05T12:30:00+08:00")
    snack = insert_bill(db_conn, amount_cents=2300, category_code="snack", pay_time="2026-12-06T15:00:00+08:00")
    insert_bill(db_conn, amount_cents=20000, category_code="ai_infra", pay_time="2026-12-07T10:00:00+08:00")
    insert_bill(db_conn, amount_cents=30000, category_code="housing", pay_time="2026-12-08T10:00:00+08:00")
    # split_in linked to meal expense: reduces rigid meal
    insert_bill(db_conn, amount_cents=2000, tx_type="split_in", category_code="other", related_bill_id=meal, pay_time="2026-12-10T12:00:00+08:00")
    # refund linked to snack: reduces elastic snack
    insert_bill(db_conn, amount_cents=1000, tx_type="refund", category_code="other", related_bill_id=snack, pay_time="2026-12-11T12:00:00+08:00")
    # unattributed refund falls to own category (other, elastic)
    insert_bill(db_conn, amount_cents=500, tx_type="refund", category_code="other", pay_time="2026-12-12T12:00:00+08:00")
    # income separate
    insert_bill(db_conn, amount_cents=150000, tx_type="income", category_code="other", pay_time="2026-12-12T09:00:00+08:00")
    # transfer / lend / repay ignored
    insert_bill(db_conn, amount_cents=5000, tx_type="transfer", category_code="other", pay_time="2026-12-13T12:00:00+08:00")
    insert_bill(db_conn, amount_cents=3000, tx_type="lend", category_code="other", pay_time="2026-12-13T12:00:00+08:00")
    insert_bill(db_conn, amount_cents=1000, tx_type="repay", category_code="other", pay_time="2026-12-13T12:00:00+08:00")
    # soft-deleted ignored
    insert_bill(db_conn, amount_cents=9999, category_code="meal", pay_time="2026-12-14T12:00:00+08:00", deleted_at="2026-12-14T13:00:00+08:00")

    s = monthly_stats(db_conn, DEC, now=NOW)
    assert s["net_expense_cents"] == 58800
    assert s["income_cents"] == 150000
    assert s["by_cost_type"] == {"rigid": 38000, "elastic": 800, "invest": 20000}
    assert sum(s["by_cost_type"].values()) == s["net_expense_cents"]
    by_cat = {c["category_code"]: c for c in s["by_category"]}
    assert by_cat["meal"]["net_expense_cents"] == 8000 and by_cat["meal"]["count"] == 2
    assert by_cat["snack"]["net_expense_cents"] == 1300 and by_cat["snack"]["count"] == 2
    assert by_cat["housing"]["net_expense_cents"] == 30000
    assert by_cat["other"]["net_expense_cents"] == -500
    assert sum(c["net_expense_cents"] for c in s["by_category"]) == s["net_expense_cents"]
    assert s["small_freq_summary"] == {"threshold_cents": 3000, "count": 1, "cents": 2300}


def test_cross_month_refund_attribution(db_conn):
    nov_expense = insert_bill(db_conn, amount_cents=5000, category_code="meal", pay_time="2026-11-20T12:00:00+08:00")
    insert_bill(
        db_conn,
        amount_cents=2000,
        tx_type="refund",
        category_code="other",
        related_bill_id=nov_expense,
        pay_time="2026-12-02T12:00:00+08:00",
    )
    dec = monthly_stats(db_conn, DEC, now=NOW)
    nov = monthly_stats(db_conn, NOV, now=NOW)
    assert dec["net_expense_cents"] == -2000
    assert dec["by_cost_type"]["rigid"] == -2000
    assert nov["net_expense_cents"] == 5000
    assert nov["by_cost_type"]["rigid"] == 5000


def test_today_spent_and_biz_date(db_conn):
    insert_bill(db_conn, amount_cents=5000, category_code="snack", pay_time="2026-12-27T12:00:00+08:00")
    # 02:00 next calendar day belongs to 2026-12-27 by (pay_time - 4h)
    insert_bill(db_conn, amount_cents=1000, category_code="snack", pay_time="2026-12-28T02:00:00+08:00")
    # 04:00 next calendar day belongs to 2026-12-28
    insert_bill(db_conn, amount_cents=7000, category_code="snack", pay_time="2026-12-28T04:00:00+08:00")
    s = monthly_stats(db_conn, DEC, now=NOW)
    assert s["today"] == {"biz_date": "2026-12-27", "spent_cents": 6000}
    s_nov = monthly_stats(db_conn, NOV, now=NOW)
    assert s_nov["today"] == {"biz_date": "2026-12-27", "spent_cents": 6000}
    assert s_nov["budget_status"]["remaining_days"] == 0
    assert s_nov["budget_status"]["today_safety_line_cents"] is None
    assert s_nov["budget_status"]["today_spent_cents"] is None
    assert s_nov["budget_status"]["scheduled_elastic_pending_cents"] is None


def test_no_budget_status(db_conn):
    insert_bill(db_conn, amount_cents=5000, category_code="snack", pay_time="2026-12-27T12:00:00+08:00")
    s = monthly_stats(db_conn, DEC, now=NOW)
    bs = s["budget_status"]
    assert bs["has_budget"] is False
    assert bs["warning_level"] == "normal"
    assert bs["remaining_days"] == 0
    assert bs["today_safety_line_cents"] is None
    assert bs["total_elastic_limit_cents"] is None
    assert bs["observation_mode"] is False
    assert bs["today_spent_cents"] is None


def test_budget_safety_line_pending_and_warning(db_conn):
    # First PUT without observation_mode -> observation_mode defaults to true
    first = put_budget(db_conn, DEC, {"total_elastic_limit_cents": 120000})
    assert first["observation_mode"] is True
    second = put_budget(db_conn, DEC, {"observation_mode": False})
    assert second["observation_mode"] is False and second["total_elastic_limit_cents"] == 120000

    insert_bill(db_conn, amount_cents=85000, category_code="snack", pay_time="2026-12-10T12:00:00+08:00")
    # active recurring elastic pending within (today, month end]
    now_s = "2026-12-27T10:00:00+08:00"
    db_conn.execute(
        """INSERT INTO recurring_rules(name,amount_cents,direction,tx_type,category_code,sub_tag,day_of_month,next_run_at,is_active,note,created_at,updated_at)
           VALUES ('零食订阅',3000,'out','expense','snack','',30,'2026-12-30T04:05:00+08:00',1,'',?,?)""",
        (now_s, now_s),
    )
    # excluded: inactive / non-elastic / next month / non-expense
    db_conn.execute(
        """INSERT INTO recurring_rules(name,amount_cents,direction,tx_type,category_code,sub_tag,day_of_month,next_run_at,is_active,note,created_at,updated_at)
           VALUES ('房租',30000,'out','expense','housing','',30,'2026-12-30T04:05:00+08:00',1,'',?,?)""",
        (now_s, now_s),
    )
    db_conn.execute(
        """INSERT INTO recurring_rules(name,amount_cents,direction,tx_type,category_code,sub_tag,day_of_month,next_run_at,is_active,note,created_at,updated_at)
           VALUES ('下月',5000,'out','expense','snack','',30,'2027-01-30T04:05:00+08:00',1,'',?,?)""",
        (now_s, now_s),
    )
    db_conn.execute(
        """INSERT INTO recurring_rules(name,amount_cents,direction,tx_type,category_code,sub_tag,day_of_month,next_run_at,is_active,note,created_at,updated_at)
           VALUES ('停用',5000,'out','expense','snack','',30,'2026-12-30T04:05:00+08:00',0,'',?,?)""",
        (now_s, now_s),
    )

    s = monthly_stats(db_conn, DEC, now=NOW)
    bs = s["budget_status"]
    assert bs["has_budget"] is True
    assert bs["elastic_net_expense_cents"] == 85000
    assert bs["scheduled_elastic_pending_cents"] == 3000
    assert bs["remaining_elastic_cents"] == 32000
    assert bs["remaining_days"] == 5
    assert bs["today_safety_line_cents"] == 6400
    assert bs["over_budget"] is False
    assert bs["warning_level"] == "normal"

    # near_limit: remaining <= 20% of 120000
    insert_bill(db_conn, amount_cents=20000, category_code="snack", pay_time="2026-12-12T12:00:00+08:00")
    bs = monthly_stats(db_conn, DEC, now=NOW)["budget_status"]
    assert bs["remaining_elastic_cents"] == 12000
    assert bs["warning_level"] == "near_limit"
    assert bs["today_safety_line_cents"] == 2400

    # over budget
    insert_bill(db_conn, amount_cents=20000, category_code="snack", pay_time="2026-12-13T12:00:00+08:00")
    bs = monthly_stats(db_conn, DEC, now=NOW)["budget_status"]
    assert bs["over_budget"] is True
    assert bs["warning_level"] == "over_budget"
    assert bs["remaining_elastic_cents"] == 0
    assert bs["today_safety_line_cents"] == 0

    # observation mode suppresses safety line and warnings
    put_budget(db_conn, DEC, {"observation_mode": True})
    bs = monthly_stats(db_conn, DEC, now=NOW)["budget_status"]
    assert bs["observation_mode"] is True
    assert bs["today_safety_line_cents"] is None
    assert bs["warning_level"] == "normal"
    assert bs["today_spent_cents"] == 0


def test_budget_inherit_and_observation_close(db_conn):
    put_budget(db_conn, DEC, {"total_elastic_limit_cents": 100000, "observation_mode": True})
    jan = get_budget(db_conn, "2027-01")
    assert jan["has_budget"] is True
    assert jan["total_elastic_limit_cents"] == 100000
    assert jan["observation_mode"] is False
    # close previous month obs at 2027-01-01 04:00, current month row remains
    put_budget(db_conn, "2027-02", {"observation_mode": True})
    n = close_observation_modes(db_conn, datetime(2027, 1, 1, 4, 0, tzinfo=TZ))
    assert n >= 1
    row_dec = db_conn.execute("SELECT observation_mode FROM budgets WHERE month=?", (DEC,)).fetchone()
    row_jan = db_conn.execute("SELECT observation_mode FROM budgets WHERE month=?", ("2027-01",)).fetchone()
    assert row_dec["observation_mode"] == 0
    assert row_jan["observation_mode"] == 0  # new month rows are always 0


def test_put_budget_validation_and_empty(db_conn):
    import pytest

    from app.errors import ApiError

    with pytest.raises(ApiError) as e:
        put_budget(db_conn, DEC, {"total_elastic_limit_cents": -1})
    assert e.value.status_code == 400 and e.value.message == "total_elastic_limit_cents must be >= 0"
    with pytest.raises(ApiError):
        put_budget(db_conn, "2026-13", {"total_elastic_limit_cents": 1})
    b = get_budget(db_conn, DEC)
    assert b["has_budget"] is False and b["total_elastic_limit_cents"] is None


def test_stats_rules_counts(db_conn):
    insert_bill(db_conn, amount_cents=1000, category_code="snack", rule_source="keyword", reviewed_at=None)
    insert_bill(db_conn, amount_cents=1000, category_code="snack", rule_source="time_guess", reviewed_at=None)
    insert_bill(db_conn, amount_cents=1000, category_code="other", rule_source="default", is_low_confidence=1, reviewed_at=None)
    insert_bill(db_conn, amount_cents=1000, category_code="snack", rule_source="keyword", is_low_confidence=1, reviewed_at=None)
    insert_bill(db_conn, amount_cents=1000, category_code="snack", rule_source="time_guess", reviewed_at="2026-12-20T12:00:00+08:00")
    insert_bill(db_conn, amount_cents=5000, tx_type="income", category_code="other", rule_source="keyword")
    insert_bill(db_conn, amount_cents=1000, category_code="snack", rule_source="keyword", deleted_at="2026-12-20T12:00:00+08:00")
    r = stats_rules(db_conn, DEC)
    assert r["total_bills"] == 6
    assert r["low_confidence_count"] == 2
    assert r["unreviewed_count"] == 3
    assert set(r["by_rule_source"].keys()) == {"keyword", "payee_map", "time_guess", "default", "manual", "recurring", "import"}
    assert r["by_rule_source"]["keyword"] == 3
    assert r["by_tx_type"]["income"] == 1
    assert sum(r["by_rule_source"].values()) == 6


def test_reclassify_dry_run_and_apply(db_conn):
    bill_id = insert_bill(
        db_conn,
        amount_cents=1500,
        category_code="meal",
        sub_tag="",
        pay_time="2026-12-27T15:00:00+08:00",
        raw_payee="瑞幸咖啡",
        raw_text="生椰拿铁",
        rule_source="keyword",
    )
    locked = insert_bill(db_conn, amount_cents=1500, category_code="meal", raw_payee="瑞幸咖啡", is_manual_locked=1)
    # recurring bill is excluded
    rec_id = insert_bill(
        db_conn, amount_cents=1500, category_code="meal", source_type="recurring", rule_source="recurring", raw_payee="瑞幸咖啡"
    )
    dry = reclassify_month(db_conn, DEC, dry_run=True)
    assert dry["scanned"] == 3
    assert dry["skipped_locked"] == 1 and dry["skipped_recurring"] == 1
    assert dry["changed"] == 1 and dry["applied"] is False and dry["dry_run"] is True
    item = dry["diff"][0]
    assert item["bill_id"] == bill_id
    assert item["before"]["category_code"] == "meal" and item["after"]["category_code"] == "snack"
    assert item["after"]["rule_source"] == "keyword"
    # unchanged in DB after dry run
    assert db_conn.execute("SELECT category_code FROM bills WHERE id=?", (bill_id,)).fetchone()[0] == "meal"
    applied = reclassify_month(db_conn, DEC, dry_run=False)
    assert applied["applied"] is True and applied["changed"] == 1
    row = db_conn.execute("SELECT category_code, rule_source, sub_tag FROM bills WHERE id=?", (bill_id,)).fetchone()
    assert (row["category_code"], row["rule_source"], row["sub_tag"]) == ("snack", "keyword", "")
    locked_row = db_conn.execute("SELECT category_code FROM bills WHERE id=?", (locked,)).fetchone()
    assert locked_row["category_code"] == "meal"
    rec_row = db_conn.execute("SELECT category_code FROM bills WHERE id=?", (rec_id,)).fetchone()
    assert rec_row["category_code"] == "meal"
    ev = db_conn.execute("SELECT COUNT(*) FROM bill_events WHERE bill_id=? AND event_type='reclassify'", (bill_id,)).fetchone()[0]
    assert ev == 1


def test_cleanup_raw_text(db_conn):
    old = insert_bill(db_conn, amount_cents=100, category_code="other", pay_time="2026-09-01T12:00:00+08:00", raw_text="旧原文", created_at="2026-09-01T12:00:00+08:00")
    recent = insert_bill(db_conn, amount_cents=100, category_code="other", raw_text="新原文", created_at="2026-12-01T12:00:00+08:00")
    n = cleanup_raw_text(db_conn, datetime(2026, 12, 27, 4, 0, tzinfo=TZ))
    assert n == 1
    assert db_conn.execute("SELECT raw_text FROM bills WHERE id=?", (old,)).fetchone()[0] == ""
    assert db_conn.execute("SELECT raw_text FROM bills WHERE id=?", (recent,)).fetchone()[0] == "新原文"


def test_recurring_job(db_conn):
    base = "2026-12-01T00:00:00+08:00"
    cur = db_conn.execute(
        """INSERT INTO recurring_rules(name,amount_cents,direction,tx_type,category_code,sub_tag,day_of_month,next_run_at,is_active,note,created_at,updated_at)
           VALUES ('云服务器',5900,'out','expense','ai_infra','',15,'2026-12-15T04:05:00+08:00',1,'阿里云',?,?)""",
        (base, base),
    )
    rule_id = cur.lastrowid
    res = run_due_recurring(db_conn, datetime(2026, 12, 15, 4, 6, tzinfo=TZ))
    assert len(res) == 1 and res[0]["status"] == "booked"
    bill = db_conn.execute("SELECT * FROM bills WHERE recurring_rule_id=?", (rule_id,)).fetchone()
    assert bill["channel"] == "recurring" and bill["source_type"] == "recurring" and bill["rule_source"] == "recurring"
    assert bill["biz_date"] == "2026-12-15" and bill["pay_time"] == "2026-12-15T04:05:00+08:00"
    assert bill["category_code"] == "ai_infra" and bill["note"] == "阿里云"
    rule = db_conn.execute("SELECT * FROM recurring_rules WHERE id=?", (rule_id,)).fetchone()
    assert rule["last_run_status"] == "booked" and rule["next_run_at"] == "2027-01-15T04:05:00+08:00"
    # second run same time / later same month: no duplicate because next_run_at advanced
    assert run_due_recurring(db_conn, datetime(2026, 12, 16, 4, 6, tzinfo=TZ)) == []
    assert db_conn.execute("SELECT COUNT(*) FROM bills WHERE recurring_rule_id=?", (rule_id,)).fetchone()[0] == 1


def test_recurring_duplicate_missed_and_month_end(db_conn):
    base = "2026-12-01T00:00:00+08:00"
    # duplicate: existing expense same category/amount within due_date±1
    insert_bill(db_conn, amount_cents=5900, category_code="ai_infra", pay_time="2026-12-14T10:00:00+08:00")
    r1 = db_conn.execute(
        """INSERT INTO recurring_rules(name,amount_cents,direction,tx_type,category_code,sub_tag,day_of_month,next_run_at,is_active,note,created_at,updated_at)
           VALUES ('云服务器',5900,'out','expense','ai_infra','',15,'2026-12-15T04:05:00+08:00',1,'',?,?)""",
        (base, base),
    ).lastrowid
    # missed: due more than 24h ago
    r2 = db_conn.execute(
        """INSERT INTO recurring_rules(name,amount_cents,direction,tx_type,category_code,sub_tag,day_of_month,next_run_at,is_active,note,created_at,updated_at)
           VALUES ('错过',1000,'out','expense','snack','',10,'2026-12-10T04:05:00+08:00',1,'',?,?)""",
        (base, base),
    ).lastrowid
    # month-end day -1: Dec 31 due, run at 2026-12-31 04:06
    r3 = db_conn.execute(
        """INSERT INTO recurring_rules(name,amount_cents,direction,tx_type,category_code,sub_tag,day_of_month,next_run_at,is_active,note,created_at,updated_at)
           VALUES ('月末',2000,'out','expense','housing','',-1,'2026-12-31T04:05:00+08:00',1,'',?,?)""",
        (base, base),
    ).lastrowid
    # day 31 in a 30-day month (2027-04) -> 2027-04-30
    r4 = db_conn.execute(
        """INSERT INTO recurring_rules(name,amount_cents,direction,tx_type,category_code,sub_tag,day_of_month,next_run_at,is_active,note,created_at,updated_at)
           VALUES ('31号',1500,'out','expense','transport','',31,'2027-04-30T04:05:00+08:00',1,'',?,?)""",
        (base, base),
    ).lastrowid

    res1 = run_due_recurring(db_conn, datetime(2026, 12, 15, 4, 6, tzinfo=TZ))
    by1 = {x["rule_id"]: x for x in res1}
    assert by1[r1]["status"] == "skipped_duplicate"
    assert by1[r2]["status"] == "skipped_missed" and by1[r2]["next_run_at"] > "2026-12-15T04:06:00+08:00"
    assert r3 not in by1 and r4 not in by1
    # skipped_duplicate did not create a bill
    assert db_conn.execute("SELECT COUNT(*) FROM bills WHERE recurring_rule_id=?", (r1,)).fetchone()[0] == 0
    # missed rule did not create a bill
    assert db_conn.execute("SELECT COUNT(*) FROM bills WHERE recurring_rule_id=?", (r2,)).fetchone()[0] == 0

    res2 = run_due_recurring(db_conn, datetime(2026, 12, 31, 4, 6, tzinfo=TZ))
    by2 = {x["rule_id"]: x for x in res2}
    assert by2[r3]["status"] == "booked"
    bill = db_conn.execute("SELECT * FROM bills WHERE recurring_rule_id=?", (r3,)).fetchone()
    assert bill["biz_date"] == "2026-12-31" and bill["pay_time"] == "2026-12-31T04:05:00+08:00"
    # r4 was also due? its next is 2027-04-30, not yet
    assert r4 not in by2
    res3 = run_due_recurring(db_conn, datetime(2027, 4, 30, 4, 6, tzinfo=TZ))
    by3 = {x["rule_id"]: x for x in res3}
    assert by3[r4]["status"] == "booked"
    bill4 = db_conn.execute("SELECT * FROM bills WHERE recurring_rule_id=?", (r4,)).fetchone()
    assert bill4["biz_date"] == "2027-04-30"
