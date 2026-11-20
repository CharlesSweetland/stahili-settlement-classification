"""Download helpers. Everything lands in data/raw, once."""
from __future__ import annotations

import json
import shutil
import urllib.request
from pathlib import Path

from .config import RAW

UA = {"User-Agent": "settlement-classification/1.0 (+open methodology)"}


def download(url: str, dest: Path | None = None, *, quiet: bool = False) -> Path:
    """Fetch `url` into data/raw (or `dest`) unless it is already there."""
    dest = dest or RAW / url.rsplit("/", 1)[-1]
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=900) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, length=1 << 20)
    tmp.replace(dest)
    if not quiet:
        print(f"  downloaded {dest.name} ({dest.stat().st_size / 1e6:.1f} MB)", flush=True)
    return dest


def fetch_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.load(r)
