"""Build a zip backup package shaped like AutoAccounting 4.0.1's WebDAV backup (.pk)."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Optional

BILL_SCHEMA = """
CREATE TABLE BillInfoModel (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT,
    money REAL,
    fee REAL DEFAULT 0,
    time INTEGER,
    shopName TEXT,
    shopItem TEXT,
    remark TEXT,
    tags TEXT,
    app TEXT,
    channel TEXT,
    accountNameFrom TEXT,
    accountNameTo TEXT,
    currency TEXT,
    bookName TEXT,
    state TEXT,
    cateName TEXT,
    ruleName TEXT,
    auto INTEGER DEFAULT 0,
    extendData TEXT,
    groupId INTEGER DEFAULT -1
)
"""

DEFAULT_COLUMNS = [
    "id",
    "type",
    "money",
    "time",
    "shopName",
    "shopItem",
    "remark",
    "tags",
    "app",
    "channel",
    "accountNameFrom",
    "accountNameTo",
    "currency",
    "bookName",
    "state",
    "cateName",
    "ruleName",
]


def build_pk(
    path: str | Path,
    rows: list[dict[str, Any]],
    *,
    index: Optional[dict] = None,
    include_db: bool = True,
    include_index: bool = True,
) -> Path:
    path = Path(path)
    index = index if index is not None else {
        "version": 202,
        "versionName": "4.0.1",
        "packageName": "net.ankio.auto",
        "packageVersion": 401,
    }
    tmp = tempfile.TemporaryDirectory(prefix="make_pk_")
    db_path = Path(tmp.name) / "auto.db"
    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(BILL_SCHEMA)
        for r in rows:
            cols = [c for c in DEFAULT_COLUMNS if c in r]
            extra = [c for c in r if c not in DEFAULT_COLUMNS]
            all_cols = cols + extra
            sql = f"INSERT INTO BillInfoModel({','.join(all_cols)}) VALUES ({','.join('?' for _ in all_cols)})"
            conn.execute(sql, [r[c] for c in all_cols])
        conn.commit()
    finally:
        conn.close()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        if include_index:
            zf.writestr("auto.index", json.dumps(index, ensure_ascii=False))
        if include_db:
            zf.write(db_path, "auto.db")
        zf.writestr("settings.xml", "<map/>")
    tmp.cleanup()
    return path
