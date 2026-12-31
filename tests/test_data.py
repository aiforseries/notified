"""Tests for the team's columns, the tracker file, periods and saved PDFs. Run: python tests/test_data.py"""
from __future__ import annotations

import logging
import os
import sqlite3
import sys
import tempfile
import time
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # never touch the real settings

from openpyxl import Workbook, load_workbook  # noqa: E402

from notified import excel, http, pdfs, runner  # noqa: E402
from notified.excel import COL, HISTORY_SHEET, RUN_SHEET  # noqa: E402
from notified.sources.base import Source  # noqa: E402
from notified.store import Store  # noqa: E402
from notified.usercols import merged  # noqa: E402

logging.disable(logging.CRITICAL)
REAL_DATE, REAL_REPLACE = date, os.replace
ACTION, NOTED, REVIEW = "Relevant - action needed", "Reviewed / noted", "To review"


def ago(n: int) -> date:
    return REAL_DATE.today() - timedelta(days=n)


class Fake(Source):
    id, regulator, name, group, homepage = "fake", "SEBI", "Fake", "SEBI", "https://x"

    def __init__(self, sid="fake", data=(), regulator="SEBI"):
        self.id, self.name, self.data, self.regulator, self.asked = sid, sid.title(), list(data), regulator, None

    def fetch(self, since):
        self.asked = since
        if self.data == ["down"]:
            raise ConnectionError("no network")
        return [self.item(title=t, date=d, url=f"https://x/{u}") for t, d, u in self.data if d is None or d >= since]


class Desk:
    """An output folder with fake sources, and helpers to act as the app and as Excel."""

    def __init__(self, *sources):
        self.out = Path(tempfile.mkdtemp())
        self.sources = list(sources) or [Fake(data=[("Circular one", ago(2), 1), ("Circular two on audit", ago(2), 2)])]
        self.tracker = self.out / runner.TRACKER_NAME
        self.lines: list[str] = []

    def run(self, days=7, today: date | None = None, pdfs_for=()):
        runner.all_sources = lambda: self.sources

        class Day(date):
            @classmethod
            def today(cls):
                return today or REAL_DATE.today()
        runner.date = Day
        try:
            return runner.run((today or ago(0)) - timedelta(days=days), [s.id for s in self.sources], list(pdfs_for),
                              self.out, progress=self.lines.append)
        finally:
            runner.date = REAL_DATE

    def store(self, fn):
        s = Store(self.out / "history.db")
        try:
            return fn(s)
        finally:
            s.close()

    def rows(self):
        return {r["title"]: r for r in self.store(lambda s: s.all_rows())}

    def uid(self, title):
        return self.rows()[title]["uid"]

    def stamp(self, title, **kw):
        uid = self.uid(title)
        self.store(lambda s: s.set_user_meta(uid, **kw))

    def meta(self, title):
        uid = self.uid(title)
        return self.store(lambda s: merged(s, self.tracker)).get(uid, {})

    def edit(self, title, sheets=(RUN_SHEET, HISTORY_SHEET), path=None, **cells):
        """Type values into the tracker and save it, as Excel would (later than anything before)."""
        path = path or self.tracker
        wb, uid = load_workbook(path), self.uid(title)
        for name in sheets:
            ws = wb[name]
            for n in range(6, ws.max_row + 1):
                if ws.cell(n, COL["UID"]).value == uid:
                    for c, v in cells.items():
                        ws.cell(n, COL[c]).value = v
        time.sleep(0.02)
        wb.save(path)

    def cells(self, title, path=None, sheet=HISTORY_SHEET):
        return excel.read_sheets(path or self.tracker)[sheet][self.uid(title)]


class locked:
    """Pretend one file is open in Excel: it can't be replaced."""

    def __init__(self, path):
        self.path = path

    def __enter__(self):
        def replace(a, b):
            if Path(b) == self.path or Path(a) == self.path:
                raise PermissionError(b)
            REAL_REPLACE(a, b)
        os.replace, self.was = replace, runner.is_locked
        runner.is_locked = lambda p: p == self.path

    def __exit__(self, *a):
        os.replace, runner.is_locked = REAL_REPLACE, self.was


# ---------------------------------------------------------------- app and Excel edits

def test_unrelated_excel_save_keeps_app_stamps():
    d = Desk()
    d.run()
    assert d.meta("Circular one")["Status"] == REVIEW  # new entries start there
    d.stamp("Circular one", status=ACTION, owner="Asha", notes="file by 31st", due="2027-01-31")
    d.edit("Circular two on audit", Notes="unrelated")
    want = {"Status": ACTION, "Owner": "Asha", "Notes": "file by 31st", "Due": "2027-01-31"}
    assert d.meta("Circular one") == want
    assert d.meta("Circular two on audit")["Notes"] == "unrelated"
    d.run()
    assert d.meta("Circular one") == want == d.cells("Circular one") == d.cells("Circular one", sheet=RUN_SHEET)
    assert d.cells("Circular two on audit")["Notes"] == "unrelated"


def test_excel_edit_on_either_sheet_reaches_the_database():
    for sheet in (RUN_SHEET, HISTORY_SHEET):
        d = Desk()
        d.run()
        d.edit("Circular one", [sheet], Status=ACTION, Owner=7, Due=datetime(2027, 1, 31))
        want = {"Status": ACTION, "Owner": "7", "Due": "2027-01-31", "Notes": ""}
        assert d.meta("Circular one") == want
        d.edit("Circular two on audit", Notes="x")  # the other sheet still shows the old value: not an edit back
        assert d.meta("Circular one") == want
        d.tracker.unlink()
        assert d.meta("Circular one") == want  # the database has it, not only the file
        assert runner.rewrite_tracker(d.out) == d.tracker
        assert d.cells("Circular one", sheet=RUN_SHEET) == want == d.cells("Circular one")


def test_clearing_in_excel_counts():
    d = Desk()
    d.run()
    d.stamp("Circular one", status=NOTED, owner="Asha", notes="n", due="2027-01-31")
    assert runner.rewrite_tracker(d.out) == d.tracker
    d.edit("Circular one", [HISTORY_SHEET], Status=None, Owner=None, Notes=None, Due=None)
    assert d.meta("Circular one") == {"Status": "", "Owner": "", "Due": "", "Notes": ""}
    d.run()
    assert d.cells("Circular one", sheet=RUN_SHEET)["Status"] == ""  # not back to "To review"


def test_later_edit_wins_per_field():
    d = Desk()
    d.run()
    d.stamp("Circular one", status=ACTION)
    time.sleep(0.02)
    d.edit("Circular one", Status=NOTED, Owner="Ravi")
    d.stamp("Circular one", notes="typed after the save")  # a later edit to another field doesn't decide Status
    m = d.meta("Circular one")
    assert (m["Status"], m["Owner"], m["Notes"]) == (NOTED, "Ravi", "typed after the save")
    d.edit("Circular one", Owner="Meena")
    time.sleep(0.02)
    d.stamp("Circular one", owner="Asha")  # stamped before the app has looked at the file again
    assert d.meta("Circular one")["Owner"] == "Asha"
    d.edit("Circular two on audit", Notes="z")  # and a later save doesn't bring Meena back
    assert d.meta("Circular one")["Owner"] == "Asha"


def test_partial_and_unchanged_updates():
    d = Desk()
    d.run()
    d.stamp("Circular one", status=ACTION, owner="Asha", notes="n", due="2027-01-31")
    d.stamp("Circular one", owner="Ravi")
    assert d.meta("Circular one") == {"Status": ACTION, "Owner": "Ravi", "Notes": "n", "Due": "2027-01-31"}
    before = d.store(lambda s: s.user_meta())
    d.stamp("Circular one", status=ACTION, owner="Ravi")
    assert d.store(lambda s: s.user_meta()) == before
    try:
        d.stamp("Circular one", due="soon")
        raise AssertionError("accepted a due date that isn't one")
    except ValueError:
        pass
    assert d.meta("Circular one")["Due"] == "2027-01-31"


def test_due_cells():
    for typed, iso in ((datetime(2027, 1, 31), "2027-01-31"), ("31-01-2027", "2027-01-31"), ("5/2/27", "2027-02-05"),
                       ("31st January, 2027", "2027-01-31"), ("31-Jan-27", "2027-01-31"), (46418, "2027-01-31"),
                       ("2027-01-31", "2027-01-31"), ("2027-02-29", "2027-02-29"), ("", ""), (None, "")):
        assert excel._due_text(typed) == iso, typed
    d = Desk()
    d.run()
    d.edit("Circular one", Due="after the board meeting", Notes="call them")
    assert d.meta("Circular one") == {"Status": REVIEW, "Owner": "", "Due": "",
                                      "Notes": "call them | Due: after the board meeting"}
    d.run()
    assert d.meta("Circular one")["Notes"] == "call them | Due: after the board meeting"  # once


def test_impossible_date_does_not_block_the_tracker():
    assert excel.is_iso("2028-02-29") and not excel.is_iso("2027-02-29") and not excel.is_iso("2027-06-31")
    d = Desk()
    d.run()
    d.edit("Circular one", Due="2027-06-31")
    d.sources[0].data.append(("Published meanwhile", ago(1), 3))
    assert d.run().new_count == 1
    assert d.meta("Circular one")["Due"] == "" and d.meta("Circular one")["Notes"] == "Due: 2027-06-31"
    d.store(lambda s: (s.db.execute("UPDATE user_extra SET due='2027-02-29'"), s.db.commit()))  # however it got there
    d.run()
    assert "Published meanwhile" in d.rows() and excel.read_sheets(d.tracker)


def test_odd_text_is_not_mistaken_for_an_edit():
    d = Desk()
    d.run()
    notes = "=SUM(A1)\r\nline two\x0b  "
    d.stamp("Circular one", notes=notes, owner="007")
    assert runner.rewrite_tracker(d.out) == d.tracker
    assert runner.rewrite_tracker(d.out) is None  # nothing left to write
    d.edit("Circular two on audit", Notes="x" * 40000)
    assert d.meta("Circular one")["Notes"] == notes and d.meta("Circular one")["Owner"] == "007"
    assert len(d.meta("Circular two on audit")["Notes"]) == 32767
    ws = load_workbook(d.tracker)[HISTORY_SHEET]
    assert not any(c.data_type == "f" for row in ws.iter_rows() for c in row)


# ---------------------------------------------------------------- the file itself

def test_unreadable_tracker_is_kept_and_database_wins():
    d = Desk()
    d.run()
    d.stamp("Circular one", notes="in the database")
    broken = d.tracker.read_bytes()[:3000]
    d.tracker.write_bytes(broken)
    assert d.meta("Circular one")["Notes"] == "in the database"
    res = d.run()
    assert Path(res.tracker_backup).read_bytes() == broken
    assert d.cells("Circular one")["Notes"] == "in the database"
    wb = Workbook()  # a workbook, but not ours
    wb.active["A1"] = "someone's list"
    wb.save(d.tracker)
    assert load_workbook(d.run().tracker_backup).active["A1"].value == "someone's list"


def test_failed_save_leaves_the_tracker_alone():
    d = Desk()
    d.run()
    before, real = d.tracker.read_bytes(), excel.Workbook.save

    def half(self, path):
        Path(path).write_bytes(b"PK half")
        raise OSError(28, "disk full")
    excel.Workbook.save = half
    try:
        d.run()
        raise AssertionError("disk full went unnoticed")
    except OSError:
        pass
    finally:
        excel.Workbook.save = real
    assert d.tracker.read_bytes() == before and not list(d.out.glob("*.part"))


def test_copy_written_while_tracker_is_open():
    d = Desk()
    d.run()
    d.stamp("Circular one", status=ACTION)
    with locked(d.tracker):
        copy = d.run().tracker
        assert copy != d.tracker and d.cells("Circular one", copy)["Status"] == ACTION
        assert runner.rewrite_tracker(d.out) == copy  # still right, so not a third file
        d.edit("Circular two on audit", Owner="Ravi")  # they save the original they had open
        assert d.meta("Circular one")["Status"] == ACTION and d.meta("Circular two on audit")["Owner"] == "Ravi"
        d.edit("Circular one", path=copy, Notes="typed in the copy")
        assert d.meta("Circular one")["Notes"] == "typed in the copy"
    assert runner.rewrite_tracker(d.out) == d.tracker
    assert d.cells("Circular one") == {"Status": ACTION, "Owner": "", "Due": "", "Notes": "typed in the copy"}
    assert d.cells("Circular two on audit")["Owner"] == "Ravi"
    assert runner.rewrite_tracker(d.out) is None


def test_copies_do_not_pile_up_and_none_is_forgotten():
    d = Desk()
    d.run()
    with locked(d.tracker):
        first = d.run().tracker
        assert d.run().tracker == first  # not open itself: brought up to date
        blocked, real = {first}, os.replace

        def replace(a, b):
            if Path(b) in blocked:
                raise PermissionError(b)
            real(a, b)
        os.replace = replace
        for _ in range(5):
            blocked.add(d.run().tracker)
        os.replace = real
        assert len(blocked) == 6
        d.edit("Circular one", path=first, Notes="typed in the first copy")
        assert d.meta("Circular one")["Notes"] == "typed in the first copy"


def test_save_in_excel_during_the_write_is_not_lost():
    d = Desk()
    d.run()
    real, times = excel._written, []

    def slow(ws):
        if not times:
            times.append(1)
            d.edit("Circular one", Notes="saved just now")
        return real(ws)
    excel._written = slow
    try:
        d.run()
    finally:
        excel._written = real
    assert times and d.cells("Circular one")["Notes"] == "saved just now" == d.meta("Circular one")["Notes"]


def test_older_tracker_put_back_does_not_undo_newer_values():
    d = Desk()
    d.run()
    d.stamp("Circular one", status=NOTED, notes="old")
    runner.rewrite_tracker(d.out)
    old = d.tracker.read_bytes()
    d.stamp("Circular one", status=ACTION, notes="new")
    time.sleep(0.02)
    runner.rewrite_tracker(d.out)
    d.tracker.write_bytes(old)
    t = time.time() - 3600
    os.utime(d.tracker, (t, t))
    m = d.meta("Circular one")
    assert (m["Status"], m["Notes"]) == (ACTION, "new")


# ---------------------------------------------------------------- coming from v0.5

def _v05(d: Desk, sheets: dict, app: dict, *, app_later: bool):
    """Turn a folder into what v0.5 left behind. sheets: {sheet: {title: (status, owner, notes)}}; app likewise."""
    uids = {t: r["uid"] for t, r in d.rows().items()}
    db = sqlite3.connect(d.out / "history.db")
    for t in ("tracker_file", "tracker_seen", "source_check", "doc_group", "user_meta", "user_extra", "source_span",
              "dismissed_due", "coverage"):
        db.execute(f"DROP TABLE {t}")
    db.execute("CREATE TABLE coverage (source_id TEXT PRIMARY KEY, covered_from TEXT)")
    db.execute("CREATE TABLE user_meta (uid TEXT PRIMARY KEY, status TEXT DEFAULT '', owner TEXT DEFAULT '', "
               "notes TEXT DEFAULT '', updated TEXT)")
    when = (datetime.now() + timedelta(hours=1 if app_later else -1)).isoformat(timespec="seconds")
    for t, vals in app.items():
        db.execute("INSERT INTO user_meta VALUES (?,?,?,?,?)", (uids[t], *vals, when))
    db.commit()
    db.close()
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        ws["A1"] = name
        ws.append([])
        ws.append(["Title", "Status", "Owner", "Notes", "UID"])
        for t, vals in rows.items():
            ws.append([t, *(v or None for v in vals), uids[t]])
    wb.save(d.tracker)


def test_upgrade_loses_nothing():
    d = Desk(Fake(data=[("Circular one", ago(2), 1), ("Second thing on audit", ago(2), 2), ("Third matter", ago(3), 3)]))
    d.run()
    _v05(d, {HISTORY_SHEET: {"Circular one": (NOTED, "Ravi", "from Excel"), "Second thing on audit": (ACTION, "", "kept"),
                             "Third matter": ("", "", "")},
             RUN_SHEET: {"Second thing on audit": (REVIEW, "", ""), "Third matter": (REVIEW, "", "")}},
         {"Circular one": (ACTION, "", "from the app"), "Third matter": (ACTION, "Asha", "")}, app_later=False)
    m = d.meta("Circular one")  # unclear which came last: the file is newer, but may have been saved for something else
    assert m["Status"] == NOTED and m["Owner"] == "Ravi"
    assert all(t in m["Notes"] for t in ("from Excel", "from the app", ACTION))
    assert d.meta("Second thing on audit") == {"Status": ACTION, "Owner": "", "Due": "", "Notes": "kept"}
    assert d.meta("Third matter")["Status"] == ACTION and d.meta("Third matter")["Owner"] == "Asha"
    d.run()
    assert d.cells("Circular one") == m and "Due" in d.cells("Third matter")
    kept = d.out / "Notified_Tracker (before v0.6).xlsx"
    assert excel.read_sheets(kept)[HISTORY_SHEET][d.uid("Circular one")]["Notes"] == "from Excel"


def test_upgrade_keeps_reopened_entries_open():
    names = ["Circular one", "Second thing on audit", "Third matter", "Fourth subject", "Fifth item here"]
    d = Desk(Fake(data=[(t, ago(2), n) for n, t in enumerate(names)]))

    def upgrade(file, app, app_later=False):
        d.run()
        both = {names[0]: file}
        _v05(d, {HISTORY_SHEET: both, RUN_SHEET: both}, {names[0]: app}, app_later=app_later)
        m = d.meta(names[0])
        for f in d.out.glob("*"):
            f.unlink()
        return m["Status"], m["Owner"], m["Notes"]
    # set back to "To review" in Excel
    assert upgrade((REVIEW, "Asha", "done"), (NOTED, "Asha", "done")) == (
        REVIEW, "Asha", f"done | Status set in the app: {NOTED}")
    # Status and Owner cleared in Excel
    assert upgrade(("", "", "x"), (NOTED, "Asha", "x")) == (
        "", "", f"x | Status set in the app: {NOTED} | Owner set in the app: Asha")
    # only Owner cleared: the file did have the stamp
    assert upgrade((NOTED, "", ""), (NOTED, "Asha", "")) == (NOTED, "", "Owner set in the app: Asha")
    # reopened in the app after the file was written
    assert upgrade((NOTED, "Asha", "x"), (REVIEW, "Asha", "x"), app_later=True) == (
        REVIEW, "Asha", f"x | Status in the tracker: {NOTED}")
    # an action lost from the file by v0.5's own fault comes back, with its owner
    assert upgrade((REVIEW, "", ""), (ACTION, "Asha", "")) == (ACTION, "Asha", "")
    # reopened on one sheet only: v0.5 showed the latest-fetch sheet
    d.run()
    _v05(d, {HISTORY_SHEET: {names[1]: (NOTED, "", "")}, RUN_SHEET: {names[1]: (REVIEW, "", "")}}, {}, app_later=False)
    assert d.meta(names[1])["Status"] == REVIEW and NOTED in d.meta(names[1])["Notes"]


def test_v05_statements_still_work():
    """A v0.5.2 left in the tray inserts by position into the tables it knows."""
    d = Desk()
    d.run()
    d.stamp("Circular one", status=ACTION, owner="Asha", due="2027-01-31")
    uid = d.uid("Circular one")
    later = (datetime.now() + timedelta(seconds=5)).isoformat(timespec="seconds")

    def old(s):
        s.db.execute("INSERT OR REPLACE INTO coverage VALUES (?,?)", ("fake", ago(9).isoformat()))
        s.db.execute("INSERT OR REPLACE INTO user_meta VALUES (?,?,?,?,?)", (uid, NOTED, "Ravi", "n", later))
        s.db.execute("INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", ("x", *[""] * 8, "[]", later, ""))
        s.db.execute("INSERT OR IGNORE INTO last_run VALUES (?)", ("x",))
        s.db.execute("DELETE FROM items WHERE uid='x'")
        s.db.commit()
        return s.meta_stamps()[uid], s.covered_to("fake")
    stamps, to = d.store(old)
    assert stamps["Status"] == later != stamps["Due"] and to == ago(0)
    assert d.meta("Circular one") == {"Status": NOTED, "Owner": "Ravi", "Due": "2027-01-31", "Notes": "n"}


def test_dismissed_due():
    d = Desk()
    d.run()
    uid = d.uid("Circular one")
    d.store(lambda s: s.set_dismissed_due([uid], {uid: "2027-01-31"}))
    assert d.store(lambda s: s.dismissed_due()) == {uid: "2027-01-31"}
    d.store(lambda s: s.set_dismissed_due([uid], None))
    assert d.store(lambda s: s.dismissed_due()) == {}


def test_upgrade_app_edit_after_the_file():
    d = Desk()
    d.run()
    _v05(d, {HISTORY_SHEET: {"Circular one": (NOTED, "Ravi", "")}}, {"Circular one": (ACTION, "Ravi", "")}, app_later=True)
    assert d.meta("Circular one") == {"Status": ACTION, "Owner": "Ravi", "Due": "", "Notes": ""}
    assert d.store(lambda s: s.covered_to("fake")) == ago(0)


def test_first_read_goes_by_each_column():
    """The tracker was saved after the last stamp in the app, but before the owner was changed there."""
    from datetime import datetime
    from notified.usercols import _first_sight
    now = {"Status": "Reviewed / noted", "Owner": "Kiran", "Due": "", "Notes": ""}
    at = {"Status": "2026-12-01T10:00:00", "Owner": "2026-12-03T10:00:00"}
    file = [{"Status": "Reviewed / noted", "Owner": "Asha", "Due": "2026-12-20", "Notes": ""}]
    assert _first_sight(now, file, at, datetime(2026, 12, 2, 10)) == {"Due": "2026-12-20"}


def test_history_lost_but_tracker_there():
    d = Desk()
    d.run()
    d.edit("Circular one", Status=ACTION, Notes="only here")
    (d.out / "history.db").unlink()
    d.run()
    assert d.meta("Circular one")["Status"] == ACTION and d.cells("Circular one")["Notes"] == "only here"


# ---------------------------------------------------------------- one document from several sources

def test_stamps_follow_merged_documents():
    t = "Reserve Bank of India (Commercial Banks - Fraud Risk Management) Directions, 2026"
    pib = Fake("pib_rbi", [(t, ago(3), 1)], "RBI")
    own = Fake("rbi_notifications", [], "RBI")
    d = Desk(pib, own)
    d.run()
    first = d.uid(t)
    d.stamp(t, status=ACTION, notes="seen on PIB")
    own.data = [(t.replace(" - ", " – "), ago(2), 2)]
    d.run()
    second = d.uid(own.data[0][0])
    assert set(excel.read_sheets(d.tracker)[HISTORY_SHEET]) == {second}  # the regulator's own copy now leads
    user = d.store(lambda s: merged(s, d.tracker))
    assert user[first] == user[second] == {"Status": ACTION, "Owner": "", "Due": "", "Notes": "seen on PIB"}
    d.stamp(own.data[0][0], status="", notes="")
    d.run()
    assert d.cells(own.data[0][0]) == {"Status": "", "Owner": "", "Due": "", "Notes": ""}
    d.edit(own.data[0][0], [RUN_SHEET], Owner="Asha")
    assert d.meta(t)["Owner"] == "Asha"


def _two_that_merge(d):
    """Two entries that become one document once both carry the same number; returns (first, second) titles."""
    a, b = d.sources
    a.data, b.data = [("Note on bank audits", ago(3), 1)], [("Press note about lenders", ago(3), 2)]
    d.run()
    assert len(excel.read_sheets(d.tracker)[HISTORY_SHEET]) == 2
    real_a, real_b = a.item, b.item
    a.item = lambda **k: real_a(ref_no="G.S.R. 123(E)", **k)
    b.item = lambda **k: real_b(ref_no="G.S.R. 123(E)", **k)
    return a.data[0][0], b.data[0][0]


def test_merging_two_stamped_entries_keeps_the_action():
    d = Desk(Fake("rbi_notifications", [], "RBI"), Fake("pib_rbi", [], "RBI"))
    own, pib = _two_that_merge(d)
    d.stamp(pib, status=ACTION, owner="Asha", due="2027-01-31", notes="file reply")
    time.sleep(0.02)
    d.stamp(own, status="Not relevant", owner="Ravi")
    d.run()
    assert len(excel.read_sheets(d.tracker)[HISTORY_SHEET]) == 1
    m = d.meta(own)
    assert m == d.meta(pib) and (m["Status"], m["Owner"], m["Due"]) == (ACTION, "Ravi", "2027-01-31")
    assert m["Notes"] == "file reply | Status on another copy: Not relevant | Owner on another copy: Asha"
    d.run()
    assert d.meta(own) == m
    d.stamp(own, status=NOTED)  # and it can still be closed afterwards
    d.run()
    assert d.meta(pib)["Status"] == NOTED == d.cells(own)["Status"]


def test_edits_on_two_rows_that_were_merged_meanwhile():
    d = Desk(Fake("rbi_notifications", [], "RBI"), Fake("pib_rbi", [], "RBI"))
    own, pib = _two_that_merge(d)
    d.stamp(pib, notes="old remark")
    runner.rewrite_tracker(d.out)
    with locked(d.tracker):
        assert d.run().tracker != d.tracker
        wb = load_workbook(d.tracker)
        for ws in (wb[RUN_SHEET], wb[HISTORY_SHEET]):
            for n in range(6, ws.max_row + 1):
                mine = ws.cell(n, COL["UID"]).value == d.uid(own)
                ws.cell(n, COL["Notes"]).value = "note A" if mine else "note B"
                ws.cell(n, COL["Status"]).value = ACTION if mine else NOTED
        time.sleep(0.02)
        wb.save(d.tracker)
        m = d.meta(own)
        assert m == d.meta(pib) and m["Status"] == ACTION
        assert all(t in m["Notes"] for t in ("note A", "note B", NOTED))
        d.edit(own, Notes="note A2")  # the other row's note stays
        assert "note A2" in d.meta(own)["Notes"] and "note B" in d.meta(own)["Notes"]


# ---------------------------------------------------------------- periods

def test_gap_between_runs_is_filled():
    s = Fake(data=[("Seed", ago(100), 0)])
    d = Desk(s)
    d.run(30, today=ago(90))
    s.data += [("In the gap", ago(70), 1), ("On time", ago(20), 2), ("Recent", ago(2), 3), ("Truly late", ago(95), 4)]
    d.run(7)
    late = {t: "Posted late" in r["tags"] for t, r in d.rows().items()}
    assert late == {"Seed": False, "In the gap": False, "On time": False, "Recent": False, "Truly late": True}
    assert s.asked == ago(90 + runner.LATE_BUFFER_DAYS)
    s.data.append(("Late now", ago(30), 5))
    d.run(7)
    assert s.asked == ago(7 + runner.LATE_BUFFER_DAYS)
    assert "Posted late" in d.rows()["Late now"]["tags"]


def test_failed_source_catches_up_from_its_own_last_check():
    a, b = Fake("a", [("A item", ago(40), 1)]), Fake("b", [("B item on audit", ago(40), 2)])
    d = Desk(a, b)
    d.run(30, today=ago(30))
    b.data, was = ["down"], b.data
    d.run(7, today=ago(10))
    b.data = was + [("B missed", ago(25), 3)]
    d.run(7)
    assert a.asked == ago(10 + 45) and b.asked == ago(30 + 45)
    assert d.rows()["B missed"]["tags"].count("Posted late") == 0


def test_source_failing_from_the_start_is_not_forgotten():
    a, b = Fake("a", [("A item", ago(62), 1)]), Fake("b", ["down"])
    d = Desk(a, b)
    d.run(30, today=ago(60))
    for n in (40, 20):
        d.run(7, today=ago(n))
    b.data = [("Missed one", ago(55), 2), ("Missed two", ago(30), 3), ("Recent B", ago(2), 4)]
    d.run(7)
    assert {"Missed one", "Missed two", "Recent B"} <= set(d.rows())
    assert not any("Posted late" in r["tags"] for r in d.rows().values()) and a.asked == ago(20 + 45)
    d.run(7)
    assert b.asked == ago(7 + 45)  # settled


def test_upgrade_remembers_when_a_quiet_source_was_read():
    a, b = Fake("a", [("A item", ago(62), 1)]), Fake("b")
    d = Desk(a, b)
    d.run(30, today=ago(60))
    _v05(d, {HISTORY_SHEET: {"A item": ("", "", "")}}, {}, app_later=False)
    read = datetime.combine(ago(60), datetime.min.time()).isoformat()

    def v05(s):
        s.db.executemany("INSERT INTO coverage VALUES (?,?)", [("a", ago(90).isoformat()), ("b", ago(90).isoformat())])
        s.db.execute("UPDATE items SET first_seen=?", (read,))
        s.kv_set("last_run", read)
    d.store(v05)
    b.data = ["down"]
    d.run(7)
    assert d.store(lambda s: s.covered_to("b")) == ago(60)
    b.data = [("Gap B", ago(58), 5)]
    d.run(7)
    assert d.rows()["Gap B"]["tags"].count("Posted late") == 0

    def only_coverage(s):
        s.db.execute("DELETE FROM source_span")
        s.db.execute("DELETE FROM items WHERE source_id='b'")
        s.kv_set("run_log", "[]")
        return s.covered_to("b")
    assert d.store(only_coverage) == ago(90)


def test_wrong_clock():
    s = Fake(data=[("Circular one", ago(70), 1)])
    d = Desk(s)
    d.run(30, today=ago(60))

    def ahead(x):  # a check made while the PC's clock was ahead
        x.db.execute("UPDATE items SET first_seen=?", (f"{ago(60)}T09:00:00",))
        x.kv_set("last_run", f"{ago(-300)}T09:00:00")
        x.mark_covered("fake", ago(60), ago(-300))
        return x.covered_to("fake")
    assert d.store(ahead) == ago(60)
    s.data.append(("Since then", ago(50), 2))
    d.run(7)
    assert "Since then" in d.rows() and d.store(lambda x: x.covered_to("fake")) == ago(0)


def test_very_long_gap_is_capped_and_not_called_late():
    s = Fake(data=[("Seed", ago(420), 0)])
    d = Desk(s)
    d.run(30, today=ago(400))
    s.data += [("Before the cap", ago(200), 1), ("After the cap", ago(170), 2)]
    d.run(7)
    assert set(d.rows()) == {"Seed", "After the cap"} and d.rows()["After the cap"]["tags"].count("Posted late") == 0
    assert d.store(lambda x: x.covered_from("fake")) == ago(180)  # the hole is not claimed as covered
    d.run(300)
    assert "Posted late" not in d.rows()["Before the cap"]["tags"]


def test_cleaned_titles_are_recognised_on_the_next_run():
    d = Desk(Fake(data=[("Master circular on X.pdf", ago(20), 1), ("Bank\ufffds circular", ago(20), 2)]))
    assert d.run(30).new_count == 2
    assert d.run(7).new_count == 0
    assert all("Posted late" not in r["tags"] for r in d.rows().values()), d.rows()


def test_undated_items_survive_a_crash():
    s = Fake(data=[("Seen before", None, 1)])
    s.undated_baseline = True
    d = Desk(s)
    d.run()
    s.data.append(("Posted today without a date", None, 2))
    real = Store.upsert
    Store.upsert = lambda *a: (_ for _ in ()).throw(RuntimeError("killed"))
    try:
        d.run()
    except RuntimeError:
        pass
    finally:
        Store.upsert = real
    assert d.run().new_count == 1


def test_all_failed_keeps_the_last_fetch():
    a, b = Fake("a", [("A item", ago(2), 1)]), Fake("b", ["down"])
    d = Desk(a, b)
    res = d.run()
    assert not res.all_failed and res.failures == ["B"]
    st = d.store(lambda s: s.source_state())
    assert st["a"]["last_count"] == 1 and st["a"]["last_item_date"] == ago(2).isoformat() and st["a"]["last_ok"]
    assert not st["b"]["last_ok"] and "no network" in st["b"]["last_error"] and st["b"]["last_error_at"]
    before, good, bytes_ = d.store(lambda s: s.last_run()), a.data, d.tracker.read_bytes()
    a.data = ["down"]
    res = d.run()
    assert res.all_failed and res.tracker == d.tracker and res.new_count == 0
    assert d.store(lambda s: s.last_run()) == before and d.tracker.read_bytes() == bytes_
    assert d.store(lambda s: s.source_state())["a"]["last_error"]
    a.data = good
    assert not d.run().all_failed and not d.store(lambda s: s.source_state())["a"]["last_error"]


def test_partly_read_source():
    a = Fake("a", [("A item", ago(30), 1)])
    b = Fake("b", [("B page one", ago(18), 2)])
    d = Desk(a, b)
    whole = b.fetch

    def first_page(since):
        items = whole(since)
        b.problem("page 2", ConnectionError("timed out"))
        return items
    b.fetch = first_page
    res = d.run(10, today=ago(10))
    assert res.failures == ["B"] and not res.all_failed and "B page one" in d.rows()
    st = d.store(lambda s: s.source_state())
    assert not st["a"]["partial"] and st["b"]["partial"] and not st["b"]["last_ok"] and st["b"]["last_count"] == 1
    assert st["b"]["last_error"] == "page 2: ConnectionError: timed out" and st["b"]["last_error_at"]
    ws = load_workbook(d.tracker)["Sources"]
    row = next([c.value for c in r] for r in ws.iter_rows(min_row=6) if r[1].value == "B")
    assert row[2:6] == ["Partial", 1, 1, "page 2: ConnectionError: timed out"]
    # the whole period is read again, and what was missing isn't called late
    b.fetch = whole
    b.data.append(("B page two", ago(19), 3))
    assert not d.run(7).failures
    assert b.asked == ago(20 + 45) and "Posted late" not in d.rows()["B page two"]["tags"]
    st = d.store(lambda s: s.source_state())["b"]
    assert st["last_ok"] and not st["partial"] and not st["last_error"]
    # nothing usable at all: the last fetch stays, but this isn't "all failed"
    before = d.store(lambda s: s.last_run())
    ok, a.data, b.data, b.fetch = a.data, ["down"], [], first_page
    res = d.run()
    assert res.failures == ["A", "B"] and not res.all_failed and d.store(lambda s: s.last_run()) == before
    assert d.store(lambda s: s.source_state())["b"]["partial"]


def test_source_that_stays_partly_readable():
    s = Fake(data=[(f"Item {n} on subject {n * 7919}", ago(n), n) for n in range(0, 200)])
    d, whole, broken = Desk(s), s.fetch, [True]

    def fetch(since):
        if broken[0]:
            s.problem("one committee", ConnectionError("404"))
        return [i for i in whole(since) if not broken[0] or int(i.url.rsplit("/", 1)[1]) % 5]  # those are on that page
    s.fetch = fetch
    everything = s.data

    def check(day):
        s.data = [x for x in everything if x[1] <= ago(day)]
        res = d.run(7, today=ago(day))
        uids = d.store(lambda x: x.last_run())[0]
        assert res.total_in_period == len(uids)
        return (s.asked - ago(day)).days + 45, res
    asked = []
    for day in range(140, 20, -20):
        back, res = check(day)
        asked.append(-back)
        assert res.failures == ["Fake"] and res.total_in_period <= 20  # this fetch, not all it read again
    assert asked == [7, 27, 47, 20, 20, 20]  # goes back for it three times, then on from the last read
    assert d.store(lambda x: (x.owed_from("fake"), x.db.execute("SELECT * FROM coverage").fetchall())) == (ago(147), [])
    # the page is back: one clean read, then the whole period it owes; nothing counts as covered before that
    broken[0] = False
    back, res = check(20)
    assert back == -20 and res.failures == ["Fake"] and d.store(lambda x: x.owed_from("fake")) == ago(147)
    assert "not all read" in d.store(lambda x: x.source_state())["fake"]["last_error"]
    back, res = check(19)
    assert back == -(147 - 19) and not res.failures and d.store(lambda x: x.owed_from("fake")) is None
    rows = d.rows()
    assert all(t in rows for t, day, n in everything if ago(147) <= day <= ago(19))
    assert not any("Posted late" in r["tags"] for r in rows.values())
    assert d.store(lambda x: x.covered_from("fake")) == ago(147) and check(18)[0] == -7


def test_period_too_long_to_read_is_not_retried_every_day():
    s = Fake(data=[("Item", ago(1), 1)])
    d, whole = Desk(s), s.fetch

    def fetch(since):
        if (today - since).days > 60:
            s.problem("more than 5 pages; the oldest were not read")
        return whole(since)
    s.fetch, asked = fetch, []
    for day in range(40, 10, -1):
        today = ago(day)
        res = d.run(30 if day == 40 else 7, today=today)
        asked.append((today - s.asked).days - 45)
        assert res.failures == ["Fake"]  # the hole stays reported
    assert asked[:10] == [30, 31, 32, 7, 7, 7, 7, 7, 7, 39], asked  # then once a week
    assert sum(a > 7 for a in asked) == 6 and d.store(lambda x: x.owed_from("fake")) == ago(70)


def test_partly_read_first_time_is_no_baseline():
    s = Fake(data=[("Undated on page one", None, 1), ("Dated", ago(1), 9)])
    s.undated_baseline = True
    d = Desk(s)
    whole = s.fetch

    def first_page(since):
        s.problem("page 2")
        return whole(since)
    s.fetch = first_page
    d.run()
    s.fetch, s.data = whole, s.data + [("Old undated notice on page two", None, 2)]
    assert d.run().new_count == 0  # first complete reading: not news
    s.data.append(("Undated and new", None, 3))
    assert d.run().new_count == 1


def test_first_fetch_offline_leaves_no_trace():
    d = Desk(Fake(data=["down"]))
    res = d.run()
    assert res.all_failed and not d.tracker.exists()
    assert d.store(lambda s: s.last_run()) == (set(), None, "")


def test_interrupted_run_is_announced_by_the_next():
    s = Fake(data=[("Circular one", ago(20), 1)])
    d = Desk(s)
    d.run(30)
    s.data.append(("Found just before the shutdown", ago(12), 2))
    time.sleep(1.1)  # run times are kept to the second
    real = runner._save_pdfs
    runner._save_pdfs = lambda *a: (_ for _ in ()).throw(KeyboardInterrupt())
    try:
        d.run(30)
        raise AssertionError("not interrupted")
    except KeyboardInterrupt:
        pass
    finally:
        runner._save_pdfs = real
    time.sleep(1.1)
    assert d.run(7).new_count == 1
    r = d.rows()["Found just before the shutdown"]
    uids, _, ts = d.store(lambda x: x.last_run())
    assert r["uid"] in uids and r["first_seen"].isoformat(timespec="seconds") == ts
    assert d.meta(r["title"])["Status"] == REVIEW
    time.sleep(1.1)
    assert d.run(7).new_count == 0


# ---------------------------------------------------------------- PDFs

def test_pdf_names():
    long = "Order in the matter of inspection of statutory auditors of listed companies under section 132(4) of the Act for "
    a = dict(uid="a" * 16, date=ago(1), regulator="NFRA", ref_no="", title=long + "ABC Limited")
    b = dict(a, uid="b" * 16, title=long + "XYZ Limited")
    pa, pb = (pdfs.target_path(Path("o"), r) for r in (a, b))
    assert pa != pb and len(pa.name) <= 11 + 110 + 4
    short = dict(a, title="Press release")
    assert pdfs.target_path(Path("o"), short).name == f"{ago(1)} Press release.pdf"  # as before
    assert pdfs.safe_name("a\\b/c") == "a b c"


def test_each_entry_gets_its_own_pdf():
    class Resp:
        status_code = 200

        def __init__(self, url):
            self.content = b"%PDF " + url.encode()
    real, http.get = http.get, lambda url, **k: Resp(url)
    try:
        long = "Order under section 132(4) of the Companies Act 2013 in the matter of the statutory audit of the company named "
        s = Fake(data=[(long + "ABC", ago(1), "a"), (long + "XYZ", ago(1), "b"), ("Press release", ago(1), "c"),
                       ("Press Release.", ago(1), "d")])
        s.resolve_pdf = lambda it: it.url + ".pdf"
        d = Desk(s)

        def check():
            for r in d.rows().values():
                assert Path(r["local_pdf"]).read_bytes() == b"%PDF " + r["url"].encode() + b".pdf", r["title"]
        assert d.run(pdfs_for=["SEBI"]).pdfs_saved == 4
        check()
        # as v0.5 left it: both long titles point at one file
        rows = d.rows()
        both = [rows[long + "ABC"], rows[long + "XYZ"]]
        for r in both:
            d.store(lambda st: st.set_pdf(r["uid"], "", both[0]["local_pdf"]))
        d.run()
        assert not any(d.rows()[r["title"]]["local_pdf"] for r in both) and Path(both[0]["local_pdf"]).exists()
        d.run(pdfs_for=["SEBI"])
        check()
        # the folder is moved: files are found again, not downloaded again
        moved = d.out.parent / (d.out.name + "-moved")
        d.out.rename(moved)
        d.out, d.tracker = moved, moved / runner.TRACKER_NAME
        assert d.run(pdfs_for=["SEBI"]).pdfs_saved == 0
        check()
    finally:
        http.get = real


def test_saving_stamps_while_pdfs_are_indexed():
    from notified import search
    d = Desk()
    d.run()
    f = d.out / "a.pdf"
    f.write_bytes(b"%PDF")
    rows = [dict(r, local_pdf=str(f)) for r in d.rows().values()]
    real, waited = search.extract_text, []

    def extract(path):
        db = sqlite3.connect(d.out / "history.db", timeout=0.1)
        db.execute("BEGIN IMMEDIATE")  # raises if indexing holds the lock
        db.rollback()
        db.close()
        waited.append(1)
        return "word " * 100, 1
    search.extract_text = extract
    idx = search.PdfIndex(d.out / "history.db")
    try:
        assert idx.index_pending(rows) == 2 == len(waited)
        busy = sqlite3.connect(d.out / "history.db")
        busy.execute("BEGIN IMMEDIATE")
        idx.db.execute("PRAGMA busy_timeout=50")
        d2 = idx.search("word")  # a writer elsewhere doesn't hide the PDF matches
        busy.rollback()
        assert len(d2) == 2
    finally:
        search.extract_text = real
        idx.close()


def test_settings_saved_from_two_threads():
    import threading
    st, errors = runner.Settings.load(), []

    def many():
        try:
            for _ in range(150):
                st.save()
        except OSError as e:
            errors.append(e)
    threads = [threading.Thread(target=many) for _ in range(3)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not errors, errors[0]


def test_settings():
    st = runner.Settings.load()
    st.watch_terms = ["related party"]
    st.save()
    assert runner.Settings.load().watch_terms == ["related party"]
    p = runner.config_dir() / "settings.json"
    p.write_text("{half", encoding="utf-8")
    assert runner.Settings.load().watch_terms == []
    assert p.with_name("settings.unreadable.json").read_text() == "{half"


def test_damaged_workbooks_are_let_go():
    """Windows won't rename a file that is still open here, and openpyxl leaves some damaged ones open."""
    import builtins
    import zipfile
    from notified import clients, excel
    good = Path(tempfile.mkdtemp()) / "t.xlsx"
    clients.write_template(good)
    for part in ("xl/styles.xml", "xl/worksheets/sheet1.xml", "xl/workbook.xml"):
        bad = good.with_name("bad.xlsx")
        with zipfile.ZipFile(good) as a, zipfile.ZipFile(bad, "w") as b:
            for n in a.namelist():
                b.writestr(n, a.read(n)[:200] if n == part else a.read(n))
        for read in (excel.read_sheets, clients._table):
            real, opened = builtins.open, []
            builtins.open = lambda *a, **k: opened.append(real(*a, **k)) or opened[-1]
            try:
                read(bad)
            except Exception:  # noqa: BLE001
                pass
            finally:
                builtins.open = real
            assert opened and all(f.closed for f in opened), (part, read)


def test_coloured_statuses_show_in_excel():
    """Excel takes a conditional fill from bgColor."""
    import re
    src = Path(sys.modules["notified.excel"].__file__).read_text(encoding="utf-8")
    fills = re.findall(r'PatternFill\("solid", fgColor="(\w+)", bgColor="(\w+)"\), Font', src)
    assert len(fills) == 2 and all(a == b for a, b in fills)


def test_source_stopped_halfway_is_read_again():
    """One that was cut short may come back as if all were well: what it gives is not kept as read."""
    from notified import http

    class Slow(Fake):
        def fetch(self, since):
            stop.append(1)
            try:
                http._request("https://x/", lambda: None, 0)
            except http.Stopped:   # as sources do that go on to the next page
                pass
            return super().fetch(since)
    stop: list = []
    d = Desk(Slow(data=[("Half a list", ago(2), 1)]))
    real = runner.run
    runner.run = lambda *a, **k: real(*a, cancel=lambda: bool(stop), **k)
    try:
        res = d.run()
    finally:
        runner.run = real
    assert res.new_count == 0 and not res.all_failed and not d.rows()
    assert d.store(lambda s: s.owed_from("fake")) and not any("FAIL" in x or "OK  " in x for x in d.lines)


def test_look_of_every_row():
    """Cells copy the style of the first one that looks alike; each must still end up with its own."""
    def row(n, **kw):
        return {"uid": f"u{n}", "source_id": "fake", "regulator": "SEBI", "title": f"Title {n}", "date": ago(n), "url": f"https://x/{n}", "doc_type": "Circular",
                "ref_no": "", "pdf_url": "", "local_pdf": "", "tags": [], "first_seen": datetime(2026, 1, 1), **kw}
    rows = [row(1, regulator="RBI", pdf_url="https://x/1.pdf"), row(2, tags=["Posted late", excel.KEY_TAG]), row(3, tags=["Deadline / Extension"], url=""),
            row(4, title="=1+1", regulator="Nobody"), row(5, date=None, local_pdf=str(Path(tempfile.mkdtemp()) / "a.pdf"))]
    out = Path(tempfile.mkdtemp()) / "t.xlsx"
    excel.write_tracker(out, rows, {"u1"}, [], {}, run_uids={r["uid"] for r in rows}, user_cols={"u3": {"Due": "2026-12-31", "Notes": "x", "Status": "", "Owner": ""}}, premerged=True)
    ws, tab = load_workbook(out)[HISTORY_SHEET], lambda reg: excel.FILE_TABS.get(reg, ("#" + excel.INK2,))[0].lstrip("#")
    assert ws.max_row == 10 and tab("RBI") != tab("SEBI")
    for n in range(6, 11):
        c = {h: ws.cell(n, at) for h, at in COL.items()}
        r = next(r for r in rows if r["uid"] == c["UID"].value)
        body, bold = ("Segoe UI", 10, excel.INK), "Segoe UI Semibold"
        want = dict.fromkeys(COL, (body, None)) | dict.fromkeys(("Type", "Reference", "Topic", "Also at"), (("Segoe UI", 9.5, excel.INK2), True)) \
            | dict.fromkeys(("Owner", "Notes"), (body, True)) | {"Title": (("Sitka Text", 10.5, excel.INK), True), "Regulator": ((bold, 10, tab(r["regulator"])), None)}
        if c["New"].value:
            want["New"] = ((bold, 9.5, {"New": excel.VIOLET, "Late": excel.AMBER}[c["New"].value]), None)
        if c["Key change"].value:
            want["Key change"] = ((bold, 9.5, {"Key change": excel.ACCENT, "Deadline": excel.AMBER}[c["Key change"].value]), None)
        if c["PDF"].value:
            want["PDF"] = (("Segoe UI", 10, excel.ACCENT), None)
        for h, (font, wrap) in want.items():
            x = c[h]
            assert ((x.font.name, x.font.sz, x.font.color.rgb[2:]), x.alignment.wrap_text) == (font, wrap) and x.alignment.vertical == "top", (r["uid"], h)
            assert x.border.bottom.style == "thin" and x.number_format == ("DD-MMM-YY" if h in ("Date", "Due") else "General"), (r["uid"], h)
        assert (c["PDF"].font.underline == "single") == bool(c["PDF"].value) and c["Title"].data_type == "s"
        assert (c["Title"].hyperlink and c["Title"].hyperlink.target) == (r["url"] or None)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
