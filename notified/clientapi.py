"""The part of the page's Api that deals with clients, filings, events, client digests and backups (see webapp.Api).

Every call answers {"ok": True, ...} or {"ok": False, "error": "a sentence for the user"}. A dialog the user closed is
{"ok": True, "cancelled": True}. Changes that can be taken back return an `undo` token; undoing refuses when the same
thing has been changed since, rather than overwrite the later change."""
from __future__ import annotations

import functools
import inspect
import json
import logging
import os
import sqlite3
import threading
import uuid
from collections import Counter, OrderedDict
from datetime import date, datetime, timedelta
from pathlib import Path

import webview

from . import backup, clients as cl, duedates, filings as fl, jobs, papers
from .clients import Problem, one, public
from .compliance import area_order, book, fy_end, is_agm, parse_fy
from .excel import STATUS_CHOICES
from .filings import FILED, OPEN, Engine
from .store import CLIENT_TABLES, Stale, Store
from .tagger import NOISE_TAGS
from .usercols import combined

log = logging.getLogger("notified.web")

ACTION, IRRELEVANT = STATUS_CHOICES[1], STATUS_CHOICES[3]
STRIP_DAYS = 23
KEEP_UNDO = 100
SCREENS = ("Today", "Work", "Register", "Clients", "Calendar", "Digest", "Sources", "Settings")


def _call(writes: bool = False):
    """Turns what goes wrong into a sentence. writes: finish() waits for it, and only one runs at a time."""
    def wrap(fn):
        @functools.wraps(fn)
        def call(self, *a, **k):
            try:
                if writes:
                    with self._writing(), self._data_lock:
                        out = fn(self, *a, **k)
                else:
                    out = fn(self, *a, **k)
                return {"ok": True, **(out or {})}
            except Problem as e:
                return {"ok": False, "error": str(e)}
            except Stale:
                return {"ok": False, "error": "This has been changed since, so it can't be undone."}
            except sqlite3.OperationalError as e:
                log.exception(fn.__name__)
                busy = "locked" in str(e) or "busy" in str(e)
                return {"ok": False, "error": "The app is busy saving something else. Try again in a moment." if busy
                        else f"The app's data can't be reached: {e}."}
            except sqlite3.DatabaseError:
                log.exception(fn.__name__)
                return {"ok": False, "error": "The app's data file is damaged. Restore a backup under Settings."}
            except PermissionError as e:
                log.exception(fn.__name__)
                return {"ok": False, "error": f"{Path(e.filename).name if e.filename else 'A file'} can't be written. "
                                              "Close it if it is open in another program, then try again."}
            except OSError as e:
                log.exception(fn.__name__)
                return {"ok": False, "error": f"The file could not be read or written: {e.strerror or e}."}
            except Exception as e:  # noqa: BLE001
                log.exception(fn.__name__)
                return {"ok": False, "error": f"Something went wrong ({type(e).__name__}). Nothing was changed."}
        call.__signature__ = inspect.signature(fn)  # pywebview reads the parameters without following __wrapped__
        return call
    return wrap


_LONG = ("steps", "keepReady", "law", "source", "who", "ruleNote", "questions")


def _brief(filings: list[dict]) -> list[dict]:
    """Without the texts that only the filing's own panel shows: for 300 clients they come to 20 MB on the Today screen."""
    return [{k: v for k, v in f.items() if k not in _LONG} for f in filings]


def _day(v, what: str) -> date:
    return cl.to_date(v, what)


class ClientApi:
    def _init_clients(self):
        self._data_lock = threading.RLock()
        self._undos: OrderedDict[str, tuple] = OrderedDict()
        self._imports: OrderedDict[str, list[dict]] = OrderedDict()
        self._restores: OrderedDict[str, Path] = OrderedDict()
        self._matches = cl.Matches()

    def _forget(self):
        """Another database is in use from here on (a restore, another folder): nothing remembered of the old one holds."""
        with self._data_lock:
            self._undos.clear()
            self._imports.clear()
            self._matches.clear()
            self._notices.clear()
            self._cat = None

    # ---------- plumbing ----------
    def _data(self) -> Store:
        """The database, made if this is the first thing the user does. The caller closes it."""
        return Store(self._out() / "history.db")

    def _keep(self, what: OrderedDict, value) -> str:
        token = uuid.uuid4().hex
        what[token] = value
        while len(what) > KEEP_UNDO:
            what.popitem(last=False)
        return token

    def _write(self, st: Store, changes: list, empty=(), but=()) -> str:
        """Write rows and return the token that takes them back."""
        return self._keep(self._undos, (st.write_rows(changes), list(empty), tuple(but)))

    @_call(writes=True)
    def undo(self, token: str):
        got = self._undos.get(token)
        if not got:
            raise Problem("That can no longer be undone.")
        st = self._data()
        try:
            for table, key, before, after in got[0]:   # the name may have been given to another client meanwhile
                if table == "clients" and before and (after is None or after["name"] != before["name"]):
                    cl.check_unused(before["name"], cl.load(st), key["id"])
            moved = papers.take_back(self._out(), got[3]) if len(got) > 3 else []   # files that were added or removed
            try:
                st.undo_rows(got[0], got[1], got[2])
            except BaseException:
                papers.put_back(self._out(), moved)
                raise
        except Stale:
            self._undos.pop(token, None)
            raise
        finally:
            st.close()
        self._undos.pop(token, None)   # kept if the database was busy, so that it can be tried again

    def _ask_file(self, kind, name: str = "", types: tuple = ()) -> str | None:
        """Path from a Windows dialog, or None when it was closed."""
        where = {"directory": str(self._out())} if kind != webview.FileDialog.OPEN else {}
        res = self._window.create_file_dialog(kind, save_filename=name, file_types=types, **where)
        return None if not res else res if isinstance(res, str) else res[0]

    @staticmethod
    def _show_file(path: Path):
        def show():
            try:
                os.startfile(str(path))  # noqa: S606 - a file or folder we just wrote
            except (OSError, AttributeError):   # no program for it: it is saved all the same
                log.warning("could not open %s", path)
        threading.Thread(target=show, daemon=True).start()   # Windows can take its time, or ask which program to use

    # ---------- updates ----------
    def _client_updates(self, st: Store, clients: list[dict]):
        """(catalog, user columns, {client id: {row uid: why}}, {client id: {row uid: "yes" / "no"}})"""
        cat, user = self._catalog(st), self._user_cols(st)
        why = self._matches.get(cat.key, cat.rows, clients, self._out() / "history.db")
        states: dict[int, dict[str, str]] = {c["id"]: {} for c in clients}
        for r in st.rows("client_match"):
            row = cat.member.get(r["uid"])
            if row and r["state"] and r["client_id"] in states:
                states[r["client_id"]][row["uid"]] = r["state"]
        return cat, user, why, states

    def _update_row(self, r: dict, cat, user: dict, dismissed: dict) -> dict:
        return self._row(r, cat, combined(r.get("member_uids") or [r["uid"]], user), self._suggested(r, cat, dismissed))

    @staticmethod
    def _current(rows, user: dict) -> set[str]:
        """The uids of the recent updates among these rows that aren't stamped Not relevant. Only they are asked about."""
        return {r["uid"] for r in rows if cl.recent(r) and combined(r.get("member_uids") or [r["uid"]], user)["Status"] != IRRELEVANT}

    @staticmethod
    def _to_confirm(why: dict, states: dict, current: set[str]) -> list[str]:
        """Current updates matched to a client that nobody has said yes or no to."""
        return [u for u in why if u in current and u not in states]

    @_call()
    def home(self):
        now = date.today()
        st = self._data()
        try:
            eng = Engine(st, book())
            clients = list(eng.clients.values())
            cat, user, why, states = self._client_updates(st, clients)
            dismissed = st.dismissed_due()
            skipped, last = st.kv_get("welcome_done"), st.kv_get("last_run")
            work, owner = [o for o in jobs.Desk(st, eng).all() if o["state"] == "open"], jobs.by_filing(st)
        finally:
            st.close()
        late, check, _ = eng.overdue()
        ahead = eng.window(now, now + timedelta(days=STRIP_DAYS - 1))
        todo = [f for f in ahead if f["state"] == OPEN]
        week_end = (now + timedelta(days=7)).isoformat()
        nxt = [f for f in todo if f["due"] > week_end and not f["maybe"]]
        if not nxt:
            nxt = [f for f in eng.window(now + timedelta(days=8), now + timedelta(days=400), include_done=False) if not f["maybe"]]
        dates = sorted({f["due"] for f in nxt})[:3]
        jobs.tag(owner, late, check, ahead, nxt)
        by_day: dict[str, list] = {}
        for f in ahead:
            if not f["maybe"]:
                by_day.setdefault(f["due"], []).append(f)

        names = {c["id"]: c["name"] for c in clients}
        near = {r["uid"] for r in cat.rows if cl.recent(r)}   # as on the client's own page
        hits: dict[str, list[dict]] = {}
        for cid in names:
            for uid in {*why.get(cid, {}), *states[cid]}:
                s = states[cid].get(uid, "")
                if s == "yes" or not s and uid in near:
                    hits.setdefault(uid, []).append({"id": cid, "name": names[cid], "why": why.get(cid, {}).get(uid) or "Added by you", "state": s})
        fresh = [r for r in cat.rows if cat.is_new(r)]
        status = {r["uid"]: combined(r.get("member_uids") or [r["uid"]], user)["Status"] for r in cat.rows}
        plain = [r for r in fresh if r["uid"] in cat.watch or r["uid"] in hits or not set(r["tags"]) & set(NOISE_TAGS)]
        shown = [r for r in plain if status[r["uid"]] != IRRELEVANT]
        shown.sort(key=lambda r: (r["uid"] in hits, r["date"] or date.min), reverse=True)
        enabled = self._enabled()
        bad = [{"id": sid, "name": self._source_name(sid), "state": h["state"], "error": h["lastError"]}
               for sid, h in self.source_health().items() if sid in enabled and h["state"] in ("partial", "error")]
        return {
            "date": now.isoformat(), "today": _brief([f for f in todo if f["due"] == now.isoformat()]),
            "overdue": _brief(late), "check": _brief(check),
            "week": _brief([f for f in todo if now.isoformat() < f["due"] <= week_end]), "next": _brief([f for f in nxt if f["due"] in dates]),
            "counts": {"new": len(plain), "forClients": sum(r["uid"] in hits for r in shown),
                       "toReview": sum(status[r["uid"]] in ("", STATUS_CHOICES[0]) for r in plain),
                       "action": sum(s == ACTION for s in status.values()), "clients": len(clients)},
            "strip": [{"date": d, "filings": _brief(by_day.get(d, []))} for d in ((now + timedelta(days=n)).isoformat() for n in range(STRIP_DAYS))],
            "updates": [{**self._update_row(r, cat, user, dismissed), "clients": sorted(hits.get(r["uid"], []), key=lambda c: c["name"].casefold())}
                        for r in shown[:60]],
            "work": work[:6], "workCount": len(work), "sources": {"bad": bad, "on": len(enabled)}, "lastFetch": last, "firstRun": not clients and not skipped}

    @_call(writes=True)
    def skip_welcome(self):
        st = self._data()
        try:
            st.kv_set("welcome_done", "1")
        finally:
            st.close()

    @_call()
    def update_clients(self, uid: str):
        """Which clients one update may affect, and the rest, so that one can be added by hand."""
        st = self._data()
        try:
            clients = cl.load(st)
            cat, _, why, states = self._client_updates(st, clients)
        finally:
            st.close()
        row = cat.member.get(uid)
        if not row:
            raise Problem("That update is no longer in the register.")
        on, off = [], []
        for c in clients:
            reason, s = why.get(c["id"], {}).get(row["uid"], ""), states[c["id"]].get(row["uid"], "")
            who = {"id": c["id"], "name": c["name"]}
            on.append({**who, "why": reason or "Added by you", "state": s}) if reason or s else off.append(who)
        return {"clients": on, "others": off}

    @_call(writes=True)
    def match(self, client_id: int, uid: str | list[str], state: str):
        """uid: one update, or several at once."""
        if state not in ("yes", "no", ""):
            raise Problem("Say whether the update affects this client.")
        st = self._data()
        try:
            one(st, client_id)
            member = self._catalog(st).member
            rows = [member.get(u) for u in ([uid] if isinstance(uid, str) else uid)]
            if not rows or None in rows:
                raise Problem("That update is no longer in the register.")
            return {"undo": self._write(st, [("client_match", {"client_id": client_id, "uid": m}, {"state": state} if state else None)
                                             for row in rows for m in row.get("member_uids") or [row["uid"]]])}
        finally:
            st.close()

    # ---------- clients ----------
    @_call()
    def client_options(self):
        return cl.options(book(), self._s.practice)

    @_call()
    def clients(self):
        st = self._data()
        try:
            eng = Engine(st, book())
            cat, user, why, states = self._client_updates(st, list(eng.clients.values()))
            owner = jobs.by_filing(st)
        finally:
            st.close()
        now = date.today()
        late = Counter(f["clientId"] for f in eng.overdue()[0])
        nxt: dict[int, dict] = {}
        asks = {i: dict.fromkeys(eng.questions(i)) for i in eng.clients}
        waiting = set(eng.clients)
        for far in (45, 400):   # most clients have something due soon, and a year of filings for each takes long
            for f in eng.window(now, now + timedelta(days=far), waiting, include_done=False):
                if f["maybe"]:   # of a recorded event
                    asks[f["clientId"]].update(dict.fromkeys(f["maybe"]))
                else:
                    nxt.setdefault(f["clientId"], _brief([f])[0])
            waiting -= nxt.keys()
        jobs.tag(owner, nxt.values())
        current = self._current(cat.rows, user)   # the same for every client
        return {"clients": [{**public(c), "toConfirm": len(self._to_confirm(why.get(i, {}), states[i], current)), "next": nxt.get(i),
                             "overdue": late[i], "toAsk": list(asks[i])} for i, c in eng.clients.items()]}

    @_call()
    def client_names(self):
        """For the lists a client is picked from: without the due dates and matches that make clients() slow."""
        st = self._data()
        try:
            return {"clients": [{k: c[k] for k in ("id", "name", "type", "owner")} for c in cl.load(st)]}
        finally:
            st.close()

    @_call()
    def client(self, client_id: int, earlier: bool = False):
        """earlier: also open filings from before the client was added to the app."""
        st = self._data()
        try:
            one(st, client_id)
            everyone = cl.load(st)
            eng = Engine(st, book(), client_id)
            cat, user, why, states = self._client_updates(st, everyone)
            dismissed, work, owner = st.dismissed_due(), jobs.Desk(st, eng, client_id).all(), jobs.by_filing(st)
        finally:
            st.close()
        c, now = eng.clients[client_id], date.today()
        every = eng.window(now - timedelta(days=fl.LOOK_BACK), now + timedelta(days=365), older=True)
        shown = [f for f in every if earlier or not eng.hidden(f)]
        rows = {r["uid"]: r for r in cat.rows}
        mine, said = why.get(client_id, {}), states[client_id]
        todo = self._to_confirm(mine, said, self._current((rows[u] for u in mine if u in rows), user))
        uids = [*todo, *(u for u, s in said.items() if s == "yes")]
        ups = sorted((rows[u] for u in uids), key=lambda r: (r["uid"] not in said, r["date"] or date.min), reverse=True)
        opt = cl.options(book())
        years = opt["agmYears"] if c["type"] in opt["agmTypes"] and any(
            f["fy"] for f in every) or c["agm"] else []
        years = sorted({*years[:2], *c["agm"]}, reverse=True)
        events = sorted((eng.event_info(e) for e in eng.events[client_id]), key=lambda e: e["date"], reverse=True)
        jobs.tag(owner, shown, *(e["filings"] for e in events))
        return {"client": public(c), "work": work, "filings": shown, "hiddenEarlier": len(every) - len(shown), "agm": [{"fy": y, "date": c["agm"].get(y, "")} for y in years],
                "updates": [{**self._update_row(r, cat, user, dismissed), "why": mine.get(r["uid"]) or "Added by you", "state": said.get(r["uid"], "")} for r in ups],
                "events": events}

    @_call(writes=True)
    def save_client(self, data: dict):
        """Adds a client, or, with an id, changes what `data` holds of one."""
        st = self._data()
        try:
            cid = data.get("id") if isinstance(data, dict) else None
            old = one(st, cid) if cid is not None else None
            profile = cl.clean(data, old)
            if not old or cl.same_name(old["name"]) != cl.same_name(profile["name"]):
                cl.check_unused(profile["name"], cl.load(st), cid)
            token = self._write(st, [cl.change(profile, cid)])
            cid = self._undos[token][0][0][1]["id"]
            if not old:
                self._undos[token] = (self._undos[token][0], self._empty_for(cid), ())
                st.kv_set("welcome_done", "1")
            return {"client": public(one(st, cid)), "undo": token}
        finally:
            st.close()

    @staticmethod
    def _empty_for(cid: int) -> list[tuple[str, tuple]]:
        """Adding a client can be undone only while nothing has been recorded for it."""
        return [(f"SELECT 1 FROM {t} WHERE client_id=?", (cid,)) for t in CLIENT_TABLES if t != "clients"]

    @_call()
    def client_record(self, client_id: int):
        """How much goes with a client that is deleted."""
        st = self._data()
        try:
            one(st, client_id)
            return {"filed": sum(s["state"] == FILED for s in st.rows("filings_state", client_id=client_id)),
                    **{k: len(st.rows(t, client_id=client_id)) for k, t in (("events", "client_events"), ("dates", "client_manual"), ("jobs", "jobs"))},
                    "papers": sum(bool(p["file"]) for p in st.rows("job_papers", client_id=client_id))}
        finally:
            st.close()

    @_call(writes=True)
    def delete_client(self, client_id: int):
        st = self._data()
        try:
            one(st, client_id)
            changes = [("clients", {"id": client_id}, None)]
            for t, key in CLIENT_TABLES.items():
                if t != "clients":
                    changes += [(t, {k: r[k] for k in key}, None) for r in st.rows(t, client_id=client_id)]
            return {"undo": self._write(st, changes)}
        finally:
            st.close()

    @_call(writes=True)
    def set_agm(self, client_id: int, fy: str, on: str):
        """The day the AGM for a financial year was held; "" forgets it. Filed filings keep their due dates."""
        st = self._data()
        try:
            eng = Engine(st, book(), client_id)
            row = cl.clean_agm(eng._client(client_id), str(fy).removeprefix("FY ").strip(), on)
            return {"undo": self._write(st, self._agm_rows(eng, client_id, {row[1]["fy"]: (row[2] or {}).get("date", "")}))}
        finally:
            st.close()

    # ---------- import ----------
    @_call()
    def import_clients_pick(self):
        path = self._ask_file(webview.FileDialog.OPEN, types=("Excel or CSV (*.xlsx;*.xlsm;*.csv;*.tsv;*.txt)", "All files (*.*)"))
        if not path:
            return {"cancelled": True}
        st = self._data()
        try:
            rows = cl.read_import(Path(path), cl.load(st))
        finally:
            st.close()
        return {"token": self._keep(self._imports, rows), "file": Path(path).name,
                "rows": [{**r, "data": public({"facts": {}, **r["data"]})} for r in rows]}

    @_call(writes=True)
    def import_clients(self, token: str, rows: list[int]):
        got = self._imports.get(token)
        if got is None:
            raise Problem("Choose the file again.")
        picked = [got[n] for n in dict.fromkeys(rows or []) if isinstance(n, int) and 0 <= n < len(got)]
        if not picked:
            raise Problem("Tick the clients to add.")
        st = self._data()
        try:
            taken = {cl.same_name(c["name"]): c["name"] for c in cl.load(st)}
            changes = []
            for r in picked:
                data = cl.clean(r["data"])   # says what is missing, should a row that can't be added be asked for
                key = cl.same_name(data["name"])
                if key in taken:
                    raise Problem(f"There is already a client called {taken[key]}. Untick it and try again.")
                taken[key] = data["name"]
                changes.append(cl.change(data))
            undo = self._write(st, changes)
            done = self._undos[undo][0]
            self._undos[undo] = (done, [q for _, k, _, _ in done for q in self._empty_for(k["id"])], ())
            st.kv_set("welcome_done", "1")
        finally:
            st.close()
        self._imports.pop(token, None)
        return {"added": len(changes), "undo": undo}

    @_call()
    def client_template(self):
        path = self._ask_file(webview.FileDialog.SAVE, "Notified clients.xlsx", ("Excel workbook (*.xlsx)",))
        if not path:
            return {"cancelled": True}
        path = Path(path) if path.lower().endswith(".xlsx") else Path(path + ".xlsx")
        with self._writing():
            cl.write_template(path)
        self._show_file(path)
        return {"path": str(path)}

    # ---------- filings ----------
    def _engine(self, client_id: int | None = None) -> Engine:
        return self._engine_owner(client_id)[0]

    def _engine_owner(self, client_id: int | None = None) -> tuple[Engine, dict]:
        """With which job each filing belongs to."""
        st = self._data()
        try:
            return Engine(st, book(), client_id), jobs.by_filing(st)
        finally:
            st.close()

    @_call()
    def filings(self, since: str, until: str, client_id: int | None = None, area: str | None = None, include_done: bool = True,
                earlier: bool = False):
        """Filings due in a period, and everything overdue. earlier: also the open ones Engine.hidden() leaves out."""
        lo, hi = _day(since, "start date"), _day(until, "end date")
        if hi < lo:
            raise Problem("The start date is after the end date.")
        if (hi - lo).days > 1100:
            raise Problem("Choose a period of up to three years.")
        eng, owner = self._engine_owner(client_id)
        if client_id is not None:
            eng._client(client_id)
        every = eng.window(lo, hi, None, area or None, include_done)
        shown = [f for f in every if earlier or not eng.hidden(f)]
        late, check, hidden = eng.overdue(None, area or None, earlier)
        jobs.tag(owner, shown, late, check)
        return {"filings": shown, "overdue": late, "check": check, "hiddenEarlier": max(hidden, len(every) - len(shown))}

    @staticmethod
    def _agm_rows(eng: Engine, cid: int, dates: dict[str, str]) -> list:
        """The rows that set the AGM date of some years ("" forgets it). That date is the one record of the AGM, so one that
        was marked as held follows it, or opens again when there is no date in the past any more."""
        rows, today = [], date.today().isoformat()
        for fy, on in dates.items():
            rows.append(("client_agm", {"client_id": cid, "fy": fy}, {"date": on} if on else None))
            for rid, rule in eng.book.rules.items():
                key = f"{rid}|{fy}"
                s = eng.states[cid].get(key) if is_agm(rule["due"]) else None
                if s and s["state"] == FILED and s["filed_on"] != on:
                    new = {"filed_on": on} if on and on <= today else {"state": OPEN, "filed_on": "", "ack": "", "snap": ""}
                    rows.append(("filings_state", {"client_id": cid, "filing_key": key}, new))
        return rows

    @staticmethod
    def _agm_follow(eng: Engine, row: tuple, change: dict) -> list:
        """Marking the AGM itself as held gives the date the annual filings are counted from; reopening it takes it back."""
        if not {"state", "filedOn"} & set(change):
            return []
        _, at, new = row
        cid, (rid, _, fy) = at["client_id"], at["filing_key"].partition("|")
        if rid not in eng.book.rules or not is_agm(eng.book.rules[rid]["due"]):
            return []
        c = eng.clients[cid]
        if new["state"] == FILED:
            return [cl.clean_agm(c, fy, new["filed_on"])]
        was = eng.one(cid, at["filing_key"])
        return [cl.clean_agm(c, fy, "")] if was["state"] == FILED and c["agm"].get(fy) == was["filedOn"] else []

    @staticmethod
    def _one(st: Store, client_id: int, key: str) -> dict:
        f = Engine(st, book(), client_id).one(client_id, key)
        jobs.tag(jobs.by_filing(st), [f])
        return f

    @_call(writes=True)
    def set_filing(self, client_id: int, key: str, change: dict):
        """change: any of state (open, filed, na), filedOn, ack, note, reason, due ("" puts the worked-out date back),
        stepsDone (numbers of the ticked steps)."""
        st = self._data()
        try:
            eng = Engine(st, book(), client_id)
            row = eng.changes(client_id, key, change)
            undo = self._write(st, [row, *self._agm_follow(eng, row, change), *jobs.follow(st, eng, [row])])
            return {"filing": self._one(st, client_id, key), "undo": undo}
        finally:
            st.close()

    @_call(writes=True)
    def set_filings(self, items: list[dict], change: dict):
        """The same change for several filings: all of them, or none if one can't be."""
        if not items:
            raise Problem("Pick at least one filing.")
        if not isinstance(change, dict) or set(change) & {"stepsDone", "ack"} and len(items) > 1:
            raise Problem("Each filing has its own number. Enter them one by one.")
        st = self._data()
        try:
            eng = Engine(st, book())
            changes = [eng.changes(c, k, change) for c, k in dict.fromkeys((i["clientId"], i["key"]) for i in items)]
            more = [x for c in changes for x in self._agm_follow(eng, c, change)]
            return {"changed": len(changes), "undo": self._write(st, [*changes, *more, *jobs.follow(st, eng, changes)], but=("ack",))}
        finally:
            st.close()

    @_call(writes=True)
    def add_manual(self, client_id: int, data: dict):
        name, due = cl.squash(data.get("name"))[:200], _day(data.get("due"), "due date").isoformat()
        if not name:
            raise Problem("Say what is due.")
        st = self._data()
        try:
            one(st, client_id)
            now = datetime.now().isoformat(timespec="seconds")
            undo = self._write(st, [("client_manual", {"id": None}, {"client_id": client_id, "name": name, "due": due, "created": now})])
            done = self._undos[undo][0]
            key = f"manual:{done[0][1]['id']}"
            note = str(data.get("note") or "").strip()
            if note:
                done += st.write_rows([Engine(st, book(), client_id).changes(client_id, key, {"note": note})])
                guard = []
            else:
                guard = [("SELECT 1 FROM filings_state WHERE client_id=? AND filing_key=?", (client_id, key))]
            self._undos[undo] = (done, guard, ())
            return {"filing": self._one(st, client_id, key), "undo": undo}
        finally:
            st.close()

    @_call(writes=True)
    def delete_manual(self, client_id: int, key: str):
        """Remove a date that was added by hand."""
        st = self._data()
        try:
            row = next((r for r in st.rows("client_manual", client_id=client_id) if f"manual:{r['id']}" == key), None)
            if not row:
                raise Problem("That date is no longer in the calendar.")
            return {"undo": self._write(st, [("client_manual", {"id": row["id"]}, None), ("filings_state", {"client_id": client_id, "filing_key": key}, None),
                                             *jobs.gone_with(st, client_id, key)])}
        finally:
            st.close()

    # ---------- something happened ----------
    @_call()
    def events(self):
        order = {a: n for n, a in enumerate(area_order(self._s.practice))}
        return {"events": sorted(book().events.values(), key=lambda e: order.get(e["forms"][0].get("area") or "Other", 99))}

    @_call()
    def preview_event(self, client_id: int, event_id: str, on: str, extra: dict | None = None, row_id: int | None = None):
        """row_id: the recorded event that is being changed."""
        eng = self._engine(client_id)
        old = next((e for e in eng.events[client_id] if e["id"] == row_id), None) if row_id is not None else None
        row = eng.event_row(client_id, event_id, on, extra, old)
        same = any(e["id"] != row_id and e["event_id"] == event_id and e["date"] == row["date"] for e in eng.events[client_id])
        out = {"filings": self._sorted(eng.event_filings(eng.clients[client_id], row, preview=True)), "already": same}
        if fl.is_agm_event(event_id):
            c, day = eng.clients[client_id], date.fromisoformat(row["date"])
            agm = c["agm"]
            if old and agm.get(fl.event_agm_year(old)) == old["date"]:   # a date this event gave doesn't settle its own year
                agm = {**agm, **self._agm_without(eng, client_id, old)}
                agm = {k: v for k, v in agm.items() if v}
            last, before = fl.agm_years(day)
            born = fl.d_or_none(c["incorporated"])
            late = before not in agm and agm.get(last) != row["date"] and not (born and born > fy_end(parse_fy(before)))
            fy = fl.event_agm_year(row)
            out.update(agmYear=fy, agmYears=[last, before] if late or fy == before else [last], follows=self._follows(eng, client_id, fy, row["date"]))
        return out

    @staticmethod
    def _agm_without(eng: Engine, cid: int, row: dict) -> dict[str, str]:
        """The AGM date of an event's year once that event is gone: that of the same AGM recorded again, or none."""
        fy = fl.event_agm_year(row)
        rest = [e for e in eng.events[cid] if e["id"] != row["id"] and fl.is_agm_event(e["event_id"]) and fl.event_agm_year(e) == fy]
        return {fy: max(rest, key=lambda e: e["id"])["date"] if rest else ""}

    @staticmethod
    def _follows(eng: Engine, cid: int, fy: str, on: str) -> list[dict]:
        """The year's filings that are on the client's list already and go with the AGM, with the dates its day gives them."""
        def get() -> dict[str, dict]:
            out = {}
            for rid in eng.book.rules:
                try:
                    f = eng.one(cid, f"{rid}|{fy}")
                except Problem:
                    continue
                due = eng.book.rules[rid]["due"]
                if f["state"] == OPEN and not f["maybe"] and (due.get("after") == "agm" and (due.get("days") or due.get("months") or 0) > 0 or fl._ACCOUNTS.match(f["form"])):
                    out[f["key"]] = f
            return out
        was = get()
        eng.clients[cid]["agm"] = {**eng.clients[cid]["agm"], fy: on}
        eng._who.pop(cid, None)
        return sorted(({"key": k, "name": f["name"], "form": f["form"], "due": f["due"], "was": was[k]["due"] if k in was else "", "clientId": cid}
                       for k, f in get().items()), key=lambda f: (f["due"], f["name"]))

    @staticmethod
    def _sorted(filings: list[dict]) -> list[dict]:
        return sorted(filings, key=lambda f: (f["due"], f["name"]))

    @_call(writes=True)
    def add_event(self, client_id: int, event_id: str, on: str, extra: dict | None = None):
        st = self._data()
        try:
            eng = Engine(st, book(), client_id)
            row = eng.event_row(client_id, event_id, on, extra)
            row["created"] = datetime.now().isoformat(timespec="seconds")
            # recording that the AGM was held also gives the date the annual filings are counted from
            agm = {fl.event_agm_year(row): row["date"]} if fl.is_agm_event(event_id) else {}
            undo = self._write(st, [("client_events", {"id": None}, row), *self._agm_rows(eng, client_id, agm)])
            rid = self._undos[undo][0][0][1]["id"]
            # once one of its forms has been filed or noted, undoing would lose that
            self._undos[undo] = (self._undos[undo][0], [self._event_states(client_id, rid)], ())
            return self._event_answer(st, client_id, rid, undo)
        finally:
            st.close()

    @staticmethod
    def _event_states(client_id: int, rid: int) -> tuple[str, tuple]:
        return "SELECT 1 FROM filings_state WHERE client_id=? AND filing_key LIKE ?", (client_id, f"event:{rid}|%")

    @staticmethod
    def _event_answer(st: Store, client_id: int, rid: int, undo: str) -> dict:
        eng = Engine(st, book(), client_id)
        row = next(e for e in eng.events[client_id] if e["id"] == rid)
        info = eng.event_info(row)
        jobs.tag(jobs.by_filing(st), info["filings"])
        follows = ClientApi._follows(eng, client_id, fl.event_agm_year(row), row["date"]) if fl.is_agm_event(row["event_id"]) else []
        return {"eventRow": info, "filings": info["filings"], "follows": follows, "undo": undo}

    @staticmethod
    def _event(st: Store, row_id) -> dict:
        row = next(iter(st.rows("client_events", id=row_id)), None) if isinstance(row_id, int) else None
        if not row:
            raise Problem("That event is no longer recorded.")
        return row

    @_call(writes=True)
    def edit_event(self, row_id: int, on: str, extra: dict | None = None):
        """Open filings follow the new date, including one whose date had been changed by hand. Filed ones stay."""
        st = self._data()
        try:
            old = self._event(st, row_id)
            cid = old["client_id"]
            eng = Engine(st, book(), cid)
            new = eng.event_row(cid, old["event_id"], on, extra if extra is not None else json.loads(old["extra"] or "{}"), old)
            changes = [("client_events", {"id": row_id}, new)]
            if new["date"] != old["date"]:
                changes += [("filings_state", {"client_id": cid, "filing_key": k}, {"due_override": "", "moved_by": ""})
                            for k, s in eng.states[cid].items() if k.startswith(f"event:{row_id}|") and s["state"] == OPEN and s["due_override"]]
            was, now = (fl.event_agm_year(old), old["date"]), (fl.event_agm_year(new), new["date"])
            if fl.is_agm_event(old["event_id"]) and was != now:
                gone = self._agm_without(eng, cid, old) if eng.clients[cid]["agm"].get(was[0]) == was[1] else {}
                changes += self._agm_rows(eng, cid, {**gone, now[0]: now[1]})
            changes += jobs.follow_event(st, eng, old, new)
            return self._event_answer(st, cid, row_id, self._write(st, changes))
        finally:
            st.close()

    @_call(writes=True)
    def delete_event(self, row_id: int):
        """Removes the event with all its filings, and the notice in Work that belongs to it (its files stay). `filed` is how
        many of the filings had been marked filed."""
        st = self._data()
        try:
            row = self._event(st, row_id)
            cid = row["client_id"]
            states = [s for s in st.rows("filings_state", client_id=cid) if s["filing_key"].startswith(f"event:{row_id}|")]
            changes = [("client_events", {"id": row_id}, None), *(("filings_state", {"client_id": cid, "filing_key": s["filing_key"]}, None) for s in states),
                       *jobs.gone_with(st, cid, f"event:{row_id}")]
            if fl.is_agm_event(row["event_id"]):
                eng, fy = Engine(st, book(), cid), fl.event_agm_year(row)
                if eng.clients[cid]["agm"].get(fy) == row["date"]:
                    changes += self._agm_rows(eng, cid, self._agm_without(eng, cid, row))
            return {"undo": self._write(st, changes), "filed": sum(s["state"] == FILED for s in states)}
        finally:
            st.close()

    # ---------- an update that moves a due date ----------
    @_call()
    def extension_candidates(self, uid: str):
        """The open filings an update seems to extend. Nothing is changed: the user picks and confirms."""
        got = self._extensions([uid])
        if not got:
            raise Problem("That update is no longer in the register.")
        return got[0]

    @_call()
    def extension_offers(self, uids: list[str]):
        """extension_candidates for several updates, with the open filings worked out once; the calendar looks through a dozen."""
        return {"offers": [{**o, "filings": _brief(o["filings"])} for o in self._extensions(uids)]}

    def _extensions(self, uids: list[str]) -> list[dict]:
        st = self._data()
        try:
            member = self._catalog(st).member
            rows = [member[u] for u in uids if u in member]
            if not rows:
                return []
            user, eng = self._user_cols(st), Engine(st, book())
        finally:
            st.close()
        now, out = date.today(), []
        open_ = [f for f in eng.window(now - timedelta(days=fl.OVERDUE_DAYS), now + timedelta(days=400), include_done=False)
                 if not eng.before_added(f) or f["due"] >= (now - timedelta(days=60)).isoformat()]
        for r in rows:
            new = duedates.suggest(r["title"], r["date"]) or fl.d_or_none(combined(r.get("member_uids") or [r["uid"]], user)["Due"])
            out.append({"uid": r["uid"], "title": r["title"], "newDate": new.isoformat() if new else "",
                        "filings": fl.extension_matches(r["title"], new, open_)})
        return out

    @_call(writes=True)
    def apply_extension(self, uid: str, items: list[dict], new_date: str):
        new = _day(new_date, "new due date").isoformat()
        if not items:
            raise Problem("Tick the filings to move.")
        st = self._data()
        try:
            if uid not in self._catalog(st).member:
                raise Problem("That update is no longer in the register.")
            eng, changes = Engine(st, book()), []
            for cid, key in dict.fromkeys((i["clientId"], i["key"]) for i in items):
                f = eng.one(cid, key)
                if f["state"] != OPEN:
                    raise Problem(f"{f['name']} for {f['clientName']} is no longer open, so its date was not moved.")
                if new <= f["due"]:
                    raise Problem(f"{f['name']} for {f['clientName']} is due on {fl.nice(date.fromisoformat(f['due']))}. An extension has to be later than that.")
                changes.append(eng.changes(cid, key, {"due": new}, moved_by=uid))
            return {"changed": len(changes), "undo": self._write(st, changes)}
        finally:
            st.close()

    # ---------- client digest ----------
    def _firm(self, st: Store) -> dict:
        try:
            got = json.loads(st.kv_get("firm", "{}"))
        except ValueError:
            got = {}
        return {k: str(got.get(k) or "") for k in ("name", "address", "logo")}

    @_call()
    def firm(self):
        st = self._data()
        try:
            return self._firm(st)
        finally:
            st.close()

    @_call(writes=True)
    def save_firm(self, data: dict):
        st = self._data()
        try:
            new = self._firm(st)
            if "name" in data:
                new["name"] = cl.squash(data["name"])[:120]
            if "address" in data:
                new["address"] = str(data["address"] or "").replace("\r\n", "\n").strip()[:400]
            if "logo" in data and data["logo"] != new["logo"]:
                from . import clientdigest   # loads the PDF library, 0.1 s that the start should not wait for
                new["logo"] = clientdigest.logo_uri(clientdigest.logo_bytes(data["logo"])) if data["logo"] else ""
            st.kv_set("firm", json.dumps(new, ensure_ascii=False))
            return new
        finally:
            st.close()

    @_call()
    def pick_logo(self):
        """The picture chosen, made small; save_firm() keeps it."""
        path = self._ask_file(webview.FileDialog.OPEN, types=("Pictures (*.png;*.jpg;*.jpeg;*.gif;*.bmp;*.webp)",))
        if not path:
            return {"cancelled": True}
        if Path(path).stat().st_size > 50 << 20:
            raise Problem("That picture is too large. Use one under 50 MB.")
        from . import clientdigest
        return {"logo": clientdigest.logo_uri(Path(path).read_bytes())}

    def _digests(self, ids: list[int], since: str, until: str, message: str) -> tuple[list[dict], date, date]:
        lo, hi = _day(since, "start date"), _day(until, "end date")
        if hi < lo:
            raise Problem("The start date is after the end date.")
        if lo > date.today():
            raise Problem("The start date is in the future.")
        if not ids:
            raise Problem("Pick a client.")
        st = self._data()
        try:
            everyone = cl.load(st)
            for i in ids:
                one(st, i)
            cat, user, why, states = self._client_updates(st, everyone)
            eng, firm = Engine(st, book()), self._firm(st)
        finally:
            st.close()
        dropped = {r["uid"] for r in cat.rows if combined(r.get("member_uids") or [r["uid"]], user)["Status"] == IRRELEVANT}
        from . import clientdigest
        now, out, named = date.today(), [], {}
        for i in dict.fromkeys(ids):
            ahead = eng.window(now, now + timedelta(days=60), {i}, include_done=False)
            late = eng.overdue({i})[0]
            rows = [r for r in cat.rows if r["uid"] not in dropped or states[i].get(r["uid"]) == "yes"]
            got = clientdigest.compose(eng.clients[i], everyone, rows, states[i], why.get(i, {}), ahead, lo, hi, str(message or ""), firm, named)
            out.append({**got, "overdueLeftOut": len(late), "theme": self._s.palette})
        return out, lo, hi

    @_call()
    def client_digest_preview(self, client_id: int, since: str, until: str, message: str = ""):
        """What the PDF will say. overdueLeftOut: overdue filings, which are for the team and not printed."""
        return self._digests([client_id], since, until, message)[0][0]

    @_call()
    def make_client_digest(self, client_ids: list[int], since: str, until: str, message: str = ""):
        from . import clientdigest
        got, lo, hi = self._digests(list(client_ids or []), since, until, message)
        names = [clientdigest.file_name(c["client"]["name"], lo, hi) for c in got]
        if len(got) == 1:
            path = self._ask_file(webview.FileDialog.SAVE, names[0], ("PDF (*.pdf)",))
            if not path:
                return {"cancelled": True, "files": []}
            targets = [Path(path) if path.lower().endswith(".pdf") else Path(path + ".pdf")]
        else:
            folder = self._ask_file(webview.FileDialog.FOLDER)
            if not folder:
                return {"cancelled": True, "files": []}
            targets, used = [], set()
            for n in names:   # two clients can differ only in what a file name can't hold; never replace a file unasked
                p, k = Path(folder) / n, 2
                while p.name.casefold() in used or p.exists():
                    p, k = Path(folder) / f"{Path(n).stem} ({k}).pdf", k + 1
                used.add(p.name.casefold())
                targets.append(p)
        with self._writing():
            files = [str(clientdigest.build(c, p)) for c, p in zip(got, targets)]
        self._show_file(targets[0] if len(targets) == 1 else targets[0].parent)
        return {"files": files}

    # ---------- output folder and backup ----------
    @_call(writes=True)
    def use_folder(self, path: str, copy: bool = False):
        """Keep the app's data in another folder from now on. copy: take what is here along; what is here stays here too."""
        new, old = Path(path), self._out()
        with self._run_lock:   # a fetch writes to the old folder
            if self._running:
                raise Problem("Updates are being fetched. Wait until that is done, or stop it, then change the folder.")
            self._running = True
        try:
            backup.check_folder(new)
            if copy:
                backup.copy_to(old, new)
            before, self._s.output_dir = self._s.output_dir, str(new)
            try:
                self._s.save()
            except OSError:
                self._s.output_dir = before
                raise
            self._forget()
        finally:
            self._running = False
        return {"path": str(new), "old": str(old)}

    @_call()
    def backup_size(self):
        """What a backup would hold: {data, papers} in bytes before packing, and the number of files under Papers."""
        return backup.sizes(self._out())

    @_call()
    def backup(self, include_papers: bool = True):
        path = self._ask_file(webview.FileDialog.SAVE, backup.default_name(), ("Notified backup (*.zip)",))
        if not path:
            return {"cancelled": True}
        with self._writing():
            return backup.make(self._out(), self._s, Path(path) if path.lower().endswith(".zip") else Path(path + ".zip"),
                               papers=bool(include_papers))

    @_call()
    def restore_pick(self):
        path = self._ask_file(webview.FileDialog.OPEN, types=("Notified backup (*.zip)",))
        if not path:
            return {"cancelled": True}
        return {"info": backup.look(Path(path)), "token": self._keep(self._restores, Path(path))}

    @_call(writes=True)
    def restore(self, token: str):
        """Puts the backup in place. `kept` is where a backup of what it replaced went."""
        path = self._restores.get(token)
        if not path:
            raise Problem("Choose the backup again.")
        with self._run_lock:   # a fetch writes the same files
            if self._running:
                raise Problem("Updates are being fetched. Wait until that is done, or stop it, then restore.")
            self._running = True
        try:
            got = backup.restore(path, self._out(), self._s)
            self._forget()
            self._restores.pop(token, None)
            self._s.__dict__.update(got["settings"].__dict__)
            note = ""
            try:
                self._s.save()
            except OSError:   # the data is in place all the same
                log.exception("settings after a restore")
                note = "Your data is back. The settings from the backup could not be saved and last until you close Notified."
        finally:
            self._running = False
        return {"kept": got["kept"], "note": note}

    # ---------- Ctrl+K ----------
    @_call()
    def palette(self, q: str = ""):
        q = cl.squash(q)
        hits = [{"kind": "screen", "id": s.lower(), "title": s, "sub": "Go to"} for s in SCREENS if fl.text_match(q, s)]
        if not q:
            return {"hits": hits}
        st = self._data()
        try:
            eng, cat = Engine(st, book()), self._catalog(st)
            desk = jobs.Desk(st, eng)
        finally:
            st.close()
        now = date.today()
        people = [c for c in eng.clients.values() if fl.text_match(q, c["name"], c.get("cin") or "")]
        people.sort(key=lambda c: (not c["name"].casefold().startswith(q.casefold()), c["name"].casefold()))
        near = eng.overdue()[0] + eng.window(now, now + timedelta(days=100), include_done=False)
        works = [f for f in near if fl.text_match(q, f["name"], f["form"], f["clientName"], f["period"])]
        if len(q) >= 3:   # filed ones are found by the number they were filed under
            for cid, states in eng.states.items():
                for key in (k for k, s in states.items() if q.casefold() in (s["ack"] or "").casefold()):
                    try:
                        works.insert(0, eng.one(cid, key))
                    except Problem:
                        continue
        news = [r for r in cat.rows if fl.text_match(q, r["title"], r["ref_no"] or "", r["regulator"])]
        news.sort(key=lambda r: r["date"] or date.min, reverse=True)

        def day(d: date) -> str:
            return f"{d.day} {d:%b %Y}"
        out = [{"kind": "client", "id": c["id"], "title": c["name"], "sub": c["typeLabel"] or "Client"} for c in people[:6]]
        events = [e for e in book().events.values() if fl.word_match(q, e["name"], e.get("keywords", ""), *(f["form"] for f in e["forms"]))]
        events.sort(key=lambda e: fl.search_rank(q, e["name"]))
        works.sort(key=lambda f: fl.search_rank(q, f["name"]))
        notices = []
        for o in desk.all():
            if fl.text_match(q, o["title"], o["ref"], o["clientName"], o["kindName"]):
                notices.append((fl.search_rank(q, o["title"]), o, ""))
            else:   # a paper is found by its own name, and leads to its notice
                name = next((p["name"] for p in desk.papers[o["id"]] if len(q) >= 3 and fl.text_match(q, p["name"])), "")
                if name:
                    notices.append((4, o, name))
        notices.sort(key=lambda n: n[0])
        out += [{"kind": "job", "id": o["id"], "clientId": o["clientId"], "title": paper or o["title"],
                 "sub": f"{o['clientName']}, {o['title'] if paper else 'due ' + day(date.fromisoformat(o['due'])) if o['state'] == 'open' and o['due'] else o['state']}"} for _, o, paper in notices[:6]]
        out += [{"kind": "event", "id": e["id"], "title": e["name"], "sub": "Something happened"} for e in events[:4]]
        out += [{"kind": "filing", "id": f"{f['clientId']}|{f['key']}", "clientId": f["clientId"], "key": f["key"], "due": f["due"],
                 "title": f"{f['name']}{', ' + f['period'] if f['period'] else ''}", "sub": f"{f['clientName']}, due {day(date.fromisoformat(f['due']))}"} for f in works[:8]]
        out += [{"kind": "update", "id": r["uid"], "title": r["title"], "sub": f"{r['regulator']}{', ' + day(r['date']) if r['date'] else ''}"} for r in news[:8]]
        return {"hits": out + hits}
