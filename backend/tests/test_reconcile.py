from __future__ import annotations

from app.csv_reconcile import reconcile_csv
from app.db import get_db
from tests.helpers import insert_bill

WECHAT_CSV = (
    "微信支付账单明细,,,,,,,,,\n"
    "导出时间：2026-12-27 12:00:00,,,,,,,,,\n"
    "----------------------,,,,,,,,,\n"
    "交易时间,交易类型,交易对方,商品,收/支,金额(元),支付方式,当前状态,交易单号,备注\n"
    "2026-12-01 12:00:00,商户消费,沙县小吃,拌面套餐,支出,¥18.00,零钱,支付成功,1001,\n"
    "2026-12-02 09:00:00,商户消费,瑞幸咖啡,拿铁,支出,25.00,零钱,支付成功,1002,\n"
    "2026-12-03 10:00:00,转账,张三,转账,不计收支,100.00,零钱,已收钱,1003,\n"
    "2026-12-04 10:00:00,商户消费,便利店,矿泉水,支出,5.00,零钱,支付成功,1004,\n"
    "共4笔,,,,,,,,,\n"
).encode("utf-8-sig")

ALIPAY_CSV = (
    "支付宝交易记录明细查询\n"
    "账号:[demo@example.com]\n"
    "----------------------------------------------------\n"
    "交易号,交易创建时间,付款时间,交易对方,商品名称,金额（元）,收/支,交易状态,收/付款方式,备注\n"
    "2026120100001,2026-12-01 00:30:00,2026-12-01 00:30:00,某店,商品A,\"￥1,234.50\",支出,交易成功,余额宝,\n"
    "2026120100002,2026-12-02 12:00:00,2026-12-02 12:00:00,某公司,报销,100.00,收入,交易成功,余额,\n"
    "----------------------------------------------------\n"
    "共2笔\n"
).encode("gbk")


def test_reconcile_wechat_diff_and_repeat(db_conn):
    insert_bill(db_conn, amount_cents=1800, category_code="meal", raw_payee="沙县小吃", pay_time="2026-12-01T12:00:00+08:00")
    insert_bill(db_conn, amount_cents=2500, category_code="snack", raw_payee="瑞幸咖啡", pay_time="2026-12-02T09:00:00+08:00")
    insert_bill(db_conn, amount_cents=9900, category_code="other", raw_payee="多记商户", pay_time="2026-12-04T10:00:00+08:00")
    # manual channel is outside the comparison scope
    insert_bill(db_conn, amount_cents=10000, category_code="other", channel="manual", source_type="manual", pay_time="2026-12-03T10:00:00+08:00")
    # transfer tx_type is outside the comparison scope
    insert_bill(db_conn, amount_cents=5000, tx_type="transfer", category_code="other", raw_payee="转账", pay_time="2026-12-03T11:00:00+08:00")

    r = reconcile_csv(db_conn, WECHAT_CSV, "微信支付账单.csv", "a" * 64, "auto")
    assert r["channel"] == "wechat"
    assert r["date_from"] == "2026-12-01" and r["date_to"] == "2026-12-04"
    assert (r["csv_rows"], r["ignored_rows"], r["db_rows"], r["matched_rows"]) == (4, 1, 3, 2)
    assert r["missing_count"] == 1 and r["extra_count"] == 1
    m = r["missing"][0]
    assert m["row_no"] == 4 and m["biz_date"] == "2026-12-04" and m["amount_cents"] == 500
    assert m["direction"] == "out" and m["raw_payee"] == "便利店" and m["suggested_channel"] == "wechat"
    assert m["source_ref"].startswith("csv:") and len(m["source_ref"]) == 68
    assert m["raw_text"] == "矿泉水 | 商户消费 | 支付成功"
    e = r["extra_in_db"][0]
    assert e["amount_cents"] == 9900 and e["raw_payee"] == "多记商户" and e["channel"] == "wechat"
    # repeated upload is independent and deterministic
    r2 = reconcile_csv(db_conn, WECHAT_CSV, "微信支付账单.csv", "a" * 64, "wechat")
    assert r2["reconcile_id"] != r["reconcile_id"]
    assert r2["missing"][0]["source_ref"] == m["source_ref"]
    assert db_conn.execute("SELECT COUNT(*) FROM reconcile_runs").fetchone()[0] == 2


def test_reconcile_alipay_gbk_and_biz_date(db_conn):
    r = reconcile_csv(db_conn, ALIPAY_CSV, "alipay.csv", "b" * 64, "auto")
    assert r["channel"] == "alipay"
    assert r["date_from"] == "2026-11-30" and r["date_to"] == "2026-12-02"
    assert r["csv_rows"] == 2 and r["ignored_rows"] == 0 and r["db_rows"] == 0
    assert r["missing_count"] == 2 and r["extra_count"] == 0 and r["matched_rows"] == 0
    by_amt = {x["amount_cents"]: x for x in r["missing"]}
    assert set(by_amt) == {123450, 10000}
    assert by_amt[123450]["biz_date"] == "2026-11-30"
    assert by_amt[123450]["direction"] == "out"
    assert by_amt[10000]["direction"] == "in"
    assert by_amt[10000]["biz_date"] == "2026-12-02"
    assert by_amt[123450]["row_no"] == 1 and by_amt[10000]["row_no"] == 2
    # deterministic source_ref across repeated calls
    r2 = reconcile_csv(db_conn, ALIPAY_CSV, "alipay.csv", "b" * 64, "alipay")
    assert [x["source_ref"] for x in r["missing"]] == [x["source_ref"] for x in r2["missing"]]


def test_batch_import_idempotency_and_errors(db_conn):
    import pytest

    from app.csv_reconcile import batch_import
    from app.errors import ApiError

    insert_bill(db_conn, amount_cents=1800, category_code="meal", raw_payee="沙县小吃", pay_time="2026-12-01T12:00:00+08:00")
    insert_bill(db_conn, amount_cents=2500, category_code="snack", raw_payee="瑞幸咖啡", pay_time="2026-12-02T09:00:00+08:00")
    r = reconcile_csv(db_conn, WECHAT_CSV, "wechat.csv", "c" * 64, "auto")
    assert r["missing_count"] == 1
    ref = r["missing"][0]["source_ref"]
    first = batch_import(db_conn, {"reconcile_id": r["reconcile_id"], "source_refs": [ref, ref]})
    assert first["requested"] == 2 and first["inserted"] == 1 and first["skipped_duplicates"] == 1
    b = first["bills"][0]
    assert b["source_type"] == "csv_diff" and b["rule_source"] == "import" and b["channel"] == "wechat"
    assert b["category_code"] == "shopping" and b["tx_type"] == "expense"
    assert b["source_ref"] == ref and b["raw_text"] == "矿泉水 | 商户消费 | 支付成功"
    assert b["is_manual_locked"] is False and b["reviewed_at"] is None
    ev = db_conn.execute("SELECT COUNT(*) FROM bill_events WHERE bill_id=? AND event_type='csv_import'", (b["id"],)).fetchone()[0]
    assert ev == 1
    # repeat import -> skipped duplicate
    again = batch_import(db_conn, {"reconcile_id": r["reconcile_id"], "source_refs": [ref]})
    assert again["inserted"] == 0 and again["skipped_duplicates"] == 1 and again["bills"] == []

    with pytest.raises(ApiError) as e:
        batch_import(db_conn, {"reconcile_id": r["reconcile_id"], "source_refs": ["csv:nope"]})
    assert e.value.status_code == 400 and e.value.message == "source_ref not found in reconcile run"
    with pytest.raises(ApiError) as e:
        batch_import(db_conn, {"reconcile_id": 9999, "source_refs": [ref]})
    assert e.value.status_code == 404


def test_reconcile_invalid_inputs(db_conn):
    import pytest

    from app.errors import ApiError

    with pytest.raises(ApiError) as e:
        reconcile_csv(db_conn, b"hello\nworld\n", "x.csv", "d" * 64, "auto")
    assert e.value.status_code == 400
    with pytest.raises(ApiError) as e:
        reconcile_csv(db_conn, b"", "x.csv", "d" * 64, "auto")
    assert e.value.status_code == 400
    with pytest.raises(ApiError) as e:
        reconcile_csv(db_conn, WECHAT_CSV, "x.csv", "d" * 64, "invalid")
    assert e.value.status_code == 400


def test_reconcile_and_import_via_api(client):
    resp = client.post("/api/v1/reconcile/csv", files={"file": ("微信支付账单.csv", WECHAT_CSV, "text/csv")}, data={"channel": "auto"})
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["channel"] == "wechat" and data["missing_count"] == 3
    ref = data["missing"][0]["source_ref"]
    rid = data["reconcile_id"]
    imp = client.post("/api/v1/bills/batch_import", json={"reconcile_id": rid, "source_refs": [ref]})
    assert imp.status_code == 200, imp.text
    assert imp.json()["inserted"] == 1
    imp2 = client.post("/api/v1/bills/batch_import", json={"reconcile_id": rid, "source_refs": [ref]})
    assert imp2.json()["skipped_duplicates"] == 1
    bad = client.post("/api/v1/bills/batch_import", json={"reconcile_id": rid, "source_refs": ["csv:none"]})
    assert bad.status_code == 400 and bad.json()["message"] == "source_ref not found in reconcile run"
    # API response contract complete fields
    for key in ("reconcile_id", "channel", "filename", "file_sha256", "date_from", "date_to", "csv_rows", "ignored_rows",
                "db_rows", "matched_rows", "missing_count", "extra_count", "missing", "extra_in_db"):
        assert key in data
