"""Tests for backup and restore, and for moving between v0.6 and this version.
Run: python tests/test_backup.py  (no network, no window; the check against the released code needs git)"""
from __future__ import annotations

import io
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import threading
import zipfile
from contextlib import contextmanager
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

from test_clients import Dialogs, GST, with_updates  # noqa: E402
from test_filings import bad, client, make_api, ok  # noqa: E402

from notified import backup  # noqa: E402
from notified.runner import TRACKER_NAME, Settings, rewrite_tracker  # noqa: E402
from notified.sources import all_sources  # noqa: E402
from notified.store import CLIENT_TABLES  # noqa: E402

T = date.today()


def full_api():
    api = with_updates()
    cid = client(api, "Astra Components Ltd", "listed", gst="yes")
    ok(api.match(cid, GST.uid, "yes"))
    ok(api.add_event(cid, "director", T.isoformat(), {"kmp": True}))
    ok(api.save_firm({"name": "Sample & Associates"}))
    api.save_meta(GST.uid, "Relevant - action needed", "Ravi", "note")
    rewrite_tracker(api._out())
    return api, cid


def save_to(api, path) -> Path:
    api._window = Dialogs(str(path))
    return Path(ok(api.backup())["path"])


def dump(api) -> dict:
    db = sqlite3.connect(api._out() / "history.db")
    out = {t: db.execute(f"SELECT * FROM {t}").fetchall() for t in (*CLIENT_TABLES, "items", "user_meta", "user_extra", "kv", "tracker_seen")}
    db.close()
    return out


def test_round_trip():
    api, cid = full_api()
    z = save_to(api, Path(tempfile.mkdtemp()) / "copy")
    assert z.name == "copy.zip" and set(zipfile.ZipFile(z).namelist()) >= {"manifest.json", "history.db", "settings.json", TRACKER_NAME, "tag_rules.json"}
    was, page = dump(api), ok(api.client(cid))
    tracker = (api._out() / TRACKER_NAME).read_bytes()
    # things change, and then the backup is put back
    d = ok(api.delete_client(cid))
    client(api, "Later Pvt Ltd")
    api.save_meta(GST.uid, "", "", "changed")
    rewrite_tracker(api._out())
    api.set_setting("theme", "dark")
    api._window = Dialogs((str(z),))
    r = ok(api.restore_pick())
    assert r["info"]["clients"] == 1 and r["info"]["updates"] == 7 and r["info"]["made"]
    k = ok(api.restore(r["token"]))
    assert dump(api) == was and ok(api.client(cid)) == page and (api._out() / TRACKER_NAME).read_bytes() == tracker
    assert api._s.theme == "system" == Settings.load().theme and Settings.load().output_dir == api._s.output_dir
    api.results(scope="all")
    assert dump(api) == was     # the tracker that came back is not taken for new edits
    bad(api.undo(d["undo"]), "no longer")     # tokens from before belong to other data
    bad(api.restore(r["token"]), "again")
    # what it replaced can be restored in turn
    kept = Path(k["kept"])
    assert kept.parent == api._out() / "Before restore"
    api._window = Dialogs((str(kept),))
    ok(api.restore(ok(api.restore_pick())["token"]))
    assert [c["name"] for c in ok(api.clients())["clients"]] == ["Later Pvt Ltd"] and api._s.theme == "dark"


def test_other_computer():
    """The folder and the last check belong to the PC, not to the backup."""
    api, _ = full_api()
    z = save_to(api, Path(tempfile.mkdtemp()) / "b.zip")
    new = make_api()
    out = new._s.output_dir
    new._window = Dialogs((str(z),))
    assert ok(new.restore(ok(new.restore_pick())["token"]))["kept"] == ""     # there was nothing to keep
    assert new._s.output_dir == out != api._s.output_dir and len(ok(new.clients())["clients"]) == 1
    assert sorted(p.name for p in Path(out).iterdir()) == sorted([".tag_rules.shipped", TRACKER_NAME, "history.db", "tag_rules.json"])


def rebuilt(src: Path, change) -> Path:
    """A copy of a backup after change({name: bytes}) -> [(name, bytes)]."""
    with zipfile.ZipFile(src) as z:
        files = {n: z.read(n) for n in z.namelist()}
    out = Path(tempfile.mkdtemp()) / "changed.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in change(files):
            z.writestr(n, b)
    return out


def with_manifest(entries: dict, **more) -> dict:
    m = {**json.loads(entries["manifest.json"]), **more}
    return {**entries, "manifest.json": json.dumps(m).encode()}


def test_bad_backups_change_nothing():
    api, _ = full_api()
    folder = Path(tempfile.mkdtemp())
    z = save_to(api, folder / "good.zip")
    was, files = dump(api), sorted(p.name for p in api._out().iterdir())
    cut = folder / "cut.zip"
    cut.write_bytes(z.read_bytes()[: z.stat().st_size // 2])
    flipped = bytearray(z.read_bytes())
    at = z.stat().st_size // 3
    flipped[at:at + 64] = bytes(64)
    (folder / "flipped.zip").write_bytes(flipped)
    (folder / "text.zip").write_text("hello")
    (folder / "empty.zip").write_bytes(b"")
    evil = [rebuilt(z, lambda f, n=n: [*f.items(), (n, b"x")]) for n in (
        "../evil.txt", "..\\evil.txt", "/tmp/evil.txt", "C:\\evil.txt", "sub/history.db", "evil.exe", "history.db\x00.exe", "a/../../evil.txt")]
    other_db = folder / "x.db"
    sqlite3.connect(other_db).execute("CREATE TABLE t (a)")
    swapped = rebuilt(z, lambda f: {**f, "history.db": other_db.read_bytes()}.items())            # not what the manifest lists
    import hashlib
    raw = other_db.read_bytes()

    def fake(f):
        m = json.loads(f["manifest.json"])
        m["files"]["history.db"] = {"sha256": hashlib.sha256(raw).hexdigest()}
        return {**f, "history.db": raw, "manifest.json": json.dumps(m).encode()}.items()
    cases = [cut, folder / "flipped.zip", folder / "text.zip", folder / "empty.zip", folder / "none.zip", *evil, swapped, rebuilt(z, fake),
             rebuilt(z, lambda f: [(n, b) for n, b in f.items() if n != "manifest.json"]), rebuilt(z, lambda f: [(n, b) for n, b in f.items() if n != "history.db"]),
             rebuilt(z, lambda f: [(n, b) for n, b in f.items() if n != "settings.json"]), rebuilt(z, lambda f: with_manifest(f, app="Other").items()),
             rebuilt(z, lambda f: {**f, "manifest.json": b"[]"}.items()), rebuilt(z, lambda f: {**f, "manifest.json": b"{"}.items()), rebuilt(z, lambda f: with_manifest(f, files=[]).items())]
    for p in cases:
        api._window = Dialogs((str(p),))
        bad(api.restore_pick())
        token = api._keep(api._restores, p)      # even when it is swapped between picking and restoring
        bad(api.restore(token))
        assert dump(api) == was and sorted(x.name for x in api._out().iterdir()) == files, p
    api._window = Dialogs((str(rebuilt(z, lambda f: with_manifest(f, format=3).items())),))
    bad(api.restore_pick(), "newer")
    assert not list(Path(tempfile.gettempdir()).glob("evil*")) and not Path("/tmp/evil.txt").exists() and not list(api._out().parent.glob("evil*"))


@contextmanager
def watched_connections():
    """Every sqlite3 connection opened meanwhile."""
    real, opened = sqlite3.connect, []
    sqlite3.connect = lambda *a, **k: opened.append(real(*a, **k)) or opened[-1]
    try:
        yield opened
    finally:
        sqlite3.connect = real


def closed(db) -> bool:
    try:
        db.total_changes  # noqa: B018
    except sqlite3.ProgrammingError:
        return True
    return False


def test_damaged_history_can_be_replaced():
    api, cid = full_api()
    z = save_to(api, Path(tempfile.mkdtemp()) / "b.zip")
    live = api._out() / "history.db"
    live.write_bytes(b"this is no database, whatever its name says" * 200)
    api._cat = None
    with watched_connections() as opened:
        bad(api.clients(), "damaged")
    assert opened and all(closed(db) for db in opened)   # Windows won't replace a file that is still open
    api._window = Dialogs((str(z),))
    k = ok(api.restore(ok(api.restore_pick())["token"]))
    assert len(ok(api.clients())["clients"]) == 1 and (Path(k["kept"]) / "history.db").read_bytes().startswith(b"this is no database")


def test_blocked_file_puts_everything_back():
    api, _ = full_api()
    z = save_to(api, Path(tempfile.mkdtemp()) / "b.zip")
    client(api, "Later Pvt Ltd")
    rewrite_tracker(api._out())
    was, tracker = dump(api), (api._out() / TRACKER_NAME).read_bytes()
    real = backup._swap
    for name in (TRACKER_NAME, "tag_rules.json"):
        def blocked(src, dst, name=name, hit=[]):  # noqa: B006
            if dst.name == name and not hit:
                hit.append(1)
                raise PermissionError(13, "in use", str(dst))
            real(src, dst)
        backup._swap = blocked
        try:
            bad(api.restore(api._keep(api._restores, z)), "open in Excel" if name == TRACKER_NAME else f"{name} is in use")
        finally:
            backup._swap = real
        assert dump(api) == was and (api._out() / TRACKER_NAME).read_bytes() == tracker
    fill, backup._fill = backup._fill, lambda *a: (_ for _ in ()).throw(sqlite3.OperationalError("disk full"))
    try:
        bad(api.restore(api._keep(api._restores, z)))
    finally:
        backup._fill = fill
    assert dump(api) == was and (api._out() / TRACKER_NAME).read_bytes() == tracker


def test_not_while_fetching():
    api, _ = full_api()
    z = save_to(api, Path(tempfile.mkdtemp()) / "b.zip")
    token = api._keep(api._restores, z)
    api._running = True
    bad(api.restore(token), "fetched")
    api._running = False
    ok(api.restore(token))
    assert api._running is False


def test_backup_while_others_write():
    api, cid = full_api()
    stop, errors = threading.Event(), []

    def work():
        n = 0
        while not stop.is_set():
            n += 1
            r = api.save_client({"id": cid, "notes": str(n)})
            if not r["ok"]:
                errors.append(r)
    t = threading.Thread(target=work)
    t.start()
    try:
        for n in range(3):
            z = save_to(api, Path(tempfile.mkdtemp()) / f"{n}.zip")
            assert backup.look(z)["clients"] == 1
    finally:
        stop.set()
        t.join()
    assert not errors


OLD_READS = """
import sys, json
from datetime import date
from pathlib import Path
from notified import __version__, webapp
from notified.store import Store
from notified.runner import Settings
s = Settings(); s.output_dir = sys.argv[1]; s.save()
api = webapp.Api()
rows = api.results(scope="all")["rows"]
if sys.argv[2] == "write":
    api.save_meta(rows[0]["uid"], "Reviewed / noted", "Old", "from the old version")
print(json.dumps([__version__, len(rows), len(api.deadlines()["rows"])]))
"""


def old_code() -> Path | None:
    """The code as committed in v0.6.0, unpacked in a folder of its own."""
    for ref in ("09f6317", "v0.6.0"):
        got = subprocess.run(["git", "archive", ref, "notified"], cwd=ROOT, capture_output=True)
        if got.returncode == 0:
            into = Path(tempfile.mkdtemp())
            with tarfile.open(fileobj=io.BytesIO(got.stdout)) as t:
                t.extractall(into, filter="data")
            return into
    return None


def test_v06_database_both_ways():
    old = old_code()
    if not old:
        print("    (skipped: the v0.6 code is not in this copy of the repository)")
        return

    def run_old(folder: Path, mode="read") -> list:
        env = {**os.environ, "LOCALAPPDATA": tempfile.mkdtemp(), "PYTHONPATH": str(old), "PYTHONUTF8": "1"}
        got = subprocess.run([sys.executable, "-c", OLD_READS, str(folder), mode], cwd=old, env=env, capture_output=True, text=True, timeout=120)
        assert got.returncode == 0, got.stderr
        return json.loads(got.stdout.splitlines()[-1])
    api = with_updates()
    db = api._out() / "history.db"
    # a database as v0.6 leaves it: without the new tables
    con = sqlite3.connect(db)
    for t in CLIENT_TABLES:
        con.execute(f"DROP TABLE {t}")
    con.commit()
    con.close()
    version, n, _ = run_old(api._out(), "write")
    assert version == "0.6.0" and n == 7
    con = sqlite3.connect(db)
    schema = dict(con.execute("SELECT name, sql FROM sqlite_master WHERE type='table'"))
    con.close()
    assert not set(CLIENT_TABLES) & set(schema)
    # this version adds its tables and leaves every old one exactly as it was
    cid = client(api, "Astra Components Ltd", "listed", gst="yes")
    e = ok(api.add_event(cid, "director", T.isoformat(), {"kmp": False}))
    ok(api.set_filing(cid, e["filings"][0]["key"], {"state": "filed", "ack": "S1"}))
    con = sqlite3.connect(db)
    now = dict(con.execute("SELECT name, sql FROM sqlite_master WHERE type='table'"))
    con.close()
    assert {k: now[k] for k in schema} == schema and set(CLIENT_TABLES) <= set(now)
    assert any(r["notes"] == "from the old version" for r in api.results(scope="all")["rows"])
    page = ok(api.client(cid))
    # the old version still opens and writes it, and nothing of ours is lost
    assert run_old(api._out(), "write")[1] == n
    api._cat = None
    assert ok(api.client(cid))["filings"] == page["filings"] and ok(api.client(cid))["client"] == page["client"]
    shutil.rmtree(old, ignore_errors=True)


def test_another_folder():
    """The data goes along when asked, stays where it was, and nothing of the old folder is remembered."""
    api, cid = full_api()
    old, new, empty = api._out(), Path(tempfile.mkdtemp()) / "new", Path(tempfile.mkdtemp())
    undo = ok(api.set_filing(cid, ok(api.client(cid))["filings"][0]["key"], {"note": "x"}))["undo"]
    was = dump(api)
    api._window = Dialogs((str(empty),))
    look = api.pick_folder()
    assert look["here"] and not look["there"] and not look["same"] and api._out() == old   # nothing changes by looking
    ok(api.use_folder(str(new), True))
    assert api._out() == new and dump(api) == was and (new / TRACKER_NAME).exists() and (old / "history.db").exists()
    bad(api.undo(undo))
    ok(api.use_folder(str(empty)))
    assert ok(api.clients())["clients"] == []
    bad(api.use_folder(str(new), True), "already has")
    assert api._out() == empty
    ok(api.use_folder(str(old)))
    assert len(ok(api.clients())["clients"]) == 1


def test_settings_that_cannot_be_saved_after_a_restore():
    api, cid = full_api()
    z = save_to(api, Path(tempfile.mkdtemp()) / "copy")
    ok(api.delete_client(cid))
    api._window = Dialogs((str(z),))
    token = ok(api.restore_pick())["token"]
    real, Settings.save = Settings.save, lambda self: (_ for _ in ()).throw(PermissionError("settings.json"))
    try:
        r = ok(api.restore(token))
    finally:
        Settings.save = real
    assert r["kept"] and "could not be saved" in r["note"] and ok(api.client(cid))


def test_folder_with_another_tracker():
    """A tracker left in the new folder is not read as the user's latest edits: it is set aside, and ours goes along."""
    api, _ = full_api()
    new = Path(tempfile.mkdtemp())
    (new / TRACKER_NAME).write_bytes(b"old tracker")
    ours = (api._out() / TRACKER_NAME).read_bytes()
    was = dump(api)
    ok(api.use_folder(str(new), True))
    p = Path(TRACKER_NAME)
    assert (new / TRACKER_NAME).read_bytes() == ours and (new / f"{p.stem} (found here){p.suffix}").read_bytes() == b"old tracker" and dump(api) == was
    # a copy that fails puts everything back
    other = Path(tempfile.mkdtemp())
    (other / TRACKER_NAME).write_bytes(b"old tracker")
    real, shutil.copy2 = shutil.copy2, lambda *a, **k: (_ for _ in ()).throw(PermissionError("x"))
    try:
        bad(api.use_folder(str(other), True))
    finally:
        shutil.copy2 = real
    assert [(f.name, f.read_bytes()) for f in other.iterdir()] == [(TRACKER_NAME, b"old tracker")] and api._out() == new


def test_folder_that_cannot_be_used():
    api, cid = full_api()
    old, tmp = api._out(), Path(tempfile.mkdtemp())
    (tmp / "a file").write_text("x")
    (tmp / "broken").mkdir()
    (tmp / "broken" / "history.db").write_bytes(b"not a database, " * 100)
    for p in (tmp / "a file", tmp / "a file" / "in it", tmp / "broken"):
        for copy in (False, True):
            bad(api.use_folder(str(p), copy))
            assert api._out() == old and Settings.load().output_dir == str(old) and ok(api.client(cid))
    fresh = tmp / "fresh"
    backup.check_folder(fresh)
    assert list(fresh.iterdir()) == []     # looking leaves nothing


def test_settings_that_cannot_be_saved():
    """What the page shows after a failed save is what the app goes on using."""
    api = make_api()
    ids = [s.id for s in all_sources()]
    api.save_selection(ids[:3], [])
    was = dict(api._s.__dict__)
    real, Settings.save = Settings.save, lambda self: (_ for _ in ()).throw(PermissionError("settings.json"))
    try:
        for change in (lambda: api.save_selection(ids[:1], []), lambda: api.set_setting("autoCheck", "daily"), lambda: api.set_setting("theme", "dark"), lambda: api.set_setting("watchTerms", ["steel"])):
            try:
                change()
            except OSError:
                pass
            else:
                raise AssertionError("no error reached the page")
    finally:
        Settings.save = real
    assert api._s.__dict__ == was


def test_changes_wait_for_the_folder():
    """A status saved while the data is being moved goes to the new folder, not to the one being left."""
    api, _ = full_api()
    done = threading.Event()
    api._data_lock.acquire()
    try:
        t = threading.Thread(target=lambda: (api.save_meta(GST.uid, None, "Kiran", "late"), done.set()))
        t.start()
        assert not done.wait(.3)
    finally:
        api._data_lock.release()
    assert done.wait(10)
    t.join()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
