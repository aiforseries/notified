from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

APP = "Notified"
LEGACY = "RegWatch"  # the app's name before v0.4


def resource(name: str) -> Path:
    """Path to a file bundled with the package (works inside the PyInstaller exe)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "notified"
    return base / name


def _profile_documents() -> Path:
    return Path(os.environ.get("USERPROFILE", Path.home())) / "Documents"


def documents() -> Path:
    """Where Windows keeps Documents now: OneDrive's folder backup moves it out of the user's profile."""
    if sys.platform == "win32":
        try:
            import ctypes
            import uuid
            fid = (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID("FDD39AD0-238F-46AF-ADB4-6C85480369C7").bytes_le)
            got = ctypes.c_wchar_p()
            ctypes.windll.shell32.SHGetKnownFolderPath.argtypes = (ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p)
            try:
                if ctypes.windll.shell32.SHGetKnownFolderPath(fid, 0, None, ctypes.byref(got)) == 0 and got.value:
                    return Path(got.value)
            finally:
                ctypes.windll.ole32.CoTaskMemFree(got)
        except Exception:  # noqa: BLE001
            pass
    return _profile_documents()


def moved(folder: Path) -> Path:
    """The data folder, or where it went when Documents was moved with it inside. Never away from one that has data."""
    old, now = _profile_documents(), documents()
    if now == old or (folder / "history.db").exists() or not folder.is_relative_to(old):
        return folder
    there = now / folder.relative_to(old)
    return there if (there / "history.db").exists() else folder


def default_output_dir() -> Path:
    for docs in dict.fromkeys((_profile_documents(), documents())):   # wherever there is data already
        for name in (APP, LEGACY):
            if (docs / name / "history.db").exists():
                return docs / name
    docs = documents()
    root = docs if docs.exists() else Path.home()
    if (root / LEGACY).exists() and not (root / APP).exists():
        return root / LEGACY  # keep using an existing folder rather than starting an empty one
    return root / APP


def config_dir() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".config")
    p, old = base / APP, base / LEGACY
    if not p.exists() and old.exists():  # carry settings over from RegWatch
        try:
            shutil.copytree(old, p)
        except OSError:
            pass
    p.mkdir(parents=True, exist_ok=True)
    return p
