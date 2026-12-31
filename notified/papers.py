"""The files of a job: <output folder>/Papers/<client>/<job>/file.

They are ordinary files that the user can open, move or change without the app. They are copied in, never overwritten and
never deleted: what is taken off a job goes to Papers/Removed. The database keeps each path relative to Papers, with "/"."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import threading
import unicodedata
from pathlib import Path

from .clients import Problem

log = logging.getLogger("notified")

ROOT, REMOVED = "Papers", "Removed"
MAX_PATH = 240       # of the whole path; Windows and Office give up a little above that
_ROOM = 45           # kept free in it for "Removed/", or "Reply pack 2026-12-31 (2)/01 "
MAX_NAME = 110
_BAD = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_HIDDEN = re.compile("[\u200b\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")   # can make "exe.pdf" out of "fdp.exe"
_RESERVED = re.compile(r"(?:con|prn|aux|nul|conin\$|conout\$|(?:com|lpt)[0-9¹²³])\s*(?:\..*)?", re.I)
# a GSTIN has a shape of its own; a PAN with something right beside it only counts between the words it is found with
_PRIVATE = re.compile(r"\d{2}[A-Z]{4}[A-Z0-9]\d{4}[A-Z][0-9A-Z]{3}|(?:(?<![A-Z0-9])|(?<=PAN)|(?<=GSTIN))[A-Z]{5}\d{4}[A-Z](?=[AF]Y|20\d\d|(?![A-Z0-9]))", re.I)
_TOO_LONG = "The path of the app's folder is too long to keep papers in it. Choose a shorter one under Settings."
PROGRAMS = set("ade adp app appref-ms bat chm cmd com cpl diagcab dll exe gadget hta inf iso img jar js jse lnk mht mhtml msc msi msix msp mst "
               "pif ps1 ps1xml psc1 psm1 py pyw reg scf scr settingcontent-ms sct shb sys url vb vbe vbs vhd vhdx ws wsc wsf wsh xll".split())
_seen: dict[tuple, str] = {}   # (path, size, time) -> fingerprint, so that a job of large files opens quickly
_seen_lock = threading.Lock()


def root(out: Path) -> Path:
    return out / ROOT


def scrub(s: str) -> str:
    """Without any PAN or GSTIN: portals put them in the names of their files."""
    return _PRIVATE.sub(" ", s)


def _size(s: str) -> int:
    return len(s.encode("utf-16-le", "surrogatepass")) // 2   # as Windows counts


def _cut(s: str, limit: int) -> str:
    while _size(s) > limit:
        s = s[:-1]
    return s.rstrip(" .\u200d\u200c")


def safe(name: str, limit: int = MAX_NAME, default: str = "Paper") -> str:
    """A name that Windows takes for a file or folder."""
    s = scrub(_HIDDEN.sub("", unicodedata.normalize("NFC", re.sub(r"\s+", " ", str(name or "")))))
    s = "".join(c for c in _BAD.sub("-", s) if not 0xD800 <= ord(c) < 0xE000)
    s = _cut(" ".join(s.split()).strip(" ._-~"), limit)
    if _RESERVED.fullmatch(s):
        s = _cut(f"{default} {s}", limit)
    return s or default


def split(name: str) -> tuple[str, str]:
    """("Bank statement", ".pdf") from a file name or path as a page or dialog gives it."""
    name = re.split(r"[\\/]", str(name or ""))[-1].strip().rstrip(".")
    stem, dot, ext = name.rpartition(".")
    return (stem, f".{ext.lower()}") if dot and stem and re.fullmatch(r"[A-Za-z0-9-]{1,16}", ext) else (name, "")


def is_program(name: str) -> bool:
    return split(name)[1][1:] in PROGRAMS


def good(rel: str) -> bool:
    """Whether a stored or packed path can only mean a file inside Papers, on any computer."""
    return isinstance(rel, str) and 0 < len(rel) < 400 and all(
        p and not _BAD.search(p) and p == p.rstrip(" .") and not _RESERVED.fullmatch(p) for p in rel.split("/"))


def locate(out: Path, rel: str) -> Path:
    """The file a row points to. Problem if that would be outside Papers, by its name or through a link."""
    p = root(out) / rel if good(rel) else None
    if not p or not p.resolve().is_relative_to(root(out).resolve()):
        raise Problem("That file is not in the Papers folder, so it was left alone.")
    return p


def same(rel: str) -> str:
    """What two paths have in common when Windows takes them for one: capitals don't count, but "ß" is not "ss"."""
    return "".join(c.upper() if len(c.upper()) == 1 else c for c in rel)


def fits(out: Path, rels):
    """Problem when one of these stored paths would be longer in this folder than Windows can open."""
    if max((_size(str(root(out).absolute() / rel)) for rel in rels), default=0) > 259:
        raise Problem(_TOO_LONG)


def there(p: Path) -> bool:
    return os.path.lexists(p)


def folder_for(out: Path, client: str, title: str, mine: str, used: set[str]) -> str:
    """A new folder for a job, "client/job". mine: the client's own folder if it has one. used: folders of clients and
    jobs that are taken though there may be nothing on the disk yet. Two names can differ only in what a folder can't show."""
    used = {u.casefold() for u in used} | {REMOVED.casefold()}
    room = MAX_PATH - _ROOM - _size(str(root(out).absolute())) - 2
    if room < 60:
        raise Problem(_TOO_LONG)

    def first_free(parent: str, name: str) -> str:
        n = 1
        while True:
            rel = parent + name + (f" ({n})" if n > 1 else "")
            if rel.casefold() not in used and not there(root(out) / rel) and not there(root(out) / REMOVED / rel):
                return rel
            n += 1
    if not mine:
        mine = first_free("", safe(client, min(40, room // 4), "Client"))
    return first_free(mine + "/", safe(title, min(50, room // 3), "Notice"))


def _free(out: Path, folder: str, stem: str, ext: str) -> str:
    """The path in a folder for a new file. A name that was removed from there is not used again, so that it can come back."""
    limit = min(MAX_NAME, MAX_PATH - _ROOM - _size(str((root(out) / folder).absolute())) - 1) - len(ext)
    if limit < 8:
        raise Problem(_TOO_LONG)
    stem, n = safe(stem, limit), 1
    while True:
        more = f" ({n})" if n > 1 else ""
        rel = f"{folder}/{_cut(stem, limit - len(more))}{more}{ext}"
        if not there(root(out) / rel) and not there(root(out) / REMOVED / rel):
            return rel
        n += 1


def reserve(out: Path, folder: str, stem: str, ext: str = "") -> tuple[str, Path]:
    """(stored path, path) for a new file that the caller writes. The folder is made."""
    rel = _free(out, folder, stem, ext)
    p = locate(out, rel)
    p.parent.mkdir(parents=True, exist_ok=True)
    return rel, p


def sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def known(p: Path) -> str:
    """sha(), but only once for a file that has not changed since."""
    s = p.stat()
    key = (str(p), s.st_size, s.st_mtime_ns)
    with _seen_lock:
        got = _seen.get(key)
    if not got:
        got = sha(p)
        with _seen_lock:
            if len(_seen) > 5000:
                _seen.clear()
            _seen[key] = got
    return got


def add(out: Path, folder: str, stem: str, ext: str, source: bytes | Path) -> dict:
    """Copy a file in, complete or not at all. Returns the row's {file, size, sha}."""
    if ext[1:] in PROGRAMS:
        raise Problem("That is a program, not a paper, so it was not added.")
    rel, p = reserve(out, folder, stem, ext)
    part, h, size = p.with_name(f"~{hashlib.sha1(p.name.encode('utf-8', 'replace')).hexdigest()[:12]}.part"), hashlib.sha256(), 0
    try:
        with open(part, "wb") as dst:
            if isinstance(source, bytes):
                dst.write(source)
                h.update(source)
                size = len(source)
            else:
                try:
                    src = open(source, "rb")
                except PermissionError:
                    raise Problem(f"{safe(source.name)} can't be read. Close it if it is open in another program, then try again.") from None
                with src:
                    while chunk := src.read(1 << 20):
                        dst.write(chunk)
                        h.update(chunk)
                        size += len(chunk)
        if not isinstance(source, bytes):
            try:
                shutil.copystat(source, part)
                os.chmod(part, 0o666)   # read-only files from a CD or an email can't be moved later
            except OSError:
                pass
        os.rename(part, p)
    finally:
        part.unlink(missing_ok=True)
    return {"file": rel, "size": size, "sha": h.hexdigest()}


def move(out: Path, rel: str, to: str):
    a, b = locate(out, rel), locate(out, to)
    if there(b):
        raise Problem(f"There is another file called {b.name} in the folder now. Move it away first.")
    b.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(a, b)
    except PermissionError:
        raise Problem(f"{a.name} is open in another program. Close it there and try again.") from None


def remove(out: Path, rel: str) -> str:
    """Move a file to Papers/Removed. Returns where it is now, or "" if it was gone already."""
    if not there(locate(out, rel)):
        return ""
    folder, _, name = f"{REMOVED}/{rel}".rpartition("/")
    stem, ext = split(name)
    to, n = f"{folder}/{name}", 1
    while there(root(out) / to):
        n += 1
        to = f"{folder}/{stem} ({n}){ext}"
    move(out, rel, to)
    return to


def take_back(out: Path, moves: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Undo what was done to files: ("", path) is one that was added, (now, before) one that was moved. All or nothing.
    Returns what was moved, in the same form, so that this too can be taken back."""
    done: list[tuple[str, str]] = []
    try:
        for now, before in reversed(moves):
            if not now:
                gone = remove(out, before)
                if gone:
                    done.append((gone, before))
            elif there(locate(out, now)):
                move(out, now, before)
                done.append((before, now))
    except BaseException:
        put_back(out, done)
        raise
    return done


def put_back(out: Path, done: list[tuple[str, str]]):
    for now, before in reversed(done):
        try:
            move(out, now, before)
        except (OSError, Problem):
            log.exception("a paper could not be put back")


def abandon(out: Path, moves: list[tuple[str, str]]):
    """The same after a failure, before anyone has seen the files: what was just copied in is deleted again."""
    for now, before in reversed(moves):
        if now:
            put_back(out, [(now, before)])
        else:
            try:
                locate(out, before).unlink(missing_ok=True)
            except OSError:
                log.exception("a paper could not be taken away again")


def status(out: Path, row: dict) -> str:
    """"ok", "missing" or "changed" since it was added; "" for a line without a file."""
    if not row["file"]:
        return ""
    try:
        p = locate(out, row["file"])
        s = p.stat()
    except (Problem, OSError):
        return "missing"
    if s.st_size != row["size"]:
        return "changed"
    try:
        return "ok" if known(p) == row["sha"] else "changed"
    except OSError:   # another program holds it: it is there, and as long as it was
        return "ok"


def walk(out: Path) -> list[tuple[str, Path]]:
    """Every file under Papers, as (stored path, path). Links are not followed: they can lead anywhere, or round in circles."""
    top, found = root(out), []
    is_junction = getattr(os.path, "isjunction", lambda p: False)

    def failed(e: OSError):   # a folder that can't be read must not be missing from a backup without a word
        raise e
    for here, dirs, files in os.walk(top, onerror=failed if top.exists() else None):
        h = Path(here)
        dirs[:] = sorted(d for d in dirs if not (h / d).is_symlink() and not is_junction(h / d))
        for n in sorted(files):
            p = h / n
            rel = p.relative_to(top).as_posix()
            if p.is_symlink() or n.startswith("~") and n.endswith(".part") or n.startswith("~$"):   # ours, or Office's lock
                continue
            if good(rel):
                found.append((rel, p))
            else:
                log.warning("a file under Papers has a name that can't be kept")
    return found


def size(out: Path) -> tuple[int, int]:
    """(bytes, files) under Papers."""
    got = [p.stat().st_size for _, p in walk(out)]
    return sum(got), len(got)


def place(out: Path, items) -> tuple[list[Path], list[tuple[Path, Path]]]:
    """Put files from a backup or another folder under Papers: (stored path, function that opens it, fingerprint or "").
    A file that is there already and the same is left; a different one of the same name is kept beside it. Returns
    (files added, files renamed as (now, before)) for unplace(). If one can't be placed, all are taken away again."""
    added: list[Path] = []
    aside: list[tuple[Path, Path]] = []
    try:
        for rel, opener, want in items:
            p = locate(out, rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            part, h = p.with_name(f"~{hashlib.sha1(p.name.encode()).hexdigest()[:12]}.part"), hashlib.sha256()
            if want and p.is_file() and known(p) == want:
                continue
            try:
                with opener() as src, open(part, "wb") as dst:
                    while chunk := src.read(1 << 20):
                        dst.write(chunk)
                        h.update(chunk)
                if want and h.hexdigest() != want:
                    raise Problem("That backup is damaged, so nothing was changed. Try another copy of it.")
                if there(p):
                    if p.is_file() and sha(p) == h.hexdigest():
                        continue
                    stem, ext = split(p.name)
                    n = 1
                    while there(to := p.with_name(f"{stem} (found here{f' {n}' if n > 1 else ''}){ext}")):
                        n += 1
                    try:
                        os.rename(p, to)
                    except PermissionError:
                        raise Problem(f"{p.name} is in use by another program. Close it there and try again. Nothing was changed.") from None
                    aside.append((to, p))
                os.rename(part, p)
                added.append(p)
            finally:
                part.unlink(missing_ok=True)
    except BaseException:
        unplace(added, aside)
        raise
    return added, aside


def unplace(added: list[Path], aside: list[tuple[Path, Path]]):
    for p in reversed(added):
        try:
            p.unlink(missing_ok=True)
        except OSError:
            log.exception("a paper could not be taken away again")
    for now, before in reversed(aside):
        try:
            os.rename(now, before)
        except OSError:
            log.exception("a paper could not be put back")
