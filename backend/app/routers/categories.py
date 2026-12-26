from __future__ import annotations

import re
import sqlite3

from fastapi import APIRouter, Body, Depends

from ..auth import require_auth
from ..config import COST_TYPES, now_iso
from ..db import get_db
from ..errors import bad_request, conflict, forbidden, not_found

router = APIRouter(prefix="/api/v1/categories", tags=["categories"], dependencies=[Depends(require_auth)])
CODE_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")


def _cat(row: sqlite3.Row) -> dict:
    return {
        "code": row["code"],
        "name": row["name"],
        "cost_type": row["cost_type"],
        "sort_order": int(row["sort_order"]),
        "is_active": bool(row["is_active"]),
        "is_system": bool(row["is_system"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


@router.get("")
def get_categories():
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM categories ORDER BY sort_order ASC, code ASC").fetchall()
        return {"items": [_cat(r) for r in rows]}


@router.post("", status_code=201)
def post_category(payload: dict = Body(...)):
    if not isinstance(payload, dict):
        raise bad_request("invalid request body")
    allowed = {"code", "name", "cost_type", "sort_order"}
    extra = set(payload.keys()) - allowed
    if extra:
        raise bad_request(f"unsupported fields: {', '.join(sorted(extra))}")
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        raise bad_request("name is required")
    name = name.strip()
    cost_type = payload.get("cost_type")
    if cost_type not in COST_TYPES:
        raise bad_request("cost_type must be rigid, elastic or invest")
    sort_order = payload.get("sort_order", 100)
    if isinstance(sort_order, bool) or not isinstance(sort_order, int):
        raise bad_request("sort_order must be an integer")
    code = payload.get("code")
    if code is not None:
        if not isinstance(code, str) or not CODE_RE.match(code):
            raise bad_request("code must match ^[a-z][a-z0-9_]{1,31}$")
    with get_db() as conn:
        if conn.execute("SELECT 1 FROM categories WHERE name = ?", (name,)).fetchone():
            raise conflict("category name already exists")
        if code is not None:
            if conn.execute("SELECT 1 FROM categories WHERE code = ?", (code,)).fetchone():
                raise conflict("category code already exists")
        else:
            n = 1
            while True:
                candidate = f"custom_{n:02d}"
                if not conn.execute("SELECT 1 FROM categories WHERE code = ?", (candidate,)).fetchone():
                    code = candidate
                    break
                n += 1
        now_s = now_iso()
        conn.execute(
            "INSERT INTO categories(code, name, cost_type, sort_order, is_active, is_system, created_at, updated_at) VALUES (?,?,?,?,1,0,?,?)",
            (code, name, cost_type, sort_order, now_s, now_s),
        )
        row = conn.execute("SELECT * FROM categories WHERE code = ?", (code,)).fetchone()
        return _cat(row)


@router.patch("/{code}")
def patch_category(code: str, payload: dict = Body(...)):
    if not isinstance(payload, dict) or not payload:
        raise bad_request("request body must contain at least one field")
    allowed = {"name", "cost_type", "sort_order", "is_active"}
    extra = set(payload.keys()) - allowed
    if extra:
        raise bad_request(f"unsupported fields: {', '.join(sorted(extra))}")
    with get_db() as conn:
        row = conn.execute("SELECT * FROM categories WHERE code = ?", (code,)).fetchone()
        if row is None:
            raise not_found(f"category {code} not found")
        if row["is_system"]:
            raise forbidden("system category is immutable")
        updates: dict = {}
        if "name" in payload:
            name = payload["name"]
            if not isinstance(name, str) or not name.strip():
                raise bad_request("name must be a non-empty string")
            name = name.strip()
            dup = conn.execute("SELECT 1 FROM categories WHERE name = ? AND code <> ?", (name, code)).fetchone()
            if dup:
                raise conflict("category name already exists")
            updates["name"] = name
        if "cost_type" in payload:
            if payload["cost_type"] not in COST_TYPES:
                raise bad_request("cost_type must be rigid, elastic or invest")
            updates["cost_type"] = payload["cost_type"]
        if "sort_order" in payload:
            if isinstance(payload["sort_order"], bool) or not isinstance(payload["sort_order"], int):
                raise bad_request("sort_order must be an integer")
            updates["sort_order"] = payload["sort_order"]
        if "is_active" in payload:
            if not isinstance(payload["is_active"], bool):
                raise bad_request("is_active must be a boolean")
            updates["is_active"] = 1 if payload["is_active"] else 0
        updates["updated_at"] = now_iso()
        set_sql = ", ".join(f"{k} = ?" for k in updates)
        conn.execute(f"UPDATE categories SET {set_sql} WHERE code = ?", list(updates.values()) + [code])
        return _cat(conn.execute("SELECT * FROM categories WHERE code = ?", (code,)).fetchone())


@router.delete("/{code}")
def delete_category(code: str):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM categories WHERE code = ?", (code,)).fetchone()
        if row is None:
            raise not_found(f"category {code} not found")
        if row["is_system"]:
            raise forbidden("system category is immutable")
        conn.execute(
            "UPDATE categories SET is_active = 0, updated_at = ? WHERE code = ?", (now_iso(), code)
        )
        return {"code": code, "is_active": False}
