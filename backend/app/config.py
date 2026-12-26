from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

# China Standard Time is a fixed +08:00 zone (no DST); identical to Asia/Shanghai.
TZ = timezone(timedelta(hours=8))
DAY_START_SHIFT = timedelta(hours=4)

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent
DEFAULT_DATA_DIR = PROJECT_DIR / "data"
FRONTEND_DIST = PROJECT_DIR.parent / "frontend" / "dist"

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

TX_TYPES = ("expense", "split_in", "refund", "transfer", "lend", "repay", "income")
DIRECTIONS = ("out", "in")
COST_TYPES = ("rigid", "elastic", "invest")
CHANNELS = ("wechat", "alipay", "bank_sms", "manual", "recurring", "csv", "other")
SOURCE_TYPES = ("sync", "recurring", "csv_diff", "manual")
RULE_SOURCES = ("keyword", "payee_map", "time_guess", "default", "manual", "recurring", "import")

TX_DIRECTION = {
    "expense": ("out",),
    "lend": ("out",),
    "split_in": ("in",),
    "refund": ("in",),
    "income": ("in",),
    "repay": ("in",),
    "transfer": ("out", "in"),
}


def now_dt() -> datetime:
    return datetime.now(TZ).replace(microsecond=0)


def iso(dt: datetime) -> str:
    """ISO 8601 with +08:00 offset."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ).isoformat(timespec="seconds")


def now_iso() -> str:
    return iso(now_dt())


def parse_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=TZ)
    return dt.astimezone(TZ)


def biz_date_of(pay_time: datetime) -> str:
    """biz_date = (pay_time - 4h).date() in Asia/Shanghai."""
    if pay_time.tzinfo is None:
        pay_time = pay_time.replace(tzinfo=TZ)
    return (pay_time.astimezone(TZ) - DAY_START_SHIFT).date().isoformat()


def current_biz_date(now: Optional[datetime] = None) -> str:
    return biz_date_of(now or now_dt())


def current_month(now: Optional[datetime] = None) -> str:
    return current_biz_date(now)[:7]


def prev_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    if m == 1:
        return f"{y - 1}-12"
    return f"{y}-{m - 1:02d}"


def next_month(month: str) -> str:
    y, m = int(month[:4]), int(month[5:7])
    if m == 12:
        return f"{y + 1}-01"
    return f"{y}-{m + 1:02d}"


def month_days(month: str) -> int:
    import calendar

    y, m = int(month[:4]), int(month[5:7])
    return calendar.monthrange(y, m)[1]


def month_last_date(month: str) -> str:
    return f"{month}-{month_days(month):02d}"


@dataclass
class Config:
    api_key: str
    session_secret: str
    password_hash: str
    session_days: int
    data_dir: Path
    frontend_dist: Path
    smtp_host: str
    smtp_port: str
    smtp_user: str
    smtp_password: str
    smtp_use_tls: str
    alert_email_to: str
    cookie_secure: bool

    @property
    def email_configured(self) -> bool:
        return all(
            [
                self.smtp_host,
                self.smtp_port,
                self.smtp_user,
                self.smtp_password,
                self.alert_email_to,
            ]
        )


def get_config() -> Config:
    required = {
        "API_KEY": os.getenv("API_KEY", ""),
        "SESSION_SECRET": os.getenv("SESSION_SECRET", ""),
        "APP_ACCESS_PASSWORD_HASH": os.getenv("APP_ACCESS_PASSWORD_HASH", ""),
    }
    missing = [k for k, v in required.items() if not v]
    if missing:
        raise RuntimeError("missing required env: " + ", ".join(missing))
    if len(required["API_KEY"].encode()) < 32:
        raise RuntimeError("API_KEY must be at least 32 bytes")
    if len(required["SESSION_SECRET"].encode()) < 32:
        raise RuntimeError("SESSION_SECRET must be at least 32 bytes")
    data_dir = Path(os.getenv("DATA_DIR", str(DEFAULT_DATA_DIR)))
    return Config(
        api_key=required["API_KEY"],
        session_secret=required["SESSION_SECRET"],
        password_hash=required["APP_ACCESS_PASSWORD_HASH"],
        session_days=int(os.getenv("SESSION_DAYS", "30")),
        data_dir=data_dir,
        frontend_dist=Path(os.getenv("FRONTEND_DIST", str(FRONTEND_DIST))),
        smtp_host=os.getenv("SMTP_HOST", ""),
        smtp_port=os.getenv("SMTP_PORT", ""),
        smtp_user=os.getenv("SMTP_USER", ""),
        smtp_password=os.getenv("SMTP_PASSWORD", ""),
        smtp_use_tls=os.getenv("SMTP_USE_TLS", "true"),
        alert_email_to=os.getenv("ALERT_EMAIL_TO", ""),
        cookie_secure=os.getenv("COOKIE_SECURE", "true").lower() not in ("0", "false", "no"),
    )
