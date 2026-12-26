from __future__ import annotations

import re
from typing import Any

MAX_RAW_TEXT = 4096

_CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_CODE_RE = re.compile(r"(验证码|校验码|动态码|OTP)(\s*(?:是|为|:|：)?\s*)([A-Za-z0-9]{4,8})", re.IGNORECASE)
_VERIFY_WORDS = re.compile(r"(验证码|校验码|动态码|OTP)", re.IGNORECASE)


def _mask_card(match: re.Match[str]) -> str:
    raw = match.group(0)
    digits = re.sub(r"\D", "", raw)
    if not (13 <= len(digits) <= 19):
        return raw
    return "**** **** **** " + digits[-4:]


def sanitize_text(text: Any) -> str:
    """Mask full card numbers, verification codes, then truncate to 4096 chars."""
    if text is None:
        return ""
    value = str(text)

    # Verification codes: require a keyword nearby, e.g. "验证码 123456" / "OTP: A1B2C3".
    def mask_code(m: re.Match[str]) -> str:
        word, sep, _code = m.group(1), m.group(2), m.group(3)
        # Preserve original keyword casing but mask the code.
        return f"{word}{sep}******"

    if _VERIFY_WORDS.search(value):
        value = _CODE_RE.sub(mask_code, value)
    value = _CARD_RE.sub(_mask_card, value)
    return value[:MAX_RAW_TEXT]


def join_raw_text(parts: list[Any]) -> str:
    """Join non-empty parts with ' | ', sanitize and truncate."""
    cleaned = [str(p).strip() for p in parts if p is not None and str(p).strip()]
    return sanitize_text(" | ".join(cleaned))
