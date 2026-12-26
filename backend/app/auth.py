from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from datetime import timedelta
from typing import Optional

from fastapi import Request

from .config import get_config, iso, now_dt
from .errors import unauthenticated

COOKIE_NAME = "ledger_session"


def verify_password(password: str) -> bool:
    cfg = get_config()
    stored = cfg.password_hash
    try:
        if stored.startswith("$argon2"):
            from argon2 import PasswordHasher

            return bool(PasswordHasher().verify(stored, password))
        if stored.startswith("$2"):
            import bcrypt

            return bool(bcrypt.checkpw(password.encode("utf-8"), stored.encode("utf-8")))
    except Exception:
        return False
    # Dev-friendly plain comparison is never enabled in production; require a hash.
    return False


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _b64d(text: str) -> bytes:
    pad = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + pad)


def _sign(payload_b64: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()


def make_session() -> tuple[str, str]:
    cfg = get_config()
    now = int(time.time())
    exp = now + cfg.session_days * 86400
    payload = {"sub": "pwa", "iat": now, "exp": exp}
    payload_b64 = _b64e(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    token = payload_b64 + "." + _sign(payload_b64, cfg.session_secret)
    expires_at = iso(now_dt() + timedelta(days=cfg.session_days))
    return token, expires_at


def verify_session(token: Optional[str]) -> Optional[str]:
    if not token or "." not in token:
        return None
    payload_b64, sig = token.rsplit(".", 1)
    cfg = get_config()
    expected = _sign(payload_b64, cfg.session_secret)
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        payload = json.loads(_b64d(payload_b64))
        exp = int(payload.get("exp", 0))
        if exp <= int(time.time()):
            return None
        return iso(now_dt().replace(microsecond=0) + timedelta(seconds=exp - int(time.time())))
    except Exception:
        return None


def check_api_key(key: Optional[str]) -> bool:
    if not key:
        return False
    cfg = get_config()
    return hmac.compare_digest(key, cfg.api_key)


def require_auth(request: Request) -> dict:
    cfg = get_config()
    token = request.cookies.get(COOKIE_NAME)
    exp = verify_session(token)
    if exp is not None:
        return {"authenticated": True, "auth_mode": "cookie", "expires_at": exp}
    api_key = request.headers.get("X-API-Key")
    if check_api_key(api_key):
        return {"authenticated": True, "auth_mode": "api_key", "expires_at": None}
    raise unauthenticated()
