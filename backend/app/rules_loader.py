from __future__ import annotations

import logging
import re
import threading
from pathlib import Path
from typing import Any

import yaml

from . import db
from .config import TX_TYPES

log = logging.getLogger("ledger.rules")

RULES_PATH = Path(__file__).resolve().parent / "rules.yaml"
_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


class RulesValidationError(ValueError):
    pass


def _minutes(hhmm: str) -> int:
    m = _TIME_RE.match(str(hhmm))
    if not m:
        raise RulesValidationError(f"invalid time: {hhmm}")
    return int(m.group(1)) * 60 + int(m.group(2))


def _valid_category_codes() -> set[str]:
    try:
        with db.get_db() as conn:
            rows = conn.execute("SELECT code FROM categories").fetchall()
            return {r["code"] for r in rows}
    except Exception:
        return set()


def validate_rules(data: Any, categories: set[str] | None = None) -> dict:
    if not isinstance(data, dict):
        raise RulesValidationError("rules.yaml must be a mapping")
    cats = categories if categories is not None else _valid_category_codes()
    if not cats:
        cats = {"meal", "housing", "transport", "medical", "ai_infra", "snack", "shopping", "social", "learning", "other"}

    required = ["tx_type_rules", "l0_rules", "l2_windows", "meal_sub_tag_windows", "l3_default"]
    for key in required:
        if key not in data:
            raise RulesValidationError(f"missing key: {key}")

    seen_ids: set[str] = set()

    def check_id(rule: dict, scope: str) -> None:
        rid = str(rule.get("id", "")).strip()
        if not rid:
            raise RulesValidationError(f"{scope}: id is required")
        if rid in seen_ids:
            raise RulesValidationError(f"duplicate rule id: {rid}")
        seen_ids.add(rid)

    for rule in data["tx_type_rules"]:
        if not isinstance(rule, dict):
            raise RulesValidationError("tx_type_rules entries must be mappings")
        check_id(rule, "tx_type_rules")
        if not isinstance(rule.get("priority"), int):
            raise RulesValidationError(f"{rule['id']}: priority must be int")
        if rule.get("direction") not in ("out", "in", "any"):
            raise RulesValidationError(f"{rule['id']}: invalid direction")
        if rule.get("tx_type") not in TX_TYPES:
            raise RulesValidationError(f"{rule['id']}: invalid tx_type")
        kws = rule.get("keywords")
        if not isinstance(kws, list) or not kws or not all(isinstance(k, str) and k.strip() for k in kws):
            raise RulesValidationError(f"{rule['id']}: keywords must be non-empty strings")

    for rule in data["l0_rules"]:
        if not isinstance(rule, dict):
            raise RulesValidationError("l0_rules entries must be mappings")
        check_id(rule, "l0_rules")
        if not isinstance(rule.get("priority"), int):
            raise RulesValidationError(f"{rule['id']}: priority must be int")
        if rule.get("category") not in cats:
            raise RulesValidationError(f"{rule['id']}: unknown category {rule.get('category')}")
        kws = rule.get("keywords")
        if not isinstance(kws, list) or not kws or not all(isinstance(k, str) and k.strip() for k in kws):
            raise RulesValidationError(f"{rule['id']}: keywords must be non-empty strings")
        ex = rule.get("exclude", [])
        if not isinstance(ex, list) or not all(isinstance(k, str) for k in ex):
            raise RulesValidationError(f"{rule['id']}: exclude must be a list of strings")

    covered: set[int] = set()
    for win in data["l2_windows"]:
        if not isinstance(win, dict):
            raise RulesValidationError("l2_windows entries must be mappings")
        check_id(win, "l2_windows")
        s, e = _minutes(win.get("start")), _minutes(win.get("end"))
        lo, hi = win.get("amount_min_cents"), win.get("amount_max_cents")
        if not isinstance(lo, int) or not isinstance(hi, int) or lo < 0 or hi < lo:
            raise RulesValidationError(f"{win['id']}: invalid amount range")
        if win.get("category") not in cats:
            raise RulesValidationError(f"{win['id']}: unknown category")
        if win.get("sub_tag", "") not in ("", "breakfast", "lunch", "dinner"):
            raise RulesValidationError(f"{win['id']}: invalid sub_tag")
        if s <= e:
            covered.update(range(s, e + 1))
        else:
            covered.update(range(s, 1440))
            covered.update(range(0, e + 1))
    if covered != set(range(1440)):
        missing = sorted(set(range(1440)) - covered)[:5]
        raise RulesValidationError(f"l2_windows do not cover 24h seamlessly, missing minutes: {missing}")

    for win in data["meal_sub_tag_windows"]:
        if win.get("sub_tag") not in ("breakfast", "lunch", "dinner"):
            raise RulesValidationError("invalid meal sub_tag")
        _minutes(win.get("start"))
        _minutes(win.get("end"))

    l3 = data["l3_default"]
    if not isinstance(l3, dict) or l3.get("category") not in cats:
        raise RulesValidationError("l3_default.category invalid")
    if not isinstance(l3.get("is_low_confidence", True), bool):
        raise RulesValidationError("l3_default.is_low_confidence must be bool")

    return data


class RulesManager:
    def __init__(self, path: Path = RULES_PATH):
        self.path = path
        self._lock = threading.Lock()
        self._mtime: float | None = None
        self._rules: dict | None = None

    def _load(self) -> dict:
        raw = yaml.safe_load(self.path.read_text(encoding="utf-8"))
        return validate_rules(raw)

    def get(self) -> dict:
        if self._rules is None:
            with self._lock:
                if self._rules is None:
                    self._rules = self._load()
                    self._mtime = self.path.stat().st_mtime
            return self._rules
        try:
            mtime = self.path.stat().st_mtime
        except OSError:
            return self._rules
        if mtime != self._mtime:
            with self._lock:
                if mtime != self._mtime:
                    try:
                        new_rules = self._load()
                    except Exception as exc:  # keep old config on any validation error
                        log.error("rules reload failed, keeping previous rules: %s", exc)
                        self._mtime = mtime
                        return self._rules
                    self._rules = new_rules
                    self._mtime = mtime
                    log.info("rules reloaded from %s", self.path)
        return self._rules

    def force_reload(self) -> dict:
        with self._lock:
            self._rules = self._load()
            self._mtime = self.path.stat().st_mtime
            return self._rules


_manager = RulesManager()


def get_rules() -> dict:
    return _manager.get()


def rules_manager() -> RulesManager:
    return _manager
