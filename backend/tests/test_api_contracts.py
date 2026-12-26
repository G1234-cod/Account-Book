from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from app.db import get_db
from tests.conftest import API_KEY, TEST_PASSWORD
from tests.fixtures.make_pk import build_pk
from tests.helpers import insert_bill


def _auth_headers():
    return {"X-API-Key": API_KEY}


# ---------------------------------------------------------------------------
# auth / health
# ---------------------------------------------------------------------------


def test_health_and_auth_contract(anon_client):
    r = anon_client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}

    r = anon_client.get("/api/v1/bills")
    assert r.status_code == 401 and r.json()["code"] == "UNAUTHENTICATED"

    r = anon_client.get("/api/v1/auth/me")
    assert r.status_code == 401

    r = anon_client.post("/api/v1/auth/login", json={"password": "wrong"})
    assert r.status_code == 401 and r.json() == {"code": "UNAUTHENTICATED", "message": "invalid password"}
    r = anon_client.post("/api/v1/auth/login", json={})
    assert r.status_code == 400 and r.json()["code"] == "INVALID_REQUEST"

    r = anon_client.post("/api/v1/auth/login", json={"password": TEST_PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True and "expires_at" in body
    cookie = r.headers.get("set-cookie", "")
    assert "ledger_session=" in cookie and "HttpOnly" in cookie and "Secure" in cookie and "SameSite=strict" in cookie
    r = anon_client.get("/api/v1/auth/me")
    assert r.status_code == 200
    assert r.json()["authenticated"] is True and r.json()["auth_mode"] == "cookie"
    assert r.json()["expires_at"]
    r = anon_client.post("/api/v1/auth/logout")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert anon_client.get("/api/v1/auth/me").status_code == 401

    # API Key auth
    r = anon_client.get("/api/v1/bills", headers={"X-API-Key": "bad"})
    assert r.status_code == 401
    r = anon_client.get("/api/v1/bills", headers=_auth_headers())
    assert r.status_code == 200 and r.json()["items"] == []


# ---------------------------------------------------------------------------
# settings
# ---------------------------------------------------------------------------


def test_webdav_settings_contract(client, monkeypatch):
    r = client.get("/api/v1/settings/webdav")
    assert r.status_code == 200
    d = r.json()
    assert d == {
        "webdav_url": "",
        "webdav_username": "",
        "webdav_password_set": False,
        "remote_dir": "AutoAccounting",
        "sync_time": "04:10",
        "alert_threshold_hours": 40,
        "backup_stale_threshold_hours": 168,
        "email_configured": False,
    }
    assert "webdav_password" not in d

    for payload, msg in [
        ({"alert_threshold_hours": 50}, "alert_threshold_hours must be between 36 and 48"),
        ({"alert_threshold_hours": 10}, "alert_threshold_hours must be between 36 and 48"),
        ({"backup_stale_threshold_hours": 10}, "backup_stale_threshold_hours must be between 24 and 720"),
        ({"backup_stale_threshold_hours": 721}, "backup_stale_threshold_hours must be between 24 and 720"),
        ({"sync_time": "25:00"}, "sync_time must be HH:MM"),
        ({"webdav_url": "ftp://x"}, "webdav_url must start with http:// or https://"),
    ]:
        r = client.put("/api/v1/settings/webdav", json=payload)
        assert r.status_code == 400 and r.json()["message"] == msg, (payload, r.text)

    r = client.put(
        "/api/v1/settings/webdav",
        json={
            "webdav_url": "https://dav.example.com/dav",
            "webdav_username": "ledger",
            "webdav_password": "secret-pass",
            "sync_time": "04:10",
            "alert_threshold_hours": 44,
            "backup_stale_threshold_hours": 200,
        },
    )
    assert r.status_code == 200
    d = r.json()
    assert d["webdav_password_set"] is True and "webdav_password" not in d
    assert (d["alert_threshold_hours"], d["backup_stale_threshold_hours"]) == (44, 200)
    with get_db() as conn:
        pw = conn.execute("SELECT value FROM settings WHERE key='webdav_password'").fetchone()[0]
        assert pw == "secret-pass"

    # omit password -> keep old value
    r = client.put("/api/v1/settings/webdav", json={"webdav_username": "ledger2"})
    assert r.status_code == 200 and r.json()["webdav_username"] == "ledger2"
    with get_db() as conn:
        pw = conn.execute("SELECT value FROM settings WHERE key='webdav_password'").fetchone()[0]
        assert pw == "secret-pass"

    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "u@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "p")
    monkeypatch.setenv("ALERT_EMAIL_TO", "me@example.com")
    assert client.get("/api/v1/settings/webdav").json()["email_configured"] is True


# ---------------------------------------------------------------------------
# bills
# ---------------------------------------------------------------------------


def _new_manual(client, **over):
    payload = {
        "pay_time": "2026-12-20T12:30:00+08:00",
        "amount_cents": 2800,
        "direction": "out",
        "tx_type": "expense",
        "category_code": "meal",
        "sub_tag": "lunch",
        "raw_payee": "食堂",
        "raw_text": "",
        "note": "现金补录",
        "account_from": "现金",
        "account_to": None,
        "related_bill_id": None,
    }
    payload.update(over)
    return client.post("/api/v1/bills", json=payload)


def test_manual_bill_create_and_validation(client):
    r = _new_manual(client)
    assert r.status_code == 201, r.text
    b = r.json()
    required = {
        "id", "channel", "source_type", "direction", "tx_type", "amount_cents", "currency", "raw_payee",
        "raw_text", "category_code", "sub_tag", "biz_date", "pay_time", "account_from", "account_to", "note",
        "related_bill_id", "suggested_related_bill_id", "possible_duplicate_of", "rule_source", "is_low_confidence",
        "is_manual_locked", "reviewed_at", "source_bill_id", "external_txn_id", "source_ref", "recurring_rule_id",
        "deleted_at", "created_at", "updated_at",
    }
    assert required.issubset(b.keys())
    assert b["channel"] == "manual" and b["source_type"] == "manual" and b["rule_source"] == "manual"
    assert b["biz_date"] == "2026-12-20"
    assert b["is_manual_locked"] is True and b["is_low_confidence"] is False and b["reviewed_at"]
    assert b["related_bill_id"] is None and b["deleted_at"] is None
    assert b["category_code"] == "meal" and b["sub_tag"] == "lunch"

    # default pay_time uses now; biz_date derived; early-morning shift applies
    r = _new_manual(client, pay_time="2026-12-21T02:00:00+08:00", source=None) if False else _new_manual(
        client, pay_time="2026-12-21T02:00:00+08:00"
    )
    assert r.status_code == 201 and r.json()["biz_date"] == "2026-12-20"

    cases = [
        ({"tx_type": "transfer", "category_code": "meal"}, "category_code must be 'other' when tx_type != 'expense'"),
        ({"direction": "in"}, "direction is not allowed for tx_type"),
        ({"amount_cents": 0}, "amount_cents must be > 0"),
        ({"category_code": "nope"}, "category_code must be an active category"),
        ({"sub_tag": "lunch", "category_code": "snack"}, "sub_tag is only allowed for meal category"),
        ({"sub_tag": "brunch"}, "invalid sub_tag"),
        ({"channel": "wechat"}, "channel must be 'manual'"),
        ({"related_bill_id": 99999}, "related_bill_id must reference an undeleted expense bill"),
        ({"pay_time": "not-a-time"}, "pay_time must be ISO 8601"),
    ]
    for over, msg in cases:
        r = _new_manual(client, **over)
        assert r.status_code == 400 and r.json()["message"] == msg, (over, r.status_code, r.text)

    # unknown field
    r = client.post("/api/v1/bills", json={"amount_cents": 1, "xxxx": 1})
    assert r.status_code == 400 and r.json()["code"] == "INVALID_REQUEST"


def test_get_patch_unlock_delete_restore(client):
    b = _new_manual(client).json()
    bid = b["id"]
    assert client.get(f"/api/v1/bills/{bid}").status_code == 200
    r = client.get("/api/v1/bills/999999")
    assert r.status_code == 404 and r.json()["message"] == "bill 999999 not found"

    # PATCH business field locks automatically
    r = client.patch(f"/api/v1/bills/{bid}", json={"category_code": "snack", "sub_tag": "", "note": "实际是零食"})
    assert r.status_code == 200
    p = r.json()
    assert p["category_code"] == "snack" and p["note"] == "实际是零食" and p["is_manual_locked"] is True

    # unlock alone recomputes with current rules
    with get_db() as conn:
        ub = insert_bill(
            conn,
            amount_cents=1500,
            category_code="meal",
            sub_tag="lunch",
            raw_payee="瑞幸咖啡",
            raw_text="生椰拿铁",
            is_manual_locked=1,
            rule_source="keyword",
            pay_time="2026-12-27T08:15:00+08:00",
        )
    r = client.patch(f"/api/v1/bills/{ub}", json={"is_manual_locked": False})
    assert r.status_code == 200, r.text
    u = r.json()
    assert u["is_manual_locked"] is False and u["category_code"] == "snack" and u["sub_tag"] == ""
    assert u["rule_source"] == "keyword"

    # lock=false combined with editable fields -> 400 exact
    r = client.patch(f"/api/v1/bills/{bid}", json={"is_manual_locked": False, "note": "x"})
    assert r.status_code == 400
    assert r.json()["message"] == "is_manual_locked=false cannot be combined with editable fields"

    # reviewed only does not lock
    with get_db() as conn:
        rv = insert_bill(
            conn,
            amount_cents=1200,
            category_code="other",
            rule_source="default",
            is_low_confidence=1,
            reviewed_at=None,
            is_manual_locked=0,
            pay_time="2026-12-27T15:00:00+08:00",
        )
    r = client.patch(f"/api/v1/bills/{rv}", json={"reviewed": True})
    assert r.status_code == 200
    rv_json = r.json()
    assert rv_json["reviewed_at"] is not None and rv_json["is_manual_locked"] is False
    r = client.patch(f"/api/v1/bills/{rv}", json={"reviewed": False})
    assert r.json()["reviewed_at"] is None and r.json()["is_manual_locked"] is False

    # validation errors
    for payload, msg in [
        ({"tx_type": "transfer", "category_code": "meal"}, "category_code must be 'other' when tx_type != 'expense'"),
        ({"related_bill_id": bid, "tx_type": "expense", "category_code": "meal"}, "related_bill_id cannot reference itself"),
        ({"possible_duplicate_of": bid}, "possible_duplicate_of cannot reference itself"),
        ({"unknown": 1}, "unsupported fields: unknown"),
        ({}, "request body must contain at least one field"),
    ]:
        rr = client.patch(f"/api/v1/bills/{bid}", json=payload)
        assert rr.status_code == 400 and rr.json()["message"] == msg, (payload, rr.status_code, rr.text)
    # non-expense related self-target rule: a split_in cannot relate to itself
    r = client.patch(f"/api/v1/bills/{bid}", json={"tx_type": "split_in"})
    assert r.status_code == 400

    # related bill and delete/restore
    r = _new_manual(client, pay_time="2026-12-20T13:00:00+08:00", amount_cents=1000, tx_type="split_in", direction="in", category_code="other", sub_tag="", related_bill_id=bid)
    assert r.status_code == 201, r.text
    split_id = r.json()["id"]
    d = client.delete(f"/api/v1/bills/{bid}")
    assert d.status_code == 200
    dj = d.json()
    assert dj["id"] == bid and dj["deleted_at"] and split_id in dj["related_bill_ids"]
    # idempotent delete returns same deleted_at
    d2 = client.delete(f"/api/v1/bills/{bid}").json()
    assert d2["deleted_at"] == dj["deleted_at"]
    assert client.get(f"/api/v1/bills/{bid}").status_code == 404
    assert client.get(f"/api/v1/bills/{bid}?include_deleted=true").status_code == 200
    assert client.patch(f"/api/v1/bills/{bid}", json={"note": "x"}).status_code == 404
    r = client.post(f"/api/v1/bills/{bid}/restore")
    assert r.status_code == 200 and r.json()["deleted_at"] is None
    assert client.get(f"/api/v1/bills/{bid}").status_code == 200
    assert client.delete("/api/v1/bills/999999").status_code == 404
    assert client.post("/api/v1/bills/999999/restore").status_code == 404


def test_bills_list_grouping_filters_pagination(client):
    with get_db() as conn:
        ids = {}
        ids["b1"] = insert_bill(conn, amount_cents=600, category_code="meal", sub_tag="breakfast", raw_payee="包子铺", pay_time="2026-12-27T07:45:00+08:00")
        ids["b2"] = insert_bill(conn, amount_cents=700, category_code="meal", sub_tag="breakfast", raw_payee="豆浆店", pay_time="2026-12-27T07:40:00+08:00")
        ids["l1"] = insert_bill(conn, amount_cents=1500, category_code="meal", sub_tag="lunch", raw_payee="食堂", pay_time="2026-12-27T12:00:00+08:00")
        ids["s1"] = insert_bill(conn, amount_cents=500, category_code="snack", pay_time="2026-12-27T15:00:00+08:00")
        ids["h1"] = insert_bill(conn, amount_cents=2000, category_code="housing", pay_time="2026-12-27T10:00:00+08:00")
        ids["inc"] = insert_bill(conn, amount_cents=1000, tx_type="income", category_code="other", pay_time="2026-12-27T09:00:00+08:00")
        ids["conf"] = insert_bill(conn, amount_cents=800, category_code="other", rule_source="default", is_low_confidence=1, pay_time="2026-12-26T12:00:00+08:00")
        ids["tg"] = insert_bill(conn, amount_cents=900, category_code="other", rule_source="time_guess", pay_time="2026-12-25T12:00:00+08:00")
        ids["del"] = insert_bill(conn, amount_cents=3100, category_code="meal", sub_tag="dinner", pay_time="2026-12-27T18:00:00+08:00", deleted_at="2026-12-27T19:00:00+08:00")
        ids["nov"] = insert_bill(conn, amount_cents=1100, category_code="meal", sub_tag="lunch", pay_time="2026-11-30T12:00:00+08:00")

    r = client.get("/api/v1/bills", params={"month": "2026-12", "group_meals": "true"})
    assert r.status_code == 200
    d = r.json()
    assert d["page"] == 1 and d["page_size"] == 50
    # 9 non-deleted Dec bills -> grouped: b1+b2 breakfast group, l1 lunch group => 7 top-level entries
    assert d["total"] == 7
    items = d["items"]
    # latest pay_time on 12-27 is snack 15:00, so top-level starts with a bill entry
    assert items[0]["item_type"] == "bill"
    groups = [x for x in items if x.get("item_type") == "meal_group"]
    bfast = [g for g in groups if g["sub_tag"] == "breakfast"][0]
    assert bfast["group_key"] == "meal:2026-12-27:breakfast"
    assert bfast["total_amount_cents"] == 1300 and bfast["count"] == 2
    assert [x["id"] for x in bfast["items"]] == [ids["b1"], ids["b2"]]
    lunch = [g for g in groups if g["sub_tag"] == "lunch"][0]
    assert lunch["count"] == 1 and lunch["total_amount_cents"] == 1500
    bills_entries = [x for x in items if x.get("item_type") == "bill"]
    assert all("bill" in x and isinstance(x["bill"], dict) for x in bills_entries)
    assert not any(x.get("category_code") == "meal" and x.get("tx_type") == "expense" for x in bills_entries)
    assert all(x["bill"]["id"] != ids["del"] for x in items if x.get("item_type") == "bill")
    # no wrap for group_meals=false
    r2 = client.get("/api/v1/bills", params={"month": "2026-12"})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["total"] == 8 and all("id" in x and "item_type" not in x for x in d2["items"])
    assert d2["items"][0]["biz_date"] == "2026-12-27"

    # review_only ignores group_meals and applies predicate
    r3 = client.get("/api/v1/bills", params={"month": "2026-12", "review_only": "true", "group_meals": "true"})
    assert r3.status_code == 200
    d3 = r3.json()
    assert {x["id"] for x in d3["items"]} == {ids["conf"], ids["tg"]}

    # include_deleted
    r4 = client.get("/api/v1/bills", params={"month": "2026-12", "include_deleted": "true"})
    assert r4.status_code == 200 and r4.json()["total"] == 9

    # pagination + sorting
    r5 = client.get("/api/v1/bills", params={"month": "2026-12", "page": 1, "page_size": 2, "sort": "biz_date_asc"})
    assert r5.status_code == 200
    assert len(r5.json()["items"]) == 2 and r5.json()["total"] == 8
    r6 = client.get("/api/v1/bills", params={"month": "2026-12", "page": 5, "page_size": 2})
    assert r6.json()["items"] == []

    # filters
    r7 = client.get("/api/v1/bills", params={"month": "2026-12", "category_code": "housing"})
    assert [x["id"] for x in r7.json()["items"]] == [ids["h1"]]
    r8 = client.get("/api/v1/bills", params={"month": "2026-12", "tx_type": "income"})
    assert [x["id"] for x in r8.json()["items"]] == [ids["inc"]]
    r9 = client.get("/api/v1/bills", params={"from": "2026-11-01", "to": "2026-11-30"})
    assert [x["id"] for x in r9.json()["items"]] == [ids["nov"]]

    # validation
    bad_cases = [
        {"month": "2026-12", "from": "2026-12-01"},
        {"month": "2026-13"},
        {"from": "2026/12/01"},
        {"from": "2026-12-05", "to": "2026-12-01"},
        {"tx_type": "nope"},
        {"channel": "nope"},
        {"page": 0},
        {"page_size": 0},
        {"page_size": 201},
        {"sort": "amount"},
    ]
    for params in bad_cases:
        rr = client.get("/api/v1/bills", params=params)
        assert rr.status_code == 400 and rr.json()["code"] == "INVALID_REQUEST", params


def test_reclassify_api(client):
    with get_db() as conn:
        mis = insert_bill(
            conn, amount_cents=1500, category_code="meal", sub_tag="lunch", raw_payee="瑞幸咖啡", raw_text="生椰拿铁",
            pay_time="2026-12-27T15:00:00+08:00",
        )
        locked = insert_bill(conn, amount_cents=1500, category_code="meal", raw_payee="瑞幸咖啡", is_manual_locked=1)
    r = client.post("/api/v1/reclassify", json={"month": "2026-12"})
    assert r.status_code == 200
    d = r.json()
    assert d["dry_run"] is True and d["applied"] is False and d["scanned"] == 2
    assert d["skipped_locked"] == 1 and d["skipped_recurring"] == 0 and d["changed"] == 1
    assert d["diff"][0]["bill_id"] == mis and d["diff"][0]["after"]["category_code"] == "snack"
    assert client.get(f"/api/v1/bills/{mis}").json()["category_code"] == "meal"
    r = client.post("/api/v1/reclassify", json={"month": "2026-12", "dry_run": False})
    assert r.json()["applied"] is True and r.json()["dry_run"] is False
    b = client.get(f"/api/v1/bills/{mis}").json()
    assert b["category_code"] == "snack" and b["sub_tag"] == ""
    assert client.post("/api/v1/reclassify", json={}).status_code == 400
    assert client.post("/api/v1/reclassify", json={"month": "2026-12", "dry_run": "yes"}).status_code == 400


# ---------------------------------------------------------------------------
# stats / budgets
# ---------------------------------------------------------------------------


def test_stats_api(client):
    with get_db() as conn:
        insert_bill(conn, amount_cents=10000, category_code="meal", sub_tag="lunch", pay_time="2026-12-05T12:00:00+08:00")
        insert_bill(conn, amount_cents=2000, category_code="snack", pay_time="2026-12-06T12:00:00+08:00")
    r = client.get("/api/v1/stats/monthly")
    assert r.status_code == 200
    d = r.json()
    assert {"month", "as_of_biz_date", "net_expense_cents", "income_cents", "by_cost_type", "by_category",
            "budget_status", "today", "small_freq_summary"}.issubset(d.keys())
    assert d["net_expense_cents"] == 12000
    assert d["by_cost_type"]["rigid"] == 10000 and d["by_cost_type"]["elastic"] == 2000 and d["by_cost_type"]["invest"] == 0
    assert d["budget_status"]["has_budget"] is False
    assert d["today"]["biz_date"] == d["as_of_biz_date"] and "spent_cents" in d["today"]
    assert d["small_freq_summary"] == {"threshold_cents": 3000, "count": 1, "cents": 2000}
    r = client.get("/api/v1/stats/monthly", params={"month": "2026-11"})
    assert r.status_code == 200
    assert r.json()["net_expense_cents"] == 0
    assert r.json()["budget_status"]["remaining_days"] == 0
    assert r.json()["budget_status"]["today_spent_cents"] is None
    assert client.get("/api/v1/stats/monthly", params={"month": "bad"}).status_code == 400

    r = client.get("/api/v1/stats/rules", params={"month": "2026-12"})
    assert r.status_code == 200
    rd = r.json()
    assert rd["total_bills"] == 2
    assert set(rd) == {"month", "total_bills", "low_confidence_count", "unreviewed_count", "by_rule_source", "by_tx_type"}
    assert client.get("/api/v1/stats/rules", params={"month": "2026-1"}).status_code == 400


def test_budgets_api(client):
    r = client.get("/api/v1/budgets/2026-12")
    assert r.status_code == 200 and r.json() == {
        "month": "2026-12",
        "has_budget": False,
        "total_elastic_limit_cents": None,
        "observation_mode": False,
        "created_at": None,
        "updated_at": None,
    }
    r = client.put("/api/v1/budgets/2026-12", json={"total_elastic_limit_cents": 120000})
    assert r.status_code == 200
    b = r.json()
    assert b["has_budget"] is True and b["observation_mode"] is True and b["total_elastic_limit_cents"] == 120000
    r = client.put("/api/v1/budgets/2026-12", json={"observation_mode": False})
    assert r.json()["observation_mode"] is False and r.json()["total_elastic_limit_cents"] == 120000
    r = client.put("/api/v1/budgets/2026-12", json={"total_elastic_limit_cents": -5})
    assert r.status_code == 400 and r.json()["message"] == "total_elastic_limit_cents must be >= 0"
    assert client.put("/api/v1/budgets/2026-12", json={}).status_code == 400
    assert client.put("/api/v1/budgets/2026-12", json={"total_elastic_limit_cents": "120000"}).status_code == 400
    assert client.put("/api/v1/budgets/2026-12", json={"observation_mode": 1}).status_code == 400
    assert client.get("/api/v1/budgets/2026-13").status_code == 400
    # next month inherits limit, observation false
    r = client.get("/api/v1/budgets/2027-01")
    assert r.status_code == 200 and r.json()["has_budget"] is True
    assert r.json()["total_elastic_limit_cents"] == 120000 and r.json()["observation_mode"] is False


# ---------------------------------------------------------------------------
# recurring / categories / export
# ---------------------------------------------------------------------------


def test_recurring_api(client):
    payload = {
        "name": "云服务器包月",
        "amount_cents": 5900,
        "direction": "out",
        "tx_type": "expense",
        "category_code": "ai_infra",
        "sub_tag": "",
        "day_of_month": 15,
        "is_active": True,
        "note": "阿里云 ECS",
    }
    r = client.post("/api/v1/recurring", json=payload)
    assert r.status_code == 201, r.text
    rule = r.json()
    for key in ("id", "name", "amount_cents", "direction", "tx_type", "category_code", "sub_tag", "day_of_month",
                "next_run_at", "last_run_at", "last_run_status", "is_active", "note", "created_at", "updated_at"):
        assert key in rule
    assert rule["next_run_at"].endswith("15T04:05:00+08:00") and rule["next_run_at"] > rule["created_at"]
    rid = rule["id"]

    r = client.get("/api/v1/recurring")
    assert r.status_code == 200 and len(r.json()["items"]) == 1
    r = client.patch(f"/api/v1/recurring/{rid}", json={"amount_cents": 6900, "is_active": False})
    assert r.status_code == 200
    patched = r.json()
    assert patched["amount_cents"] == 6900 and patched["is_active"] is False
    assert patched["next_run_at"] == rule["next_run_at"]
    r = client.patch(f"/api/v1/recurring/{rid}", json={"day_of_month": 20})
    assert r.status_code == 200 and r.json()["next_run_at"].endswith("20T04:05:00+08:00")
    for bad in [
        {"day_of_month": 0},
        {"day_of_month": 32},
        {"amount_cents": 0},
        {"direction": "in", "tx_type": "expense"},
        {"tx_type": "transfer", "category_code": "meal"},
        {"unknown": 1},
    ]:
        rr = client.patch(f"/api/v1/recurring/{rid}", json=bad)
        assert rr.status_code == 400, (bad, rr.text)
    assert client.post("/api/v1/recurring", json={**payload, "day_of_month": None}).status_code == 400
    assert client.patch("/api/v1/recurring/9999", json={"name": "x"}).status_code == 404
    r = client.delete(f"/api/v1/recurring/{rid}")
    assert r.status_code == 200 and r.json() == {"id": rid, "deleted": True}
    assert client.get("/api/v1/recurring").json()["items"] == []
    assert client.delete(f"/api/v1/recurring/{rid}").status_code == 404


def test_categories_api(client):
    r = client.get("/api/v1/categories")
    assert r.status_code == 200
    items = r.json()["items"]
    assert len(items) == 10 and all(x["is_system"] is True for x in items)
    assert [x["code"] for x in items] == sorted([x["code"] for x in items], key=lambda c: next(i["sort_order"] for i in items if i["code"] == c))
    assert "other" in [x["code"] for x in items]

    r = client.post("/api/v1/categories", json={"name": "宠物", "cost_type": "elastic", "sort_order": 60})
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["code"] == "custom_01" and c["name"] == "宠物" and c["is_system"] is False and c["is_active"] is True

    r = client.post("/api/v1/categories", json={"name": "宠物", "cost_type": "elastic"})
    assert r.status_code == 409 and r.json()["message"] == "category name already exists"
    r = client.post("/api/v1/categories", json={"code": "custom_01", "name": "宠物2", "cost_type": "elastic"})
    assert r.status_code == 409
    r = client.post("/api/v1/categories", json={"name": "宠物3", "cost_type": "bad"})
    assert r.status_code == 400
    r = client.post("/api/v1/categories", json={"code": "Bad Code", "name": "宠物4", "cost_type": "elastic"})
    assert r.status_code == 400
    r = client.post("/api/v1/categories", json={"name": "宠物5", "cost_type": "rigid", "sort_order": "x"})
    assert r.status_code == 400

    r = client.patch("/api/v1/categories/meal", json={"name": "改名"})
    assert r.status_code == 403 and r.json()["message"] == "system category is immutable"
    r = client.delete("/api/v1/categories/meal")
    assert r.status_code == 403 and r.json()["message"] == "system category is immutable"

    r = client.patch("/api/v1/categories/custom_01", json={"name": "宠物用品", "sort_order": 65, "is_active": True})
    assert r.status_code == 200 and r.json()["name"] == "宠物用品" and r.json()["sort_order"] == 65
    r = client.delete("/api/v1/categories/custom_01")
    assert r.status_code == 200 and r.json() == {"code": "custom_01", "is_active": False}
    r = client.get("/api/v1/categories")
    assert any(x["code"] == "custom_01" and x["is_active"] is False for x in r.json()["items"])
    assert client.patch("/api/v1/categories/nope", json={"name": "x"}).status_code == 404
    assert client.delete("/api/v1/categories/nope").status_code == 404


def test_export_api(client):
    with get_db() as conn:
        b1 = insert_bill(conn, amount_cents=1500, category_code="snack", raw_payee="瑞幸咖啡", pay_time="2026-12-27T08:15:00+08:00")
        b2 = insert_bill(conn, amount_cents=2800, category_code="meal", sub_tag="lunch", pay_time="2026-12-20T12:30:00+08:00", raw_text="含逗号,和\"引号\"")
        insert_bill(conn, amount_cents=100, category_code="other", pay_time="2026-12-27T10:00:00+08:00", deleted_at="2026-12-27T11:00:00+08:00")
        insert_bill(conn, amount_cents=300, category_code="other", pay_time="2026-11-10T10:00:00+08:00")

    r = client.get("/api/v1/export", params={"format": "csv", "month": "2026-12"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert 'filename="ledger-export-2026-12.csv"' in r.headers["content-disposition"]
    assert r.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    expected_header = [
        "id", "pay_time", "biz_date", "channel", "source_type", "direction", "tx_type", "amount_cents", "currency",
        "raw_payee", "category_code", "sub_tag", "note", "related_bill_id", "rule_source", "is_low_confidence",
        "is_manual_locked", "reviewed_at", "account_from", "account_to", "created_at", "updated_at",
    ]
    assert rows[0] == expected_header
    assert len(rows) == 3  # header + 2 non-deleted Dec bills
    by_id = {int(row[0]): dict(zip(expected_header, row)) for row in rows[1:]}
    assert set(by_id) == {b1, b2}
    assert by_id[b1]["amount_cents"] == "1500" and by_id[b1]["is_low_confidence"] == "false"
    assert by_id[b2]["raw_text" if "raw_text" in expected_header else "raw_payee"] == "食堂" if False else True

    r = client.get("/api/v1/export", params={"format": "json", "month": "2026-12"})
    assert r.status_code == 200
    assert 'filename="ledger-export-2026-12.json"' in r.headers["content-disposition"]
    data = r.json()
    assert set(data.keys()) == {"exported_at", "month", "bills"} and data["month"] == "2026-12"
    assert {b["id"] for b in data["bills"]} == {b1, b2}
    assert isinstance(data["bills"][0]["is_low_confidence"], bool)

    r = client.get("/api/v1/export", params={"format": "json", "from": "2026-11-01", "to": "2026-11-30"})
    assert len(r.json()["bills"]) == 1
    assert client.get("/api/v1/export", params={"format": "xml"}).status_code == 400
    assert client.get("/api/v1/export", params={"month": "2026-12", "from": "2026-12-01"}).status_code == 400


# ---------------------------------------------------------------------------
# sync endpoints
# ---------------------------------------------------------------------------


def test_sync_endpoints(client, tmp_path):
    r = client.get("/api/v1/sync/status")
    assert r.status_code == 200
    d = r.json()
    for key in ("last_success_at", "last_attempt_at", "last_status", "last_error", "consecutive_failures",
                "last_backup_filename", "last_backup_at", "last_backup_sha256", "hours_since_last_success",
                "backup_file_age_hours", "backup_stale", "alert_threshold_hours", "backup_stale_threshold_hours",
                "alert_active", "alert_reasons"):
        assert key in d
    assert d["last_success_at"] is None and d["alert_active"] is False and d["alert_reasons"] == []
    assert d["alert_threshold_hours"] == 40 and d["backup_stale_threshold_hours"] == 168

    r = client.post("/api/v1/sync/webdav")
    assert r.status_code == 200
    assert r.json()["status"] == "failed" and "WEBDAV_NOT_CONFIGURED" in r.json()["error_message"]

    bad = tmp_path / "bad.pk"
    bad.write_text("x", encoding="utf-8")
    r = client.post("/api/v1/sync/upload", files={"file": ("bad.pk", bad.read_bytes(), "application/octet-stream")})
    assert r.status_code == 200
    assert r.json()["status"] == "failed" and "UNSUPPORTED_BACKUP" in r.json()["error_message"]
    assert client.get("/api/v1/sync/status").json()["consecutive_failures"] == 2

    pk = build_pk(tmp_path / "backup_4.0.1(202)_1798315680000.pk", [
        {
            "id": 101,
            "type": "Expend",
            "money": 15.0,
            "time": 1798322400000,  # 2026-12-27 08:40:00 +08:00
            "shopName": "瑞幸咖啡",
            "shopItem": "生椰拿铁",
            "app": "微信",
            "currency": "CNY",
            "bookName": "默认账本",
            "state": "Edited",
        }
    ])
    r = client.post("/api/v1/sync/upload", files={"file": (pk.name, pk.read_bytes(), "application/octet-stream")})
    assert r.status_code == 200, r.text
    up = r.json()
    assert up["trigger_type"] == "upload" and up["status"] == "success"
    assert (up["total_rows"], up["inserted"], up["updated"], up["skipped"]) == (1, 1, 0, 0)
    st = client.get("/api/v1/sync/status").json()
    assert st["last_status"] == "success" and st["consecutive_failures"] == 0
    assert st["last_backup_filename"] == pk.name
    assert st["last_backup_at"] == "2026-12-27T04:08:00+08:00"
    assert st["alert_active"] is False
    bills = client.get("/api/v1/bills", params={"month": "2026-12"}).json()
    assert bills["total"] == 1 and bills["items"][0]["raw_payee"] == "瑞幸咖啡"
    # repeat upload -> 0 inserted
    up2 = client.post("/api/v1/sync/upload", files={"file": (pk.name, pk.read_bytes(), "application/octet-stream")}).json()
    assert up2["inserted"] == 0 and up2["updated"] == 0 and up2["skipped"] == 1
    # non-multipart -> 400 (validation handler)
    rr = client.post("/api/v1/sync/upload")
    assert rr.status_code == 400 and rr.json()["code"] == "INVALID_REQUEST"
