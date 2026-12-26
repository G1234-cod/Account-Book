from __future__ import annotations

import os
import shutil
import time

from app import notifier, scheduler, services
from app.db import get_db
from app.rules_loader import RULES_PATH, RulesManager


def test_scheduler_registers_four_jobs():
    sched = scheduler.start_scheduler()
    try:
        ids = {job.id for job in sched.get_jobs()}
        assert ids == {"midnight", "recurring", "sync", "alerts"}
    finally:
        scheduler.shutdown_scheduler()


def test_job_wrappers_record_failures_without_raising(fresh_env):
    # scheduled sync without WebDAV config records a failed run and does not raise
    scheduler.job_sync_scheduled()
    with get_db() as conn:
        run = conn.execute("SELECT * FROM sync_runs ORDER BY id DESC LIMIT 1").fetchone()
        assert run["trigger_type"] == "scheduled" and run["status"] == "failed"
        assert "WEBDAV_NOT_CONFIGURED" in run["error_message"]
    scheduler.job_recurring()
    scheduler.job_alerts()
    scheduler.job_midnight()


def test_send_email_configured_and_unconfigured(fresh_env, monkeypatch):
    # not configured -> False, no exception
    assert notifier.send_email("subject", "body") is False

    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=15):
            sent.append(("connect", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self):
            sent.append(("starttls",))

        def login(self, user, password):
            sent.append(("login", user, password))

        def send_message(self, msg):
            sent.append(("send", msg["Subject"], msg["To"], msg.get_content().strip()))

    monkeypatch.setattr(notifier.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "bot@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "token")
    monkeypatch.setenv("ALERT_EMAIL_TO", "me@example.com")
    monkeypatch.setenv("SMTP_USE_TLS", "true")
    assert notifier.send_email("测试主题", "正文") is True
    assert sent[0] == ("connect", "smtp.example.com", 587)
    assert ("starttls",) in sent
    assert ("send", "测试主题", "me@example.com", "正文") in sent


def test_rules_hot_reload_and_fallback(tmp_path):
    copy = tmp_path / "rules.yaml"
    shutil.copyfile(RULES_PATH, copy)
    mgr = RulesManager(copy)
    original = mgr.get()
    assert any("瑞幸" in r["keywords"] for r in original["l0_rules"] if r["id"] == "l0_snack_coffee")

    text = copy.read_text(encoding="utf-8").replace("瑞幸", "瑞幸PLUS")
    copy.write_text(text, encoding="utf-8")
    later = time.time() + 5
    os.utime(copy, (later, later))
    updated = mgr.get()
    assert any("瑞幸PLUS" in r["keywords"] for r in updated["l0_rules"] if r["id"] == "l0_snack_coffee")

    # invalid config (missing required key) -> keep previous valid rules
    copy.write_text("version: 3\nl0_rules: []\n", encoding="utf-8")
    os.utime(copy, (later + 5, later + 5))
    kept = mgr.get()
    assert kept is updated
