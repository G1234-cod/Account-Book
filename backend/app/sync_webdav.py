from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Optional
from urllib.parse import unquote, urljoin, urlparse

import httpx

PK_RE = re.compile(r"_(\d{13})\.pk$", re.IGNORECASE)


class WebDavError(Exception):
    pass


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def list_pk_files(xml_text: str, base_url: str) -> list[tuple[str, str, int]]:
    """Parse PROPFIND XML. Returns list of (filename, href, timestamp_ms)."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise WebDavError(f"WEBDAV_BAD_XML: {exc}")
    items: list[tuple[str, str, int]] = []
    for el in root.iter():
        if _local(el.tag) != "response":
            continue
        href = ""
        for child in el.iter():
            if _local(child.tag) == "href" and child.text:
                href = child.text.strip()
                break
        if not href:
            continue
        path = unquote(urlparse(href).path)
        filename = path.rstrip("/").rsplit("/", 1)[-1]
        if not filename.lower().endswith(".pk"):
            continue
        m = PK_RE.search(filename)
        ts = int(m.group(1)) if m else 0
        items.append((filename, href, ts))
    return items


class WebDavClient:
    def __init__(self, url: str, username: str, password: str, remote_dir: str = "AutoAccounting", timeout: float = 20.0):
        self.base_url = (url or "").rstrip("/")
        self.remote_dir = remote_dir.strip("/") or "AutoAccounting"
        self.auth = (username or "", password or "")
        self.timeout = timeout

    @property
    def dir_url(self) -> str:
        return f"{self.base_url}/{self.remote_dir}/"

    def _request(self, method: str, url: str, **kwargs) -> httpx.Response:
        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                resp = client.request(method, url, auth=self.auth, **kwargs)
        except httpx.HTTPError as exc:
            raise WebDavError(f"WEBDAV_UNAVAILABLE: {exc}")
        return resp

    def latest_pk(self) -> tuple[str, str, bytes]:
        headers = {
            "Depth": "1",
            "Content-Type": "application/xml; charset=utf-8",
        }
        body = (
            '<?xml version="1.0" encoding="utf-8"?>'
            '<d:propfind xmlns:d="DAV:"><d:prop><d:getlastmodified/><d:getcontentlength/></d:prop></d:propfind>'
        ).encode("utf-8")
        resp = self._request("PROPFIND", self.dir_url, headers=headers, content=body)
        if resp.status_code not in (200, 207):
            raise WebDavError(f"WEBDAV_UNAVAILABLE: HTTP {resp.status_code}")
        items = list_pk_files(resp.text, self.base_url)
        if not items:
            raise WebDavError("WEBDAV_NO_BACKUP: no .pk file found")
        # choose latest by 13-digit timestamp in filename; fallback lexicographic name
        filename, href, _ts = max(items, key=lambda x: (x[2], x[0]))
        download_url = urljoin(self.dir_url, href) if not href.startswith(("http://", "https://")) else href
        dl = self._request("GET", download_url)
        if dl.status_code != 200:
            raise WebDavError(f"WEBDAV_UNAVAILABLE: HTTP {dl.status_code}")
        return filename, download_url, dl.content
