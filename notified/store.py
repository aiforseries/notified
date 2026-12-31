"""History of every item ever fetched (SQLite), so the tracker accumulates and 'new' can be flagged."""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from pathlib import Path

from .models import Item

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
  uid TEXT PRIMARY KEY, source_id TEXT, regulator TEXT, title TEXT, date TEXT, url TEXT,
  doc_type TEXT, ref_no TEXT, pdf_url TEXT, tags TEXT, first_seen TEXT, local_pdf TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS coverage (source_id TEXT PRIMARY KEY, covered_from TEXT);
CREATE TABLE IF NOT EXISTS user_meta (uid TEXT PRIMARY KEY, status TEXT DEFAULT '', owner TEXT DEFAULT '',
  notes TEXT DEFAULT '', updated TEXT);
CREATE TABLE IF NOT EXISTS user_extra (uid TEXT PRIMARY KEY, due TEXT DEFAULT '', stamps TEXT DEFAULT '', updated TEXT);
CREATE TABLE IF NOT EXISTS dismissed_due (uid TEXT PRIMARY KEY, due TEXT);
CREATE TABLE IF NOT EXISTS source_span (source_id TEXT PRIMARY KEY, covered_to TEXT, owed_from TEXT);
CREATE TABLE IF NOT EXISTS doc_group (uid TEXT PRIMARY KEY, main TEXT);
CREATE TABLE IF NOT EXISTS tracker_file (file TEXT PRIMARY KEY, sig TEXT, mtime REAL, written TEXT);
CREATE TABLE IF NOT EXISTS tracker_seen (file TEXT, sheet TEXT, uid TEXT, status TEXT, owner TEXT, due TEXT, notes TEXT,
  PRIMARY KEY (file, sheet, uid));
CREATE TABLE IF NOT EXISTS source_partial (source_id TEXT PRIMARY KEY, runs INTEGER, last_read TEXT, last_full TEXT,
  complete INTEGER);
CREATE TABLE IF NOT EXISTS source_check (source_id TEXT PRIMARY KEY, last_ok TEXT DEFAULT '', last_count INTEGER DEFAULT 0,
  last_item_date TEXT DEFAULT '', last_error_at TEXT DEFAULT '', last_error TEXT DEFAULT '',
  partial INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS last_run (uid TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS clients (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, type TEXT, data TEXT, created TEXT,
  updated TEXT);
CREATE TABLE IF NOT EXISTS client_match (client_id INTEGER, uid TEXT, state TEXT, updated TEXT, PRIMARY KEY (client_id, uid));
CREATE TABLE IF NOT EXISTS filings_state (client_id INTEGER, filing_key TEXT, state TEXT DEFAULT 'open', filed_on TEXT DEFAULT '',
  ack TEXT DEFAULT '', note TEXT DEFAULT '', due_override TEXT DEFAULT '', reason TEXT DEFAULT '', moved_by TEXT DEFAULT '',
  steps TEXT DEFAULT '', snap TEXT DEFAULT '', updated TEXT, PRIMARY KEY (client_id, filing_key));
CREATE TABLE IF NOT EXISTS client_events (id INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER, event_id TEXT, date TEXT,
  extra TEXT DEFAULT '', snap TEXT DEFAULT '', created TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS client_manual (id INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER, name TEXT, due TEXT,
  created TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS client_told (client_id INTEGER, what TEXT, day TEXT, updated TEXT, PRIMARY KEY (client_id, what));
CREATE TABLE IF NOT EXISTS client_agm (client_id INTEGER, fy TEXT, date TEXT, updated TEXT, PRIMARY KEY (client_id, fy));
CREATE TABLE IF NOT EXISTS jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER, kind TEXT, filing_key TEXT DEFAULT '',
  state TEXT DEFAULT 'open', step TEXT DEFAULT 'read', data TEXT DEFAULT '', created TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS job_papers (id INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER, job_id INTEGER, name TEXT,
  source TEXT DEFAULT 'client', state TEXT DEFAULT 'want', file TEXT DEFAULT '', size INTEGER DEFAULT 0, sha TEXT DEFAULT '',
  enclose INTEGER DEFAULT 0, created TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS job_letters (id INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER, job_id INTEGER, kind TEXT,
  data TEXT DEFAULT '', created TEXT, updated TEXT);
CREATE TABLE IF NOT EXISTS job_log (id INTEGER PRIMARY KEY AUTOINCREMENT, client_id INTEGER, job_id INTEGER, text TEXT,
  created TEXT, updated TEXT);
"""
# doc_group: the entries that are one document in the register (main = the row's uid), so a stamp reaches all of them.
# tracker_seen: what each tracker cell held when last read or written.
# user_extra and source_span belong with user_meta and coverage, but v0.5 and earlier insert into those by position: a
# new column there would break a copy of the old version that is still in the tray. Never add columns to old tables.
# user_extra.stamps: {column: when it last changed}, valid while user_extra.updated equals user_meta.updated.
# clients.data: the profile as JSON. filings_state: only what the user recorded; due dates are worked out from the rules.
# client_told: what was written to a client about, as the user said: the uid of an update, or "digest:" and the period.
# filings_state.snap and client_events.snap: how it read then, so a record outlives a change of the rules. Ids are never
# used again (AUTOINCREMENT), as filing keys contain them.
# jobs: what a notice says, as JSON; its reply date is that of the filing in filing_key and stands nowhere else (see jobs.py).
# job_papers.file: relative to the Papers folder, with "/".
CLIENT_TABLES = {"clients": ("id",), "client_match": ("client_id", "uid"), "filings_state": ("client_id", "filing_key"),
                 "client_events": ("id",), "client_manual": ("id",), "client_agm": ("client_id", "fy"), "client_told": ("client_id", "what"),
                 "jobs": ("id",), "job_papers": ("id",), "job_letters": ("id",), "job_log": ("id",)}
META_COLS = {"Status": "status", "Owner": "owner", "Due": "due", "Notes": "notes"}


def _stamps(raw: str | None, stamped: str | None, updated: str | None) -> dict[str, str]:
    """Edit times per column. An older version saves all its columns with one time and doesn't touch these."""
    st = json.loads(raw) if raw else {}
    return st if stamped == updated else {**dict.fromkeys(("status", "owner", "notes"), updated or ""), "due": st.get("due", "")}


class Stale(Exception):
    """What was to be undone has been changed since."""


def pdf_key(path: str | Path) -> str:
    return "/".join(str(path).replace("\\", "/").split("/")[-3:]).lower()


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, timeout=30)
        try:
            self.db.executescript(SCHEMA)
        except BaseException:
            self.db.close()   # Windows will not replace a damaged file that is still open here
            raise

    def upsert(self, items: list[Item], run_ts: str) -> set[str]:
        """Insert/refresh items; returns uids that were never seen before."""
        new = set()
        for it in items:
            row = self.db.execute("SELECT uid FROM items WHERE uid=?", (it.uid,)).fetchone()
            vals = (it.source_id, it.regulator, it.title, it.date.isoformat() if it.date else "", it.url,
                    it.doc_type, it.ref_no, it.pdf_url, json.dumps(it.tags))
            if row:
                self.db.execute("UPDATE items SET source_id=?,regulator=?,title=?,date=?,url=?,doc_type=?,ref_no=?,"
                                "pdf_url=COALESCE(NULLIF(?,''),pdf_url),tags=? WHERE uid=?", (*vals, it.uid))
            else:
                self.db.execute("INSERT INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (it.uid, *vals, run_ts, ""))
                new.add(it.uid)
        self.db.commit()
        return new

    def known(self, source_id: str) -> set[str]:
        """UIDs already recorded for a source (empty set = source never run before)."""
        return {r[0] for r in self.db.execute("SELECT uid FROM items WHERE source_id=?", (source_id,))}

    def covered_from(self, source_id: str) -> date | None:
        """Earliest date this source has been scanned from (falls back to its oldest stored item)."""
        r = self.db.execute("SELECT covered_from FROM coverage WHERE source_id=?", (source_id,)).fetchone()
        if not r:
            r = self.db.execute("SELECT MIN(date) FROM items WHERE source_id=? AND date<>''", (source_id,)).fetchone()
        return date.fromisoformat(r[0]) if r and r[0] else None

    def covered_to(self, source_id: str, name: str = "") -> date | None:
        """Day this source was last read successfully; None if it never was. Databases from before v0.6 didn't record it
        (and a date after today was written with a wrong clock): then the latest day it certainly had been read by. That
        can only be too early, so at worst a period is read twice."""
        r = self.db.execute("SELECT covered_to FROM source_span WHERE source_id=?", (source_id,)).fetchone()
        today = date.today()
        if r and r[0] and date.fromisoformat(r[0]) <= today:
            return date.fromisoformat(r[0])
        known = [t for (t,) in self.db.execute(
            "SELECT DISTINCT substr(first_seen,1,10) FROM items WHERE source_id=? UNION "
            "SELECT covered_from FROM coverage WHERE source_id=?", (source_id, source_id))]
        if name and any(e.get("name") == name and e.get("status") == "OK" for e in json.loads(self.kv_get("run_log", "[]"))):
            known.append(self.kv_get("last_run")[:10])
        return max((d for d in map(date.fromisoformat, filter(None, known)) if d <= today), default=None)

    def keep_covered_to(self, names: dict[str, str]):
        """Write down covered_to() for sources read by an older version, before a new run log replaces what it is
        worked out from. names: {source_id: name}"""
        todo = [r[0] for r in self.db.execute("SELECT source_id FROM coverage WHERE source_id NOT IN "
                                              "(SELECT source_id FROM source_span WHERE covered_to IS NOT NULL)")]
        found = {sid: self.covered_to(sid, names.get(sid, "")) for sid in todo}
        for sid, d in found.items():
            if d:
                self._set_span(sid, "covered_to", d)
        self.db.commit()

    def _set_span(self, source_id: str, col: str, d: date):
        self.db.execute(f"INSERT INTO source_span (source_id, {col}) VALUES (?,?) "
                        f"ON CONFLICT(source_id) DO UPDATE SET {col}=excluded.{col}", (source_id, d.isoformat()))

    def owed_from(self, source_id: str) -> date | None:
        """Where the period starts that was asked of this source and not read since, because it failed."""
        r = self.db.execute("SELECT owed_from FROM source_span WHERE source_id=?", (source_id,)).fetchone()
        return date.fromisoformat(r[0]) if r and r[0] else None

    def mark_owed(self, source_id: str, since: date):
        self._set_span(source_id, "owed_from", min(since, self.owed_from(source_id) or since))
        self.db.commit()

    def partial_reads(self, source_id: str) -> dict | None:
        """How a source that still owes a period has been read since: {runs: incomplete reads so far, last_read: day of
        the last read, last_full: day the whole owed period was last tried, complete: did the last read miss nothing}."""
        r = self.db.execute("SELECT runs, last_read, last_full, complete FROM source_partial WHERE source_id=?",
                            (source_id,)).fetchone()
        return dict(runs=r[0], last_read=date.fromisoformat(r[1]), last_full=date.fromisoformat(r[2]),
                    complete=bool(r[3])) if r else None

    def mark_partial(self, source_id: str, day: date, *, full: bool, complete: bool):
        """Record a read that doesn't settle the owed period; mark_covered() ends the series."""
        p = self.partial_reads(source_id)
        self.db.execute("INSERT OR REPLACE INTO source_partial VALUES (?,?,?,?,?)", (
            source_id, (p["runs"] if p else 0) + (not complete), day.isoformat(),
            (day if full or not p else p["last_full"]).isoformat(), complete))
        self.db.commit()

    def mark_covered(self, source_id: str, since: date, until: date | None = None, *, reset: bool = False):
        """Record that `since`..`until` was read. reset: it doesn't join on to what was covered before."""
        cur = None if reset else self.covered_from(source_id)
        self.db.execute("INSERT OR REPLACE INTO coverage (source_id, covered_from) VALUES (?,?)",
                        (source_id, (min(cur, since) if cur else since).isoformat()))
        self.db.execute("INSERT OR REPLACE INTO source_span (source_id, covered_to) VALUES (?,?)",
                        (source_id, (until or date.today()).isoformat()))
        self.db.execute("DELETE FROM source_partial WHERE source_id=?", (source_id,))
        self.db.commit()

    # ----- a run that was cut short -----
    def begin_run(self, run_ts: str) -> list[str]:
        """Note that a run is storing items; end_run() clears it. Returns earlier runs that never got that far."""
        open_runs = json.loads(self.kv_get("unfinished", "[]"))
        self.kv_set("unfinished", json.dumps([*open_runs, run_ts]))
        return open_runs

    def adopt(self, runs: list[str], run_ts: str) -> set[str]:
        """Items first stored by runs that were cut short count as found by this one, as nobody was told about them."""
        uids = {u for ts in runs for (u,) in self.db.execute("SELECT uid FROM items WHERE first_seen=?", (ts,))}
        with self.db:
            self.db.executemany("UPDATE items SET first_seen=? WHERE uid=?", [(run_ts, u) for u in uids])
            self.db.execute("INSERT OR REPLACE INTO kv VALUES ('unfinished', ?)", (json.dumps([run_ts]),))
        return uids

    def end_run(self):
        self.kv_set("unfinished", "[]")

    # ----- how each source is doing -----
    def source_state(self) -> dict[str, dict]:
        """{source_id: {last_ok, last_count, last_item_date, last_error_at, last_error, partial}}. The error is cleared by
        the next complete check; partial = the last check read only some of the source (last_error says what is missing).
        Sources only checked by an older version report when they last yielded something new."""
        cols = ("last_ok", "last_count", "last_item_date", "last_error_at", "last_error", "partial")
        out = {sid: dict(zip(cols, (*r, bool(p)))) for sid, *r, p in
               self.db.execute(f"SELECT source_id, {', '.join(cols)} FROM source_check")}
        for sid, seen, newest in self.db.execute(
                "SELECT source_id, MAX(first_seen), MAX(CASE WHEN date<=? THEN date END) FROM items GROUP BY source_id",
                (date.today().isoformat(),)):
            s = out.setdefault(sid, dict(zip(cols, (seen or "", 0, "", "", "", False))))
            s["last_item_date"] = max(s["last_item_date"], newest or "")
        return out

    def mark_source(self, source_id: str, when: str, *, count: int = 0, newest: str = "", error: str = "", partial: bool = False):
        """Record one check of a source: read (`count` items), failed (`error`), or both when only `partial`ly read."""
        self.db.execute("INSERT OR IGNORE INTO source_check (source_id, last_ok) SELECT ?, COALESCE(MAX(first_seen),'') "
                        "FROM items WHERE source_id=? AND first_seen<?", (source_id, source_id, when))
        if not error or partial:
            self.db.execute("UPDATE source_check SET last_count=?, last_item_date=MAX(last_item_date,?) WHERE source_id=?",
                            (count, newest, source_id))
        if not error:
            self.db.execute("UPDATE source_check SET last_ok=? WHERE source_id=?", (when, source_id))
        self.db.execute("UPDATE source_check SET last_error_at=?, last_error=?, partial=? WHERE source_id=?",
                        (when if error else "", error, partial, source_id))
        self.db.commit()

    # ----- what the latest run fetched -----
    def set_last_run(self, uids: set[str], since: date, run_ts: str):
        self.db.execute("DELETE FROM last_run")
        self.db.executemany("INSERT OR IGNORE INTO last_run VALUES (?)", [(u,) for u in uids])
        self.db.executemany("INSERT OR REPLACE INTO kv VALUES (?,?)", [("last_since", since.isoformat()), ("last_run", run_ts)])
        self.db.commit()

    def last_run(self) -> tuple[set[str], date | None, str]:
        uids = {r[0] for r in self.db.execute("SELECT uid FROM last_run")}
        kv = dict(self.db.execute("SELECT k, v FROM kv").fetchall())
        since = date.fromisoformat(kv["last_since"]) if kv.get("last_since") else None
        return uids, since, kv.get("last_run", "")

    def kv_get(self, k: str, default: str = "") -> str:
        r = self.db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
        return r[0] if r else default

    def kv_set(self, k: str, v: str):
        self.db.execute("INSERT OR REPLACE INTO kv VALUES (?,?)", (k, v))
        self.db.commit()

    # ----- Status / Owner / Due / Notes: this table is the truth, the tracker is a copy (see usercols) -----
    def user_meta(self) -> dict[str, dict]:
        cur = self.db.execute("SELECT m.uid, m.status, m.owner, m.notes, x.due, m.updated FROM user_meta m "
                              "LEFT JOIN user_extra x ON x.uid=m.uid")
        return {u: {"Status": s or "", "Owner": o or "", "Notes": n or "", "Due": d or "", "updated": t or ""}
                for u, s, o, n, d, t in cur}

    def set_user_meta(self, uid: str, *, status: str | None = None, owner: str | None = None, notes: str | None = None,
                      due: str | None = None, updated: str | None = None):
        """Set some of an entry's columns; None leaves that one as it is. Applies to every source's copy of the same
        document. due is an ISO date or ""."""
        self.set_user_meta_many([uid], status=status, owner=owner, notes=notes, due=due, updated=updated)

    def set_user_meta_many(self, uids: list[str], *, status: str | None = None, owner: str | None = None,
                           notes: str | None = None, due: str | None = None, updated: str | None = None):
        """set_user_meta for several entries in one transaction."""
        if due:
            due = date.fromisoformat(due[:10]).isoformat()  # ValueError for anything that isn't a date
        changes = {k: v for k, v in (("status", status), ("owner", owner), ("due", due), ("notes", notes)) if v is not None}
        with self.db:
            for m in dict.fromkeys(m for uid in uids for m in self.group(uid)):
                self.put_meta(m, changes, updated or datetime.now().isoformat())

    def put_meta(self, uid: str, changes: dict[str, str], when: str):
        """Write one row, stamping only the columns whose value changes. The caller commits."""
        r = self.db.execute("SELECT m.status, m.owner, x.due, m.notes, x.stamps, x.updated, m.updated FROM user_meta m "
                            "LEFT JOIN user_extra x ON x.uid=m.uid WHERE m.uid=?", (uid,)).fetchone()
        old = dict(zip(META_COLS.values(), r)) if r else {}
        changed = {k: v for k, v in changes.items() if not r or (old[k] or "") != v}
        if r and not changed:
            return
        stamps = {**_stamps(*r[4:]), **dict.fromkeys(changed, when)} if r else dict.fromkeys(changed, when)
        new = {**dict.fromkeys(META_COLS.values(), ""), **{k: v or "" for k, v in old.items()}, **changed}
        self.db.execute("INSERT OR REPLACE INTO user_meta (uid, status, owner, notes, updated) VALUES (?,?,?,?,?)",
                        (uid, new["status"], new["owner"], new["notes"], when))
        self.db.execute("INSERT OR REPLACE INTO user_extra (uid, due, stamps, updated) VALUES (?,?,?,?)",
                        (uid, new["due"], json.dumps(stamps), when))

    def meta_stamps(self) -> dict[str, dict[str, str]]:
        """{uid: {Status: when it last changed, ...}}; rows written by an older version have one time for all columns."""
        out = {}
        for uid, *r in self.db.execute("SELECT m.uid, x.stamps, x.updated, m.updated FROM user_meta m "
                                       "LEFT JOIN user_extra x ON x.uid=m.uid"):
            st = _stamps(*r)
            out[uid] = {c: st.get(k) or r[2] or "" for c, k in META_COLS.items()}
        return out

    def dismissed_due(self) -> dict[str, str]:
        """{uid: suggested date the user turned down}"""
        return dict(self.db.execute("SELECT uid, due FROM dismissed_due").fetchall())

    def set_dismissed_due(self, uids: list[str], iso_by_uid: dict[str, str] | None):
        """Remember that the suggested dates of these entries are wrong; None (or no date for a uid) brings them back.
        Applies to every source's copy of the same document."""
        with self.db:
            for uid in uids:
                iso = (iso_by_uid or {}).get(uid)
                for m in self.group(uid):
                    if iso:
                        self.db.execute("INSERT OR REPLACE INTO dismissed_due VALUES (?,?)", (m, iso))
                    else:
                        self.db.execute("DELETE FROM dismissed_due WHERE uid=?", (m,))

    def group(self, uid: str) -> list[str]:
        """uid and the other entries that are the same document (as of the last time the tracker was written)."""
        r = self.db.execute("SELECT uid FROM doc_group WHERE main=(SELECT main FROM doc_group WHERE uid=?)", (uid,)).fetchall()
        return [uid, *(m for (m,) in r if m != uid)]

    def set_groups(self, groups: list[list[str]]):
        """groups: the member uids of each document reported by several sources, main entry first. The caller commits."""
        self.db.execute("DELETE FROM doc_group")
        self.db.executemany("INSERT OR REPLACE INTO doc_group VALUES (?,?)", [(m, g[0]) for g in groups for m in g])

    # ----- what the tracker file held when last read or written -----
    def tracker_file(self, name: str) -> dict | None:
        r = self.db.execute("SELECT sig, mtime, written FROM tracker_file WHERE file=?", (name,)).fetchone()
        return {"sig": r[0], "mtime": r[1], "written": r[2] or ""} if r else None

    def tracker_files(self) -> list[str]:
        """Tracker files read or written so far, most recently written first."""
        return [r[0] for r in self.db.execute("SELECT file FROM tracker_file ORDER BY written DESC")]

    def tracker_seen(self, name: str) -> dict[tuple[str, str], dict[str, str]]:
        """{(sheet, uid): {Status, Owner, Due, Notes}}"""
        cur = self.db.execute("SELECT sheet, uid, status, owner, due, notes FROM tracker_seen WHERE file=?", (name,))
        return {(s, u): dict(zip(META_COLS, (v or "" for v in vals))) for s, u, *vals in cur}

    def set_tracker_seen(self, name: str, sheets: dict[str, dict[str, dict]], sig: str, mtime: float, written: str | None = None):
        """Replace the snapshot of one file. The caller commits."""
        keep = self.tracker_file(name)
        self.forget_tracker(name)
        self.db.execute("INSERT INTO tracker_file VALUES (?,?,?,?)",
                        (name, sig, mtime, written or (keep["written"] if keep else "")))
        self.db.executemany("INSERT OR REPLACE INTO tracker_seen VALUES (?,?,?,?,?,?,?)", [
            (name, sheet, uid, *(v.get(c, "") for c in META_COLS)) for sheet, rows in sheets.items() for uid, v in rows.items()])

    def forget_tracker(self, name: str):
        self.db.execute("DELETE FROM tracker_file WHERE file=?", (name,))
        self.db.execute("DELETE FROM tracker_seen WHERE file=?", (name,))

    # ----- clients and their filings (see CLIENT_TABLES) -----
    def rows(self, table: str, **where) -> list[dict]:
        """Rows of one of the client tables."""
        cols = [c[1] for c in self.db.execute(f"PRAGMA table_info({table})")]
        cond = " AND ".join(f"{k}=?" for k in where) or "1"
        return [dict(zip(cols, r)) for r in self.db.execute(f"SELECT * FROM {table} WHERE {cond} ORDER BY rowid", tuple(where.values()))]

    def write_rows(self, changes: list[tuple[str, dict, dict | None]]) -> list[tuple]:
        """Write several rows of the client tables in one transaction: (table, key, values), where the values are laid
        over the row that is there, and None deletes it. A key without an id adds a row. Key and values may be functions
        of what was written so far, for a row that needs the id of another new one. Returns
        [(table, key, row before, row after)], which undo_rows() takes back."""
        done = []
        self._begin()
        try:
            for table, key, values in changes:
                key, values = (x(done) if callable(x) else x for x in (key, values))
                before = self._row(table, key)
                if values is None:
                    after = None
                    self._put_row(table, key, None)
                else:
                    after = {**(before or key), **values, "updated": datetime.now().isoformat()}
                    new = self._put_row(table, key, after)
                    if key.get("id", 0) is None:
                        key = {"id": new}
                    after = self._row(table, key)
                done.append((table, key, before, after))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise
        return done

    def undo_rows(self, done: list[tuple], empty: list[tuple[str, tuple]] = (), but: tuple[str, ...] = ()):
        """Put back what write_rows() replaced: all of it, or, if any of it was changed since, nothing (Stale).
        empty: (query, values) pairs that must still find nothing, for what has come to depend on the rows. but: columns
        that may have changed (the number typed right after marking something filed)."""
        self._begin()
        try:
            # a row written twice in one go: its first state is what comes back, its last is what must still be there
            last = {(t, tuple(k.items())): after for t, k, _, after in done}
            def same(a, b):
                return a == b or bool(a and b) and all(a[c] == b[c] for c in a if c not in but and not (but and c == "updated"))
            if any(not same(self._row(t, dict(k)), after) for (t, k), after in last.items()) \
                    or any(self.db.execute(q, v).fetchone() for q, v in empty):
                raise Stale
            for t, k, before, _ in reversed(done):
                self._put_row(t, k, before)
            for t, k, before, _ in done:
                owner = before and before.get("client_id")
                if owner and not self._row("clients", {"id": owner}):
                    raise Stale
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    def _begin(self):
        self.db.commit()
        self.db.execute("BEGIN IMMEDIATE")

    def _row(self, table: str, key: dict) -> dict | None:
        assert tuple(key) == CLIENT_TABLES[table]
        return next(iter(self.rows(table, **key)), None)

    def _put_row(self, table: str, key: dict, row: dict | None) -> int:
        if row is None:
            self.db.execute(f"DELETE FROM {table} WHERE {' AND '.join(f'{k}=?' for k in key)}", tuple(key.values()))
            return 0
        return self.db.execute(f"INSERT OR REPLACE INTO {table} ({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                               tuple(row.values())).lastrowid

    # ----- saved PDFs -----
    def pdf_claims(self) -> dict[str, dict[str, str]]:
        """{file: {uid: pdf_url}} for every saved PDF, the file as "regulator/month/name" (the folder may have moved)."""
        out: dict[str, dict[str, str]] = {}
        for uid, url, local in self.db.execute("SELECT uid, pdf_url, local_pdf FROM items WHERE local_pdf<>''"):
            out.setdefault(pdf_key(local), {})[uid] = url or ""
        return out

    def set_pdf(self, uid: str, pdf_url: str, local: str):
        self.db.execute("UPDATE items SET pdf_url=COALESCE(NULLIF(?,''),pdf_url), local_pdf=? WHERE uid=?", (pdf_url, local, uid))
        self.db.commit()

    def all_rows(self) -> list[dict]:
        cur = self.db.execute("SELECT * FROM items ORDER BY date DESC, first_seen DESC")
        cols = [c[0] for c in cur.description]
        out = []
        for r in cur.fetchall():
            d = dict(zip(cols, r))
            d["tags"] = json.loads(d["tags"] or "[]")
            d["date"] = date.fromisoformat(d["date"]) if d["date"] else None
            d["first_seen"] = datetime.fromisoformat(d["first_seen"]) if d["first_seen"] else None
            out.append(d)
        return out

    def close(self):
        self.db.close()
