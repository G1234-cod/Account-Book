from __future__ import annotations

import logging
import os
import smtplib
from datetime import datetime
from email.message import EmailMessage
from typing import Optional

from . import services
from .config import get_config, iso, now_dt, now_iso, parse_iso

log = logging.getLogger("ledger.notifier")


def send_email(subject: str, body: str, cfg=None) -> bool:
    """Send an email via SMTP env config. Returns True when sent; logs otherwise."""
    cfg = cfg or get_config()
    if not cfg.email_configured:
        log.warning("email not configured; alert kept in logs/status only: %s", subject)
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg.smtp_user
    msg["To"] = cfg.alert_email_to
    msg.set_content(body)
    try:
        port = int(cfg.smtp_port or "587")
        tls = (cfg.smtp_use_tls or "").strip().lower()
        if port == 465 or tls in ("ssl", "implicit"):
            with smtplib.SMTP_SSL(cfg.smtp_host, port, timeout=15) as server:
                server.login(cfg.smtp_user, cfg.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(cfg.smtp_host, port, timeout=15) as server:
                if tls not in ("false", "0", "no", "off"):
                    server.starttls()
                server.login(cfg.smtp_user, cfg.smtp_password)
                server.send_message(msg)
        return True
    except Exception as exc:
        log.error("failed to send alert email: %s", type(exc).__name__)
        return False


def _alert_email_body(status: dict) -> str:
    pwa = os.getenv("PWA_BASE_URL", "")
    lines = [
        "同步异常告警：",
        f"alert_reasons: {', '.join(status['alert_reasons'])}",
        f"最后成功时间: {status['last_success_at']}",
        f"最后尝试时间: {status['last_attempt_at']}",
        f"连续失败次数: {status['consecutive_failures']}",
        f"最后备份包: {status['last_backup_filename']}",
        f"备份包生成时间: {status['last_backup_at']}",
        f"最后错误: {status['last_error']}",
        f"PWA: {pwa}",
    ]
    return "\n".join(lines)


def check_alerts(conn, now: Optional[datetime] = None) -> dict:
    """Hourly alert evaluation with 24h dedup per alert_reasons state. No recovery email."""
    from .sync_service import sync_status

    now = now or now_dt()
    status = sync_status(conn, now)
    reasons = status["alert_reasons"]
    result = {"alert_active": bool(reasons), "alert_reasons": reasons, "sent": False, "deduped": False}
    if not reasons:
        return result
    fingerprint = ",".join(sorted(reasons))
    last_fp = services.get_setting(conn, "_alert_fingerprint", None)
    last_sent = services.get_setting(conn, "_alert_sent_at", None)
    if last_fp == fingerprint and last_sent:
        try:
            if (now - parse_iso(last_sent)).total_seconds() < 24 * 3600:
                result["deduped"] = True
                return result
        except Exception:
            pass
    subject = "[记账系统] 同步异常告警: " + ", ".join(reasons)
    sent = send_email(subject, _alert_email_body(status))
    services.set_setting(conn, "_alert_fingerprint", fingerprint, now=iso(now))
    services.set_setting(conn, "_alert_sent_at", iso(now), now=iso(now))
    result["sent"] = bool(sent)
    return result
