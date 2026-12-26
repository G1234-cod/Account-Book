from __future__ import annotations

import json
import zipfile
from datetime import datetime

import pytest

from app import notifier, services
from app.db import get_db
from app.backup_parser import BackupError, parse_backup
from app.config import TZ, iso
from app.sync_service import run_sync, sync_status
from app.sync_webdav import WebDavClient, list_pk_files
from tests.fixtures.make_pk import build_pk


def ms(y: int, mo: int, d: int, hh: int, mm: int, ss: int = 0) -> int:
    return int(datetime(y, mo, d, hh, mm, ss, tzinfo=TZ).timestamp() * 1000)


def default_rows() -> list[dict]:
    return [
        {
            "id": 1,
            "type": "Expend",
            "money": 15.0,
            "time": ms(2026, 12, 27, 8, 15),
            "shopName": "瑞幸咖啡",
            "shopItem": "生椰拿铁",
            "remark": "备注A",
            "tags": "标签X",
            "app": "微信",
            "channel": "wechat",
            "accountNameFrom": "微信零钱",
            "currency": None,
            "bookName": "默认账本",
            "state": "Edited",
            "cateName": "正餐",
            "ruleName": "不应入标准",
        },
        {
            "id": 2,
            "type": "IncomeRefund",
            "money": 5.0,
            "time": ms(2026, 12, 27, 9, 0),
            "shopName": "商家",
            "shopItem": "",
            "remark": "",
            "tags": "",
            "app": "支付宝",
            "channel": "alipay",
            "accountNameFrom": "",
            "currency": '{"code":"CNY","name":"人民币"}',
            "bookName": "默认账本",
            "state": "Synced",
        },
        {
            "id": 3,
            "type": "Expend",
            "money": 10.0,
            "time": ms(2026, 12, 27, 10, 0),
            "shopName": "其他账本商户",
            "app": "微信",
            "currency": "CNY",
            "bookName": "其他账本",
            "state": "Edited",
        },
        {
            "id": 4,
            "type": "Expend",
            "money": 10.0,
            "time": ms(2026, 12, 27, 10, 5),
            "shopName": "外币商户",
            "app": "微信",
            "currency": "USD",
            "bookName": "默认账本",
            "state": "Edited",
        },
        {
            "id": 5,
            "type": "Expend",
            "money": 10.0,
            "time": ms(2026, 12, 27, 10, 10),
            "shopName": "待确认商户",
            "app": "微信",
            "currency": "CNY",
            "bookName": "默认账本",
            "state": "Wait2Edit",
        },
        {
            "id": 6,
            "type": "Transfer",
            "money": 100.0,
            "time": ms(2026, 12, 27, 11, 0),
            "shopName": "零钱提现",
            "app": "微信",
            "currency": "CNY",
            "bookName": "默认账本",
            "state": "Edited",
        },
        {
            "id": 7,
            "type": "Expend",
            "money": 10.0,
            "time": 0,
            "shopName": "坏时间",
            "app": "微信",
            "currency": "CNY",
            "bookName": "默认账本",
            "state": "Edited",
        },
        {
            "id": 8,
            "type": "Income",
            "money": 200.0,
            "time": ms(2026, 12, 27, 12, 0),
            "shopName": "公司",
            "remark": "工资",
            "app": "微信",
            "currency": "CNY",
            "bookName": "默认账本",
            "state": "Edited",
        },
        {
            "id": 9,
            "type": "Expend",
            "money": 123.45,
            "time": ms(2026, 12, 27, 0, 30),
            "shopName": "夜宵店",
            "app": "微信",
            "currency": "CNY",
            "bookName": "默认账本",
            "state": "Edited",
        },
        {
            "id": 10,
            "type": "Expend",
            "money": 3.0,
            "time": ms(2026, 12, 26, 10, 0),
            "shopName": "便利店",
            "remark": "卡号 6222 0212 3456 7890 验证码 123456",
            "app": "微信",
            "currency": "CNY",
            "bookName": "默认账本",
            "state": "Edited",
        },
    ]


def test_parse_backup_fields_and_filters(tmp_path):
    pk = build_pk(tmp_path / "backup_4.0.1(202)_1798315680000.pk", default_rows())
    res = parse_backup(pk, "默认账本")
    assert res.total_rows == 10
    assert res.skipped_other_book == 1
    assert res.skipped_non_cny == 1
    assert res.skipped_pending == 1
    assert res.skipped_invalid == 1
    assert len(res.rows) == 6
    by_id = {r["source_bill_id"]: r for r in res.rows}
    assert set(by_id) == {"1", "2", "6", "8", "9", "10"}
    r1 = by_id["1"]
    assert r1["channel"] == "wechat" and r1["direction"] == "out" and r1["hint_tx_type"] == "expense"
    assert r1["pay_time"] == "2026-12-27T08:15:00+08:00" and r1["biz_date"] == "2026-12-27"
    assert r1["amount_cents"] == 1500 and r1["raw_payee"] == "瑞幸咖啡"
    assert r1["raw_text"] == "生椰拿铁 | 备注A | 标签X"
    assert "正餐" not in r1["raw_text"] and "不应入标准" not in r1["raw_text"]
    assert r1["account_from"] == "微信零钱"
    r2 = by_id["2"]
    assert r2["channel"] == "alipay" and r2["direction"] == "in" and r2["hint_tx_type"] == "refund"
    r6 = by_id["6"]
    assert r6["hint_tx_type"] == "transfer" and r6["hint_low_confidence"] is True and r6["direction"] == "out"
    r8 = by_id["8"]
    assert r8["direction"] == "in" and r8["hint_tx_type"] is None
    r9 = by_id["9"]
    assert r9["pay_time"] == "2026-12-27T00:30:00+08:00" and r9["biz_date"] == "2026-12-26"
    assert r9["amount_cents"] == 12345
    r10 = by_id["10"]
    assert r10["biz_date"] == "2026-12-26" and r10["raw_payee"] == "便利店"
    assert "6222 0212" not in r10["raw_text"] and "7890" in r10["raw_text"] and "123456" not in r10["raw_text"]


def test_parse_backup_invalid_packages(tmp_path):
    not_zip = tmp_path / "bad.pk"
    not_zip.write_text("not a zip", encoding="utf-8")
    with pytest.raises(BackupError) as e:
        parse_backup(not_zip)
    assert "UNSUPPORTED_BACKUP" in str(e.value)

    no_db = build_pk(tmp_path / "nodb.pk", [], include_db=False)
    with pytest.raises(BackupError) as e:
        parse_backup(no_db)
    assert "UNSUPPORTED_BACKUP" in str(e.value)

    bad_ver = build_pk(tmp_path / "badver.pk", [], index={"version": 201, "packageName": "net.ankio.auto"})
    with pytest.raises(BackupError) as e:
        parse_backup(bad_ver)
    assert "UNSUPPORTED_BACKUP" in str(e.value)

    bad_pkg = build_pk(tmp_path / "badpkg.pk", [], index={"version": 202, "packageName": "other.app"})
    with pytest.raises(BackupError):
        parse_backup(bad_pkg)

    # bad db schema
    broken = tmp_path / "broken.pk"
    with zipfile.ZipFile(broken, "w") as zf:
        zf.writestr("auto.index", json.dumps({"version": 202, "packageName": "net.ankio.auto"}))
        zf.writestr("auto.db", b"not a sqlite database")
    with pytest.raises(BackupError):
        parse_backup(broken)


def test_sync_run_idempotent_and_classification(tmp_path):
    pk = build_pk(tmp_path / "backup_4.0.1(202)_1798315680000.pk", default_rows())
    name = pk.name
    r1 = run_sync("upload", str(pk), name)
    assert r1["status"] == "partial"  # skipped_invalid=1
    assert r1["backup_filename"] == name and len(r1["backup_sha256"]) == 64
    assert (r1["total_rows"], r1["inserted"], r1["updated"], r1["skipped"]) == (10, 6, 0, 1)
    assert (r1["skipped_non_cny"], r1["skipped_other_book"], r1["skipped_invalid"]) == (1, 1, 1)
    assert r1["error_message"] is None

    with get_db() as conn:
        rows = conn.execute("SELECT * FROM bills ORDER BY id").fetchall()
        assert len(rows) == 6
        by_src = {(r["channel"], r["source_bill_id"]): r for r in rows}
        b1 = by_src[("wechat", "1")]
        assert b1["tx_type"] == "expense" and b1["category_code"] == "snack" and b1["rule_source"] == "keyword"
        assert b1["is_manual_locked"] == 0 and b1["reviewed_at"] is None
        b2 = by_src[("alipay", "2")]
        assert b2["tx_type"] == "refund" and b2["category_code"] == "other" and b2["direction"] == "in"
        b6 = by_src[("wechat", "6")]
        assert b6["tx_type"] == "transfer" and b6["category_code"] == "other" and b6["is_low_confidence"] == 1
        b8 = by_src[("wechat", "8")]
        assert b8["tx_type"] == "income" and b8["category_code"] == "other"
        b9 = by_src[("wechat", "9")]
        assert b9["biz_date"] == "2026-12-26"
        b10 = by_src[("wechat", "10")]
        assert b10["category_code"] == "shopping"
        assert "6222 0212" not in b10["raw_text"]
        events = conn.execute("SELECT COUNT(*) FROM bill_events WHERE event_type='sync_insert'").fetchone()[0]
        assert events == 6
        state = conn.execute("SELECT * FROM sync_state WHERE id=1").fetchone()
        assert state["last_status"] == "partial" and state["consecutive_failures"] == 0
        assert state["last_backup_filename"] == name
        assert state["last_backup_at"] == "2026-12-27T04:08:00+08:00"
        assert state["last_success_at"] is not None

    r2 = run_sync("upload", str(pk), name)
    assert r2["status"] == "partial"
    assert (r2["inserted"], r2["updated"]) == (0, 0)
    assert r2["skipped"] == 7  # pending + 6 unchanged
    with get_db() as conn:
        assert conn.execute("SELECT COUNT(*) FROM bills").fetchone()[0] == 6
        assert conn.execute("SELECT COUNT(*) FROM sync_runs").fetchone()[0] == 2


def test_sync_update_locked_deleted_and_reclassify(tmp_path):
    pk1 = build_pk(tmp_path / "backup_4.0.1(202)_1798315680000.pk", default_rows())
    run_sync("upload", str(pk1), pk1.name)

    with get_db() as conn:
        # Lock bill id1 with a manual category: updates must not reclassify it
        b1 = conn.execute("SELECT * FROM bills WHERE source_bill_id='1'").fetchone()
        conn.execute("UPDATE bills SET category_code='meal', sub_tag='lunch', is_manual_locked=1 WHERE id=?", (b1["id"],))
        # Soft-delete bill id2: must not be resurrected
        b2 = conn.execute("SELECT * FROM bills WHERE source_bill_id='2'").fetchone()
        conn.execute("UPDATE bills SET deleted_at='2026-12-27T10:00:00+08:00' WHERE id=?", (b2["id"],))

    rows = default_rows()
    rows[0]["money"] = 16.0  # id1 changed, locked
    rows[5]["money"] = 120.0  # id6 changed, unlocked (transfer)
    rows[7]["remark"] = "报销"  # id8: Income with 报销 -> split_in via tx_type_rules
    rows[9]["remark"] = "新备注"  # id10 changed
    pk2 = build_pk(tmp_path / "backup_4.0.1(202)_1798316000000.pk", rows)
    res = run_sync("upload", str(pk2), pk2.name)
    assert res["status"] == "partial"
    with get_db() as conn:
        x1 = conn.execute("SELECT * FROM bills WHERE source_bill_id='1'").fetchone()
        assert x1["amount_cents"] == 1600 and x1["is_manual_locked"] == 1
        assert x1["category_code"] == "meal" and x1["sub_tag"] == "lunch"  # preserved
        x2 = conn.execute("SELECT * FROM bills WHERE source_bill_id='2'").fetchone()
        assert x2["deleted_at"] == "2026-12-27T10:00:00+08:00"
        x6 = conn.execute("SELECT * FROM bills WHERE source_bill_id='6'").fetchone()
        assert x6["amount_cents"] == 12000
        x8 = conn.execute("SELECT * FROM bills WHERE source_bill_id='8'").fetchone()
        assert x8["tx_type"] == "split_in" and x8["category_code"] == "other"
        assert conn.execute("SELECT COUNT(*) FROM bills WHERE source_bill_id='1'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM bill_events WHERE event_type='sync_update'").fetchone()[0] >= 4


def test_sync_failed_runs_and_alerts(tmp_path, monkeypatch):
    bad = tmp_path / "bad.pk"
    bad.write_text("nope", encoding="utf-8")
    r1 = run_sync("upload", str(bad), "bad.pk")
    assert r1["status"] == "failed" and "UNSUPPORTED_BACKUP" in r1["error_message"]
    assert (r1["inserted"], r1["updated"], r1["total_rows"]) == (0, 0, 0)
    with get_db() as conn:
        assert sync_status(conn)["consecutive_failures"] == 1
    r2 = run_sync("upload", str(bad), "bad.pk")
    assert r2["status"] == "failed"
    with get_db() as conn:
        st = sync_status(conn)
    assert st["consecutive_failures"] == 2
    assert st["alert_active"] is True and "sync_failed_consecutive" in st["alert_reasons"]

    # WebDAV not configured -> failed 200 path with clear error
    r3 = run_sync("manual")
    assert r3["status"] == "failed" and "WEBDAV_NOT_CONFIGURED" in r3["error_message"]
    with get_db() as conn:
        conn.execute("DELETE FROM settings WHERE key IN ('webdav_url','webdav_username','webdav_password')")
        conn.commit()


def test_backup_stale_alert_dedup_and_recovery(tmp_path, monkeypatch):
    from app.db import get_db

    pk = build_pk(tmp_path / "backup_4.0.1(202)_1700000000000.pk", default_rows())
    res = run_sync("upload", str(pk), pk.name)
    assert res["status"] == "partial"
    sent_calls = []

    def fake_send(subject, body, cfg=None):
        sent_calls.append((subject, body))
        return True

    monkeypatch.setattr(notifier, "send_email", fake_send)
    now = datetime(2026, 12, 27, 12, 0, tzinfo=TZ)
    with get_db() as conn:
        st = sync_status(conn)
        assert st["last_backup_at"] == "2023-11-15T06:13:20+08:00"
        assert st["backup_stale"] is True
        assert "backup_file_stale" in st["alert_reasons"]
        a = notifier.check_alerts(conn, now=now)
        assert a["alert_active"] is True and a["sent"] is True and a["deduped"] is False
        assert len(sent_calls) == 1 and "backup_file_stale" in sent_calls[0][1]
        b = notifier.check_alerts(conn, now=now)
        assert b["deduped"] is True and len(sent_calls) == 1
        c = notifier.check_alerts(conn, now=datetime(2026, 12, 28, 13, 0, tzinfo=TZ))
        assert c["sent"] is True and len(sent_calls) == 2

    # Recovery via fresh backup package timestamp: no recovery email
    fresh_ms = int(datetime(2026, 12, 27, 12, 30, tzinfo=TZ).timestamp() * 1000)
    pk2 = build_pk(tmp_path / f"backup_4.0.1(202)_{fresh_ms}.pk", default_rows())
    res2 = run_sync("upload", str(pk2), pk2.name)
    assert res2["status"] == "partial"
    with get_db() as conn:
        d = notifier.check_alerts(conn, now=datetime(2026, 12, 27, 13, 0, tzinfo=TZ))
        assert d["alert_active"] is False and d["sent"] is False and len(sent_calls) == 2


def test_no_success_overdue(tmp_path_factory):
    from app.db import get_db

    with get_db() as conn:
        conn.execute(
            "UPDATE sync_state SET last_success_at='2026-12-20T00:00:00+08:00', last_backup_at='2026-12-26T12:00:00+08:00', consecutive_failures=0 WHERE id=1"
        )
        st = sync_status(conn, now=datetime(2026, 12, 27, 12, 0, tzinfo=TZ))
        assert "no_success_overdue" in st["alert_reasons"]
        assert "backup_file_stale" not in st["alert_reasons"]
        # 36..48 threshold already validated in settings endpoint; 168 backup threshold not exceeded


def test_webdav_client_mock(tmp_path, monkeypatch):
    from app import sync_webdav
    from app.db import get_db

    pk_bytes = build_pk(tmp_path / "x.pk", default_rows()).read_bytes()
    old_name = "backup_4.0.1(202)_1700000000000.pk"
    new_ts = 1798315680000
    new_name = f"backup_4.0.1(202)_{new_ts}.pk"
    xml = f"""<?xml version="1.0"?>
<D:multistatus xmlns:D="DAV:">
  <D:response><D:href>/dav/AutoAccounting/</D:href></D:response>
  <D:response><D:href>/dav/AutoAccounting/{old_name}</D:href></D:response>
  <D:response><D:href>/dav/AutoAccounting/{new_name}</D:href></D:response>
</D:multistatus>"""
    items = list_pk_files(xml, "https://dav.example.com/dav")
    assert [i[0] for i in items] == [old_name, new_name]

    calls = []

    class FakeResp:
        def __init__(self, status, text="", content=b""):
            self.status_code = status
            self.text = text
            self.content = content

    class FakeClient:
        def __init__(self, *a, **kw):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def request(self, method, url, auth=None, **kwargs):
            calls.append((method, url, auth))
            if method == "PROPFIND":
                return FakeResp(207, xml)
            return FakeResp(200, "", pk_bytes)

    monkeypatch.setattr(sync_webdav.httpx, "Client", FakeClient)
    with get_db() as conn:
        services.set_setting(conn, "webdav_url", "https://dav.example.com/dav")
        services.set_setting(conn, "webdav_username", "ledger")
        services.set_setting(conn, "webdav_password", "secret")
    res = run_sync("manual")
    assert res["status"] == "partial" and res["inserted"] == 6
    assert res["backup_filename"] == new_name
    assert calls[0][0] == "PROPFIND" and calls[0][1] == "https://dav.example.com/dav/AutoAccounting/"
    assert calls[0][2] == ("ledger", "secret")
    assert calls[1][0] == "GET" and calls[1][1].endswith(new_name)
