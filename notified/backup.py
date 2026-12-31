"""Everything the app knows, in one zip: the history with clients, filings and stamps, the tracker, topic rules, settings,
and the files under Papers.

Saved PDFs of updates are not in it: they can run to gigabytes and are fetched again when opened. A restore checks the
whole file before it touches anything, and first makes a backup of what it is about to replace. Papers are only ever added
by it: none is deleted or overwritten."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import sqlite3
import tempfile
import zipfile
import zlib
from contextlib import closing
from datetime import datetime
from pathlib import Path

from . import __version__, papers as pp
from .clients import Problem
from .runner import TRACKER_NAME, Settings
from .store import Store
from .tagger import RULES_FILE

log = logging.getLogger("notified")

FORMAT = 2   # 1: without papers
DB, SETTINGS, MANIFEST, NOTE = "history.db", "settings.json", "manifest.json", ".tag_rules.shipped"
IN_FOLDER = (TRACKER_NAME, RULES_FILE, NOTE)   # files kept beside the history
ALLOWED = {DB, SETTINGS, MANIFEST, *IN_FOLDER}
MAX_BYTES = 8 * 1024 ** 3
MAX_PAPERS, MAX_FILES = 200 * 1024 ** 3, 200_000
PAPERS = pp.ROOT + "/"
_PACKED = {".pdf", ".zip", ".docx", ".xlsx", ".xlsm", ".pptx", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".mp4", ".7z", ".rar"}   # gain nothing
NOT_OURS = "That file isn't a Notified backup."
DAMAGED = "That backup is damaged, so nothing was changed. Try another copy of it."
# what belongs to this PC rather than to the data
_LOCAL_SETTINGS = ("output_dir", "last_auto_run")


def default_name(now: datetime | None = None) -> str:
    return f"Notified backup {now or datetime.now():%Y-%m-%d %H%M}.zip"


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        while chunk := f.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def _counts(db: Path) -> dict[str, int]:
    with closing(sqlite3.connect(db)) as con:
        have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {k: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] if t in have else 0
                for k, t in (("updates", "items"), ("clients", "clients"), ("stamps", "user_meta"))}


def sizes(out_dir: Path) -> dict:
    """What there is to back up, in bytes: {data, papers, files: how many papers}."""
    size, files = pp.size(out_dir)
    return {"data": sum((out_dir / n).stat().st_size for n in (DB, *IN_FOLDER) if (out_dir / n).exists()), "papers": size, "files": files}


def _pack(z: zipfile.ZipFile, name: str, p: Path) -> dict:
    """Add one paper, and say what was added: a file can be saved again while it is being read."""
    st, h, size = p.stat(), hashlib.sha256(), 0
    when = datetime.fromtimestamp(max(st.st_mtime, 0)).timetuple()[:6]
    info = zipfile.ZipInfo(name, when if 1980 <= when[0] <= 2107 else (1980, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_STORED if p.suffix.lower() in _PACKED else zipfile.ZIP_DEFLATED
    info.external_attr = 0o600 << 16
    try:
        src = open(p, "rb")
    except PermissionError:
        raise Problem(f"{p.name} is open in another program, so it can't be read. Close it there and make the backup again.") from None
    with src, z.open(info, "w", force_zip64=True) as dst:
        while chunk := src.read(1 << 20):
            dst.write(chunk)
            h.update(chunk)
            size += len(chunk)
    return {"sha256": h.hexdigest(), "size": size}


def make(out_dir: Path, settings: Settings, target: Path, papers: bool | set[str] = True) -> dict:
    """Write the backup to `target` (complete or not at all). papers: with the files under Papers, or only these.
    Returns {path, size, clients, updates, stamps, papers: how many files}."""
    out_dir.mkdir(parents=True, exist_ok=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    with tempfile.TemporaryDirectory(prefix="notified-") as tmp:
        t = Path(tmp)
        st = Store(out_dir / DB)   # a consistent copy, even while a fetch is writing
        try:
            with closing(sqlite3.connect(t / DB)) as copy:
                st.db.backup(copy)
        finally:
            st.close()
        (t / SETTINGS).write_text(json.dumps(settings.__dict__, indent=2), encoding="utf-8")
        files = {DB: t / DB, SETTINGS: t / SETTINGS}
        for name in IN_FOLDER:
            if (out_dir / name).exists():
                shutil.copy2(out_dir / name, t / name)
                files[name] = t / name
        counts = _counts(t / DB)
        manifest = {"app": "Notified", "format": FORMAT, "version": __version__, "made": datetime.now().isoformat(timespec="seconds"),
                    **counts, "files": {n: {"sha256": _sha(p), "size": p.stat().st_size, "mtime_ns": p.stat().st_mtime_ns} for n, p in files.items()}}
        try:
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
                for n, p in files.items():
                    z.write(p, n)
                seen: dict[str, str] = {}
                for _ in range(2 if papers else 0):   # again at the end, for what was moved or saved anew while this ran
                    for rel, p in pp.walk(out_dir):
                        # the backup may be saved under Papers itself
                        if PAPERS + rel in manifest["files"] or papers is not True and rel not in papers or p.resolve() == part.resolve():
                            continue
                        if pp.same(rel) in seen:
                            raise Problem(f"Two papers have the same name but for capital letters: {p.name}. Rename one of them and make the backup again.")
                        try:
                            manifest["files"][PAPERS + rel] = _pack(z, PAPERS + rel, p)
                        except FileNotFoundError:   # removed, or being saved
                            continue
                        seen[pp.same(rel)] = rel
                manifest["papers"] = len(seen)
                z.writestr(MANIFEST, json.dumps(manifest, indent=2))
            os.replace(part, target)
        finally:
            part.unlink(missing_ok=True)
    return {"path": str(target), "size": target.stat().st_size, **counts, "papers": manifest["papers"]}


def unpack(path: Path, into: Path) -> dict:
    """Check a backup and unpack it into an empty folder, but for the papers, which are only checked: there can be
    gigabytes of them. Returns its manifest; Problem if anything about it is off. Only the names a backup can have are
    ever written, so an entry can't end up anywhere else."""
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
            names = [i.orig_filename for i in infos]
            if MANIFEST not in names or DB not in names:
                raise Problem(NOT_OURS)
            kept = [n for n in names if n.startswith(PAPERS)]
            if set(names) - ALLOWED - set(kept) or len(names) != len(set(names)) or len({pp.same(n) for n in kept}) != len(kept) or not all(
                    pp.good(n[len(PAPERS):]) for n in kept):
                raise Problem("That backup has files in it that don't belong there, so it was not used.")
            if sum(i.file_size for i in infos if not i.orig_filename.startswith(PAPERS)) > MAX_BYTES or len(kept) > MAX_FILES or (
                    sum(i.file_size for i in infos) > MAX_BYTES + MAX_PAPERS):
                raise Problem("That backup is too large to be one of Notified's.")
            if z.getinfo(MANIFEST).file_size > (1 << 20) + 1000 * len(kept):
                raise Problem(DAMAGED)
            m = json.loads(z.read(MANIFEST))
            if not isinstance(m, dict) or m.get("app") != "Notified" or not isinstance(m.get("files"), dict):
                raise Problem(NOT_OURS)
            if not isinstance(m.get("format"), int) or m["format"] > FORMAT:
                raise Problem("That backup was made by a newer Notified. Update the app first, then restore it.")
            if set(m["files"]) != set(names) - {MANIFEST}:
                raise Problem(DAMAGED)
            for i in infos:
                if i.filename == MANIFEST:
                    continue
                if i.orig_filename.startswith(PAPERS):
                    h = hashlib.sha256()
                    with z.open(i) as src:
                        while chunk := src.read(1 << 20):
                            h.update(chunk)
                    if h.hexdigest() != m["files"][i.orig_filename]["sha256"]:
                        raise Problem(DAMAGED)
                    m["files"][i.orig_filename]["size"] = i.file_size
                    continue
                with z.open(i) as src, open(into / i.orig_filename, "xb") as dst:
                    shutil.copyfileobj(src, dst, 1 << 20)
                if _sha(into / i.orig_filename) != m["files"][i.filename]["sha256"]:
                    raise Problem(DAMAGED)
                ns = int(m["files"][i.filename].get("mtime_ns") or 0)
                if ns > 0:   # the tracker is recognised by its time and size
                    os.utime(into / i.orig_filename, ns=(ns, ns))
        with closing(sqlite3.connect(into / DB)) as con:
            tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if con.execute("PRAGMA quick_check").fetchone()[0] != "ok" or not {"items", "kv", "user_meta"} <= tables:
                raise Problem(DAMAGED)
        if (into / SETTINGS).exists() and not isinstance(json.loads((into / SETTINGS).read_text(encoding="utf-8")), dict):
            raise Problem(DAMAGED)
    except zipfile.BadZipFile:
        raise Problem(DAMAGED if zipfile.is_zipfile(path) else NOT_OURS) from None
    except Problem:
        raise
    except PermissionError:
        raise Problem("That file is open in another program, or can't be read by you.") from None
    except (sqlite3.DatabaseError, ValueError, KeyError, TypeError, EOFError, AttributeError, NotImplementedError, RuntimeError) as e:
        log.warning("backup %s: %s: %s", path, type(e).__name__, e)
        raise Problem(DAMAGED) from None
    except Exception as e:  # noqa: BLE001 - zlib.error, and whatever else a broken file can cause
        if isinstance(e, OSError):
            raise
        log.warning("backup %s: %s: %s", path, type(e).__name__, e)
        raise Problem(DAMAGED) from None
    return m


def look(path: Path) -> dict:
    """What a backup holds, after checking all of it: {made, version, clients, updates, stamps, papers, papersSize}."""
    with tempfile.TemporaryDirectory(prefix="notified-") as tmp:
        m = unpack(path, Path(tmp))
        return {"file": path.name, "made": str(m.get("made") or ""), "version": str(m.get("version") or ""), **_counts(Path(tmp) / DB),
                "papers": sum(n.startswith(PAPERS) for n in m["files"]), "papersSize": sum(f["size"] for n, f in m["files"].items() if n.startswith(PAPERS))}


def _keep_current(out_dir: Path, settings: Settings, replaced: set[str]) -> Path | None:
    """A backup of what is there now, with the papers that will be replaced (the others stay where they are); if the
    history is too damaged for that, plain copies of the files."""
    if not any((out_dir / n).exists() for n in (DB, *IN_FOLDER)):
        return None
    now, n = datetime.now(), 1
    name = default_name(now).replace(".zip", f"{now:%S}")
    while (target := out_dir / "Before restore" / f"{name}{f' {n}' if n > 1 else ''}.zip").exists():   # it may be the one being restored
        n += 1
    try:
        make(out_dir, settings, target, papers=replaced)
        return target
    except (sqlite3.DatabaseError, Problem) as e:
        log.warning("backup before restore: %s", e)
    target = target.with_suffix("")
    target.mkdir(parents=True, exist_ok=True)
    for n in (DB, *IN_FOLDER):
        if (out_dir / n).exists():
            shutil.copy2(out_dir / n, target / n)
    return target


def _fill(live: Path, new: Path):
    """Replace the history's contents in one transaction, so it works while other parts of the app have it open."""
    try:
        with closing(sqlite3.connect(new)) as src, closing(sqlite3.connect(live, timeout=30)) as dst:
            src.backup(dst)
            if dst.execute("PRAGMA quick_check").fetchone()[0] == "ok":
                return
    except sqlite3.OperationalError:   # locked, read-only, disk full: the old contents are still there
        raise
    except sqlite3.DatabaseError as e:
        log.warning("history replaced as a file: %s", e)
    part = live.with_name(live.name + ".part")
    shutil.copyfile(new, part)
    live.with_name(live.name + "-journal").unlink(missing_ok=True)
    os.replace(part, live)


def _papers_in(path: Path, m: dict):
    """The papers of a checked backup, for papers.place()."""
    with zipfile.ZipFile(path) as z:
        for n, f in m["files"].items():
            if n.startswith(PAPERS):
                yield n[len(PAPERS):], lambda n=n: z.open(n), f["sha256"]


def _room(folder: Path, need: int):
    free = shutil.disk_usage(folder).free
    if need > free:
        raise Problem(f"There is not enough room on that disk for the papers: they need {need / 1e9:.1f} GB and {free / 1e9:.1f} GB is free. Nothing was changed.")


def copy_to(out_dir: Path, new_dir: Path):
    """The app's data and papers, copied into a folder that has none. Saved PDFs of updates stay where they are, and are
    still found there."""
    if (new_dir / DB).exists():
        raise Problem("That folder already has Notified data in it. Nothing was copied.")
    new_dir.mkdir(parents=True, exist_ok=True)
    found = pp.walk(out_dir)
    pp.fits(new_dir, (rel for rel, _ in found))
    _room(new_dir, sum(p.stat().st_size for _, p in found))
    placed: tuple = ([], [])
    done: list[Path] = []
    aside: list[tuple[Path, Path]] = []   # an old tracker there would be read as changes just made in Excel
    try:
        placed = pp.place(new_dir, ((rel, lambda p=p: open(p, "rb"), "") for rel, p in found))
        for n in IN_FOLDER:
            there, k = new_dir / n, 1
            if there.exists():
                while (to := there.with_name(f"{there.stem} (found here{f' {k}' if k > 1 else ''}){there.suffix}")).exists():
                    k += 1
                os.replace(there, to)
                aside.append((to, there))
            if (out_dir / n).exists():
                done.append(new_dir / n)
                shutil.copy2(out_dir / n, new_dir / n)
        part = new_dir / (DB + ".part")
        done.append(part)
        with closing(sqlite3.connect(out_dir / DB, timeout=30)) as src, closing(sqlite3.connect(part)) as dst:
            src.backup(dst)
        os.replace(part, new_dir / DB)
    except BaseException:
        for p in done:
            p.unlink(missing_ok=True)
        for to, there in aside:
            os.replace(to, there)
        pp.unplace(*placed)
        raise


def check_folder(new_dir: Path):
    """Problem unless the app can keep its data in this folder. Nothing is left behind in one that has none yet."""
    fresh, made = not (new_dir / DB).exists(), not new_dir.exists()
    fine = False
    try:
        new_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=new_dir):   # the tracker and PDFs go beside the history
            pass
        st = Store(new_dir / DB)
        try:
            st.db.execute("BEGIN IMMEDIATE")
            st.db.rollback()
        finally:
            st.close()
        fine = True
    except (OSError, sqlite3.OperationalError) as e:
        log.warning("folder %s: %s", new_dir, e)
        raise Problem("Notified can't save in that folder. Choose one you can write to, such as a folder in Documents.") from None
    except sqlite3.DatabaseError as e:
        log.warning("folder %s: %s", new_dir, e)
        raise Problem("The Notified data in that folder is damaged, so it can't be opened. Choose another folder.") from None
    finally:
        try:
            for n in (DB, DB + "-wal", DB + "-shm") if fresh else ():
                (new_dir / n).unlink(missing_ok=True)
            if made and not fine:
                new_dir.rmdir()
        except OSError:
            pass


def restore(path: Path, out_dir: Path, settings: Settings) -> dict:
    """Put a backup in place of what is there. Returns {kept: where the replaced data went, settings: the new ones}.
    If a file can't be replaced, everything is put back as it was."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="notified-") as tmp:
        new, old = Path(tmp) / "new", Path(tmp) / "old"
        new.mkdir()
        old.mkdir()
        m = unpack(path, new)
        want = {n[len(PAPERS):]: f for n, f in m["files"].items() if n.startswith(PAPERS)}
        pp.fits(out_dir, want)
        have = {rel: p for rel in want if (p := pp.locate(out_dir, rel)).is_file()}
        replaced = {rel for rel, p in have.items() if p.stat().st_size != want[rel]["size"] or pp.known(p) != want[rel]["sha256"]}
        _room(out_dir, sum(f["size"] for rel, f in want.items() if rel not in have or rel in replaced) + sum(have[rel].stat().st_size for rel in replaced))
        kept = _keep_current(out_dir, settings, replaced)
        swapped: list[str] = []
        placed: tuple = ([], [])
        try:
            placed = pp.place(out_dir, _papers_in(path, m))
            for n in IN_FOLDER:
                if (out_dir / n).exists():
                    shutil.copy2(out_dir / n, old / n)
                if (new / n).exists() or (out_dir / n).exists():
                    swapped.append(n)
                    _swap(new / n, out_dir / n)
            _fill(out_dir / DB, new / DB)
        except (OSError, sqlite3.Error, Problem, zipfile.BadZipFile, zlib.error) as e:
            pp.unplace(*placed)
            for n in swapped:
                try:
                    _swap(old / n, out_dir / n)
                except OSError:
                    log.exception("could not put back %s", n)
            if isinstance(e, Problem):
                raise
            if isinstance(e, PermissionError):
                log.warning("restore: %s", e)
                name = Path(e.filename2 or e.filename or "").name.removesuffix(".part")
                raise Problem("The tracker is open in Excel. Close it there and restore again. Nothing was changed." if name == TRACKER_NAME else
                              f"{name or 'A file'} is in use by another program. Close it there and restore again. Nothing was changed.") from None
            log.exception("restore failed")
            raise Problem(f"The backup could not be put in place, so nothing was changed ({e}).") from None
        st = Store(out_dir / DB)   # adds whatever tables an older backup doesn't have
        st.close()
        merged = settings.__dict__.copy()
        if (new / SETTINGS).exists():
            got = json.loads((new / SETTINGS).read_text(encoding="utf-8"))
            merged.update({k: v for k, v in got.items()
                           if k in merged and k not in _LOCAL_SETTINGS and type(v) is type(merged[k])})
        return {"kept": str(kept) if kept else "", "settings": Settings(**merged)}


def _swap(src: Path, dst: Path):
    """dst becomes a copy of src, or goes when there is no src."""
    if not src.exists():
        dst.unlink(missing_ok=True)
        return
    part = dst.with_name(dst.name + ".part")
    try:
        shutil.copy2(src, part)
        os.replace(part, dst)
    finally:
        part.unlink(missing_ok=True)
