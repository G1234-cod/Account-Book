from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile

from ..auth import require_auth
from ..config import TIME_RE, get_config
from ..db import get_db
from ..errors import bad_request
from ..services import get_setting, set_setting
from ..sync_service import run_sync, sync_status

router = APIRouter(prefix="/api/v1", tags=["sync"], dependencies=[Depends(require_auth)])


def _int_setting(conn, key: str, default: int) -> int:
    val = get_setting(conn, key, str(default))
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _webdav_payload(conn) -> dict:
    cfg = get_config()
    return {
        "webdav_url": get_setting(conn, "webdav_url", "") or "",
        "webdav_username": get_setting(conn, "webdav_username", "") or "",
        "webdav_password_set": bool(get_setting(conn, "webdav_password", "")),
        "remote_dir": get_setting(conn, "remote_dir", "AutoAccounting") or "AutoAccounting",
        "sync_time": get_setting(conn, "sync_time", "04:10") or "04:10",
        "alert_threshold_hours": _int_setting(conn, "alert_threshold_hours", 40),
        "backup_stale_threshold_hours": _int_setting(conn, "backup_stale_threshold_hours", 168),
        "email_configured": bool(cfg.email_configured),
    }


@router.get("/settings/webdav")
def get_webdav_settings():
    with get_db() as conn:
        return _webdav_payload(conn)


@router.put("/settings/webdav")
def put_webdav_settings(payload: dict):
    if not isinstance(payload, dict):
        raise bad_request("invalid request body")
    allowed = {
        "webdav_url",
        "webdav_username",
        "webdav_password",
        "sync_time",
        "alert_threshold_hours",
        "backup_stale_threshold_hours",
    }
    extra = set(payload.keys()) - allowed
    if extra:
        raise bad_request(f"unsupported fields: {', '.join(sorted(extra))}")
    if "webdav_url" in payload:
        v = payload["webdav_url"]
        if not isinstance(v, str):
            raise bad_request("webdav_url must be a string")
        if v and not (v.startswith("http://") or v.startswith("https://")):
            raise bad_request("webdav_url must start with http:// or https://")
    if "webdav_username" in payload and not isinstance(payload["webdav_username"], str):
        raise bad_request("webdav_username must be a string")
    if "webdav_password" in payload and payload["webdav_password"] is not None and not isinstance(payload["webdav_password"], str):
        raise bad_request("webdav_password must be a string")
    if "sync_time" in payload:
        v = payload["sync_time"]
        if not isinstance(v, str) or not TIME_RE.match(v):
            raise bad_request("sync_time must be HH:MM")
    if "alert_threshold_hours" in payload:
        v = payload["alert_threshold_hours"]
        if isinstance(v, bool) or not isinstance(v, int) or not (36 <= v <= 48):
            raise bad_request("alert_threshold_hours must be between 36 and 48")
    if "backup_stale_threshold_hours" in payload:
        v = payload["backup_stale_threshold_hours"]
        if isinstance(v, bool) or not isinstance(v, int) or not (24 <= v <= 720):
            raise bad_request("backup_stale_threshold_hours must be between 24 and 720")
    with get_db() as conn:
        if "webdav_url" in payload:
            set_setting(conn, "webdav_url", payload["webdav_url"].strip())
        if "webdav_username" in payload:
            set_setting(conn, "webdav_username", payload["webdav_username"])
        if payload.get("webdav_password"):
            set_setting(conn, "webdav_password", payload["webdav_password"])
        if "sync_time" in payload:
            set_setting(conn, "sync_time", payload["sync_time"])
        if "alert_threshold_hours" in payload:
            set_setting(conn, "alert_threshold_hours", str(payload["alert_threshold_hours"]))
        if "backup_stale_threshold_hours" in payload:
            set_setting(conn, "backup_stale_threshold_hours", str(payload["backup_stale_threshold_hours"]))
        return _webdav_payload(conn)


@router.post("/sync/webdav")
def sync_webdav():
    return run_sync("manual")


@router.post("/sync/upload")
def sync_upload(file: UploadFile = File(...)):
    filename = Path(file.filename or "upload.pk").name
    fd, tmp_name = tempfile.mkstemp(prefix="ledger_upload_", suffix=".pk")
    try:
        with os.fdopen(fd, "wb") as out:
            shutil.copyfileobj(file.file, out)
        return run_sync("upload", upload_path=tmp_name, upload_filename=filename)
    finally:
        try:
            Path(tmp_name).unlink(missing_ok=True)
        except OSError:
            pass


@router.get("/sync/status")
def get_sync_status():
    with get_db() as conn:
        return sync_status(conn)
