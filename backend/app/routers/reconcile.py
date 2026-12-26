from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, UploadFile

from ..auth import require_auth
from ..csv_reconcile import reconcile_csv
from ..db import get_db
from ..errors import bad_request

router = APIRouter(prefix="/api/v1", tags=["reconcile"], dependencies=[Depends(require_auth)])


@router.post("/reconcile/csv")
def reconcile_csv_route(file: UploadFile = File(...), channel: str = Form("auto")):
    if channel not in ("auto", "wechat", "alipay"):
        raise bad_request("channel must be auto, wechat or alipay")
    filename = Path(file.filename or "upload.csv").name
    tmp = tempfile.NamedTemporaryFile(prefix="ledger_csv_", suffix=".csv", delete=False)
    tmp_path = Path(tmp.name)
    h = hashlib.sha256()
    try:
        with tmp:
            while True:
                chunk = file.file.read(1024 * 256)
                if not chunk:
                    break
                h.update(chunk)
                tmp.write(chunk)
        raw = tmp_path.read_bytes()
        if not raw:
            raise bad_request("empty CSV file")
        with get_db() as conn:
            return reconcile_csv(conn, raw, filename, h.hexdigest(), channel_param=channel)
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
