"""Download source PDFs into <out>/PDFs/<Regulator>/<YYYY-MM>/."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

from . import http

_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


def safe_name(s: str, limit: int = 110) -> str:
    s = _BAD.sub(" ", s)
    s = " ".join(s.split()).strip(" .")
    return s[:limit].rstrip(" .") or "document"


def target_path(root: Path, row: dict, *, unique: bool = False) -> Path:
    """Where to save an entry's PDF. A title too long for a file name gets a short id at the end, as another long title
    of that day may differ only in the part cut off; `unique` adds it anyway (the plain name is taken)."""
    d = row["date"]
    folder = root / "PDFs" / safe_name(row["regulator"], 30) / (d.strftime("%Y-%m") if d else "undated")
    full = f"{row['ref_no']} {row['title']}" if row["ref_no"] else row["title"]
    name = safe_name(full)
    if unique or name != safe_name(full, len(full) + 1):
        key = row.get("uid") or hashlib.sha1(f"{row.get('url', '')}|{full}".encode()).hexdigest()
        name = f"{safe_name(full, 101)} {key[:8]}"
    return folder / f"{d.isoformat() if d else 'undated'} {name}.pdf"


def download(url: str, dest: Path) -> bool:
    """Returns True if a real PDF was saved (skips if already present)."""
    if dest.exists() and dest.stat().st_size > 0:
        return True
    r = http.get(url, timeout=90)
    if r.status_code != 200 or not r.content[:1024].lstrip().startswith(b"%PDF"):
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    tmp.write_bytes(r.content)
    tmp.replace(dest)
    return True
