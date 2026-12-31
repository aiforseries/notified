"""The part of the page's Api that deals with jobs: notices, their papers, figures and letters (see webapp.Api).

Files and rows change together: a file is put in place first, and taken back if the rows can't be written. What undo
needs to know about files is kept with its token (see ClientApi.undo)."""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import logging
import re
import shutil
import webbrowser
from collections import OrderedDict
from datetime import date, datetime, timedelta
from pathlib import Path

import webview

from . import clientapi, clients as cl, filings as fl, jobs, papers
from .clientapi import _call
from .clients import Problem, one, squash
from .filings import FILED, NA, OPEN, Engine
from .store import Store

log = logging.getLogger("notified.web")

MAX_NOTICE = 40 << 20
KEEP_NOTICES = 4     # each can be as large as that, and they are held in memory
_FOLDERS = "paper_folders"
_ASKED = {"compare": ("shown", "paid", "claimed"), "demand": ("claimed",), "none": ()}   # what a kind of notice has room for
_TYPES = ("Papers (*.pdf;*.xlsx;*.xls;*.csv;*.docx;*.doc;*.jpg;*.jpeg;*.png;*.zip;*.msg;*.eml)", "All files (*.*)")


def book():
    return clientapi.book()   # the one the other screens use


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _bytes(b64) -> bytes:
    s = str(b64 or "")
    s = s.partition(",")[2] if s.startswith("data:") else s
    if len(s) > MAX_NOTICE * 4 // 3 + 8:
        raise Problem("That file is too large to drop here. Use one under 40 MB, or add it with the button.")
    try:
        raw = base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError):
        raise Problem("That file could not be read. Try again.") from None
    if not raw:
        raise Problem("That file is empty.")
    return raw


def _sign(model: dict) -> str:
    from . import letters
    return hashlib.sha256(json.dumps([[b["id"], letters.text_of(b)] for b in model["blocks"]] + [model["head"]], ensure_ascii=False).encode("utf-8", "replace")).hexdigest()


class WorkApi:
    def _init_work(self):
        self._notices: OrderedDict[str, dict] = OrderedDict()

    # ---------- plumbing ----------
    def _put(self, st: Store, changes: list, moves: list = (), empty: list = ()) -> str:
        """Write the rows that belong to files already moved or added. If that fails, the files go back too."""
        try:
            token = self._write(st, changes, empty)
        except BaseException:
            papers.abandon(self._out(), moves)
            raise
        self._undos[token] = (*self._undos[token][:3], list(moves))
        return token

    @staticmethod
    def _desk(st: Store, job_id) -> tuple[jobs.Desk, dict, Engine]:
        """(Desk, the job, Engine), all for the job's client only."""
        row = next(iter(st.rows("jobs", id=job_id)), None) if isinstance(job_id, int) and not isinstance(job_id, bool) else None
        if not row:
            raise Problem("That notice is no longer in the app.")
        eng = Engine(st, book(), row["client_id"])
        desk = jobs.Desk(st, eng, row["client_id"])
        return desk, desk.job(job_id), eng

    def _ctx(self, st: Store, desk: jobs.Desk, j: dict, data: dict | None = None) -> dict:
        """What a letter is made from (see letters.build)."""
        d, kind, today = data or j["data"], jobs.kind_of(j["kind"]), date.today()
        shape = desk.shape({**j, "data": d})
        sums = jobs.figures(d.get("figures"), today, kind)
        return {"job": {**shape, "points": d.get("points") or [], "figures": d.get("figures") or {}, "gstin": d.get("gstin") or ""}, "kind": kind,
                "client": {**desk.eng.clients[j["client_id"]], **self._signed(st, j)}, "firm": self._firm(st), "papers": desk.papers[j["id"]], "sums": sums, "due": shape["due"], "today": today}

    @staticmethod
    def _signed(st: Store, j: dict) -> dict:
        """Who signed the client's last reply, and its TAN, so that they are typed once."""
        out = {}
        for r in st.rows("job_letters", client_id=j["client_id"], kind="reply"):   # the latest one counts
            typed = jobs.data_of(r).get("fields") or {}
            if r["job_id"] != j["id"]:
                out.update({to: typed[k] for k, to in (("signatory", "contact"), ("position", "position"), ("tan", "tan")) if typed.get(k)})
        return out

    @staticmethod
    def _letter_row(st: Store, job_id: int, kind: str) -> tuple[int | None, dict]:
        row = next(iter(st.rows("job_letters", job_id=job_id, kind=kind)), None)
        return (row["id"], jobs.data_of(row)) if row else (None, {})

    def _as_of(self, ctx: dict, kind: str, state: dict, day: str) -> str:
        """The fingerprint the letter would have had on that day: its date moving on by itself is no change."""
        from . import letters
        on = fl.d_or_none(day[:10]) or ctx["today"]
        sums = jobs.figures(ctx["job"]["figures"], on, ctx["kind"])
        return _sign(letters.build(kind, {**ctx, "today": on, "sums": sums}, state))

    def _model(self, ctx: dict, kind: str, state: dict, folder: str) -> dict:
        from . import letters
        model = letters.build(kind, ctx, state)
        files = []
        for f in state.get("files") or []:
            there = papers.good(f"{folder}/{f['name']}") and (papers.root(self._out()) / folder / f["name"]).exists()
            files.append({"name": f["name"], "at": f["at"], "there": there, "current": there and f.get("sha_state") == self._as_of(ctx, kind, state, f["at"])})
        return {**model, "files": files}

    def _full(self, st: Store, job_id: int) -> dict:
        desk, j, _ = self._desk(st, job_id)
        out, d, kind = desk.shape(j), j["data"], jobs.kind_of(j["kind"])
        ctx, state = self._ctx(st, desk, j), self._letter_row(st, job_id, "reply")[1]
        letter = self._model(ctx, "reply", state, d.get("folder") or "")
        rows = [{"id": p["id"], "name": p["name"], "source": p["source"], "state": p["state"], "file": (p["file"] or "").rpartition("/")[2], "size": p["size"] or 0,
                 "status": papers.status(self._out(), p), "enclose": bool(p["enclose"]), "added": p["created"] or ""} for p in desk.papers[job_id]]
        ticks = d.get("checks") or {}
        said = {"blanks": len(letter["missing"]), "stale": sum(b["stale"] for b in letter["blocks"]), "differs": sum(bool(x.get("differs")) for x in letter["fields"]),
                "saved": "no" if not any(f["there"] for f in letter["files"]) else "yes" if any(f["current"] for f in letter["files"]) else "old",
                "read": bool(ticks.get("read")) and ticks.get("of") == self._as_of(ctx, "reply", state, ticks.get("on") or "")}
        points = d.get("points") or []
        return {**out, "points": points, "figures": jobs.clean_figures({}, d.get("figures")), "sums": ctx["sums"], "papers": rows,
                "checks": jobs.checks({**out, "points": points}, rows, said), "notes": d.get("notes") or "", "outcome": d.get("outcome") or "",
                "log": [{"at": r["created"], "text": r["text"]} for r in reversed(st.rows("job_log", job_id=job_id))],
                "kindInfo": {"about": kind["about"], "tip": kind["tip"], "replyForm": kind["reply_form"], "portal": kind["portal"], "law": kind["law"], "source": kind["source"],
                             "confidence": kind["confidence"], "note": kind["note"], "figures": kind["figures"], "interest": bool(kind["interest"]), "replyDays": kind["reply_days"]},
                "folder": str(papers.root(self._out()) / (d.get("folder") or ""))}

    # ---------- a notice arrives ----------
    @_call()
    def work_options(self):
        st = self._data()
        try:
            people = [c.get("owner") or "" for c in cl.load(st)] + [j["data"].get("handler") or "" for j in jobs.load(st)]
        finally:
            st.close()
        names = {p.casefold(): p for p in reversed(people) if p}
        events = book().events
        return {"kinds": [{"id": k["id"], "name": k["name"], "short": k["short"], "area": k["area"], "forms": k["forms"], "figures": k["figures"],
                           "hint": f"Usually {k['reply_days']} {k['reply_unit']}. Use the date printed on the notice." if k["reply_days"] else "",
                           "papers": [p.get("name", "") for p in k["papers"]], "dateIs": k["date_is"],
                           "needsDated": k["event"] in events and not events[k["event"]].get("date_is")} for k in jobs.kinds()],
                "handlers": sorted(names.values(), key=str.casefold), "steps": [{"key": k, "name": n} for k, n in jobs.STEPS]}

    def _read_notice(self, name: str, raw: bytes) -> dict:
        from . import noticeread
        st = self._data()
        try:
            clients = cl.load(st)
        finally:
            st.close()
        try:
            read = noticeread.read(raw, clients, jobs.kinds(), date.today())
        except Problem:
            raise
        except Exception:  # noqa: BLE001 - a notice that trips the reader can still be typed in
            log.exception("reading a notice")
            read = {"text": "", "pages": 0, "scanned": True, "locked": False, "found": {}, "spans": [], "because": {}}
        got = read.get("found") or {}
        token = self._keep(self._notices, {"name": name, "raw": raw, "gstin": got.get("gstin") or "", "pan": got.get("pan") or ""})
        while len(self._notices) > KEEP_NOTICES:
            self._notices.popitem(last=False)
        return {"token": token, "name": name, "read": read,
                "guess": {"clientId": got.get("clientId"), "type": self._type_of(got), "replyBy": got.get("reply_by") or "", "amounts": got.get("amounts") or {},
                          **{k: got.get(k) or "" for k in ("kind", "ref", "dated", "period", "to", "asked")}}}

    @staticmethod
    def _type_of(found: dict) -> str:
        """The type of a client who isn't on the list, from its name, or from the fourth letter of the PAN. A firm's PAN is an LLP's too."""
        return cl._type(found.get("name") or "") or {"P": "proprietor", "T": "trust"}.get((found.get("pan") or "")[3:4], "")

    @staticmethod
    def _notice_name(kind: dict, dated: str) -> str:
        return squash(f"Notice {kind['forms'][0] if kind['forms'] else ''} {dated}")

    @_call()
    def notice_pick(self):
        path = self._ask_file(webview.FileDialog.OPEN, types=("PDF (*.pdf)", "All files (*.*)"))
        if not path:
            return {"cancelled": True}
        p = Path(path)
        if p.stat().st_size > MAX_NOTICE:
            raise Problem("That PDF is too large. Use one under 40 MB.")
        try:
            raw = p.read_bytes()
        except PermissionError:
            raise Problem("That file is open in another program. Close it there and try again.") from None
        return self._read_notice(p.name, raw)

    @_call()
    def notice_drop(self, name: str, b64: str):
        return self._read_notice(re.split(r"[\\/]", str(name or "Notice.pdf"))[-1][:200], _bytes(b64))

    def _new_folder(self, st: Store, c: dict, title: str) -> str:
        """Folders are given out once: a client keeps its own when it is renamed, and no two share one."""
        try:
            of = json.loads(st.kv_get(_FOLDERS, "{}"))
        except ValueError:
            of = {}
        every = [(j["client_id"], j["data"].get("folder") or "") for j in jobs.load(st)]
        mine = of.get(str(c["id"])) or next((f.partition("/")[0] for i, f in every if i == c["id"] and f), "")
        used = {v for k, v in of.items() if k != str(c["id"])} | {f.partition("/")[0] for i, f in every if i != c["id"] and f} | {f for _, f in every if f}
        folder = papers.folder_for(self._out(), c["name"], title, mine, used)
        if of.get(str(c["id"])) != folder.partition("/")[0]:
            st.kv_set(_FOLDERS, json.dumps({**of, str(c["id"]): folder.partition("/")[0]}, ensure_ascii=False))
        return folder

    @staticmethod
    def _find_filing(eng: Engine, desk: jobs.Desk, cid: int, key: str, kind: dict, ref: str) -> dict | None:
        """The filing recorded in the calendar that this notice belongs to: the one asked for, or one of the same reference."""
        taken = {j["filing_key"] for j in desk.jobs.values()}
        if key:
            f = eng.one(cid, key)
            events = {k["event"] for k in jobs.kinds() if k["event"]}
            row = next((e for e in eng.events[cid] if e["id"] == f["eventRowId"]), None)
            if f["kind"] == "rule" or f["kind"] == "event" and (not row or row["event_id"] not in events):
                raise Problem("That date is not one for a notice.")
            if key in taken:
                raise Problem("That notice is in Work already.")
            return f
        if jobs.same_ref(ref):
            for e in eng.events[cid]:
                if e["event_id"] == kind["event"] and jobs.same_ref(json.loads(e["extra"] or "{}").get("ref")) == jobs.same_ref(ref):
                    f = next((f for f in eng.event_filings(eng.clients[cid], e, preview=True) if f["key"] not in taken), None)
                    if f:
                        return f
        return None

    @_call(writes=True)
    def start_job(self, data: dict):
        if not isinstance(data, dict):
            raise Problem("There is nothing to save.")
        kind = next((k for k in jobs.kinds() if k["id"] == data.get("kind")), None)
        if not kind:
            raise Problem("Choose what kind of notice this is.")
        notice = self._notices.get(data["token"]) if data.get("token") else None
        if data.get("token") and not notice:
            raise Problem("Choose the PDF again.")
        today = date.today()
        if not data.get("replyBy"):
            raise Problem("Enter the reply date. If the notice gives none, ask the officer.")
        due = cl.to_date(data["replyBy"], "reply date").isoformat()
        if due > (today + timedelta(days=366)).isoformat():
            raise Problem("Check the year of the reply date: it is more than a year ahead.")
        st = self._data()
        try:
            if data.get("clientId") is None:
                raise Problem("Choose the client.")
            c = one(st, data["clientId"])
            cid, eng = c["id"], Engine(st, book(), c["id"])
            desk = jobs.Desk(st, eng, cid)
            period, ref = squash(data.get("period"))[:80], squash(data.get("ref"))[:80]
            first = next((j for j in desk.jobs.values() if jobs.same_ref(ref) and jobs.same_ref(j["data"].get("ref")) == jobs.same_ref(ref)), None)
            if first:
                raise Problem(f"This notice is in Work already: {first['data'].get('title') or 'Notice'}, for {c['name']}.")
            amounts = data.get("amounts") if isinstance(data.get("amounts"), dict) else {}
            asks = [p if isinstance(p, str) else p.get("ask", "") for p in kind["points"]]
            d = jobs.clean({"title": squash(data.get("title")) or f"{kind['short']}{', ' + period if period else ''}", "ref": ref, "period": period,
                            "dated": data.get("dated") or "", "to": data.get("to"), "asked": data.get("asked"),
                            "handler": data["handler"] if data.get("handler") is not None else c.get("owner"),
                            "points": [{"ask": a} for a in asks if a], "figures": {**{k: amounts.get(k) for k in _ASKED[kind["figures"]]}, "use_interest": bool(kind["interest"])}},
                           {"checks": {}, "notes": "", "outcome": ""}, kind, today)
            f = self._find_filing(eng, desk, cid, str(data.get("filingKey") or ""), kind, ref)
            changes: list = []
            filing_key = self._date_rows(changes, eng, c, kind, d, due, f)
            c = self._remember(changes, c, notice) if data.get("rememberId") and notice else c
            gstin = (notice or {}).get("gstin") or ""
            d["gstin"] = gstin if gstin in c.get("gstin", []) else ""
            d["folder"] = folder = self._new_folder(st, c, d["title"])

            now, moves, n_job = _now(), [], len(changes)
            changes.append(("jobs", {"id": None}, lambda done: {"client_id": cid, "kind": kind["id"], "filing_key": filing_key(done), "step": "read", "created": now,
                                                                "state": jobs.state_of({"state": "open"}, f), "data": json.dumps(d, ensure_ascii=False)}))

            def line(**row):
                changes.append(("job_papers", {"id": None}, lambda done: {"client_id": cid, "job_id": done[n_job][1]["id"], "file": "", "size": 0, "sha": "", "enclose": 0, "created": now, **row}))
            if notice:
                got = papers.add(self._out(), folder, self._notice_name(kind, d["dated"]), ".pdf", notice["raw"])
                moves.append(("", got["file"]))
                line(name="The notice", source="notice", state="in", **got)
            for p in kind["papers"]:
                line(name=squash(str(p.get("name") or "").replace("{period}", period or "the period"))[:200], source=p["source"] if p.get("source") in ("client", "office") else "client", state="want")
            changes.append(("job_log", {"id": None}, lambda done: jobs.log_row(cid, done[n_job][1]["id"], "Notice added." if notice else "Set up without a PDF.")[2]))
            undo = self._put(st, changes, moves)
            done = self._undos[undo][0]
            job_id = done[n_job][1]["id"]
            # undoing would lose what was recorded for the job, or for its date in the calendar, since
            guard = [(f"SELECT 1 FROM {t} WHERE job_id=? AND id NOT IN ({','.join(str(k['id']) for x, k, _, _ in done if x == t) or 0})", (job_id,))
                     for t in ("job_papers", "job_letters", "job_log")]
            key = done[n_job][3]["filing_key"]
            if not any(t == "filings_state" for t, *_ in done) and not f:
                guard.append(("SELECT 1 FROM filings_state WHERE client_id=? AND filing_key=?", (cid, key)))
            self._undos[undo] = (done, guard, (), moves)
            self._notices.pop(data.get("token"), None)
            return {"job": self._full(st, job_id), "undo": undo}
        finally:
            st.close()

    @staticmethod
    def _date_rows(changes: list, eng: Engine, c: dict, kind: dict, d: dict, due: str, f: dict | None):
        """Adds the rows that put the reply date in the calendar, or tie the job to the filing `f` that is there. Returns
        what gives the filing's key once they are written."""
        cid, ref = c["id"], squash(papers.scrub(d["ref"]))   # it shows as the filing's period, also in a client digest
        if f:
            row = next((e for e in eng.events[cid] if e["id"] == f["eventRowId"]), None)
            extra = json.loads(row["extra"] or "{}") if row else {}
            if row and ref and extra.get("ref") != ref:
                changes.append(("client_events", {"id": row["id"]}, {"extra": json.dumps({**extra, "ref": ref})}))
            d["ref"] = d["ref"] or extra.get("ref") or ""
            if row and jobs.counted_from(eng, row) and not d["dated"]:
                d["dated"] = row["date"]
            if f["state"] == OPEN and f["due"] != due:
                changes.append(eng.changes(cid, f["key"], {"due": due}))
            return lambda done: f["key"]
        if d["dated"] and due < d["dated"]:
            raise Problem("The reply date is before the date of the notice. Check both.")
        e = eng.book.events.get(kind["event"])
        if e:
            counted = not e.get("date_is")
            if counted and not d["dated"]:
                raise Problem("Enter the date of the notice.")
            row = eng.event_row(cid, kind["event"], d["dated"] if counted else due, {**kind["extra"], "ref": ref})
            forms = eng.event_filings(c, row, preview=True)
            if forms:
                n, form = len(changes), forms[0]["key"].partition("|")[2]
                key = lambda done: f"event:{done[n][1]['id']}|{form}"  # noqa: E731
                changes.append(("client_events", {"id": None}, {**row, "created": _now()}))
                if forms[0]["due"] != due:
                    changes.append(("filings_state", lambda done: {"client_id": cid, "filing_key": key(done)}, {"due_override": due}))
                return key
        born = fl.d_or_none(c.get("incorporated"))
        if born and due < born.isoformat():
            raise Problem(f"That is before {c['name']} was formed, on {fl.nice(born)}.")
        n = len(changes)
        changes.append(("client_manual", {"id": None}, {"client_id": cid, "name": squash(papers.scrub(d["title"])), "due": due, "created": _now()}))
        return lambda done: f"manual:{done[n][1]['id']}"

    @staticmethod
    def _remember(changes: list, c: dict, notice: dict) -> dict:
        """The client with the notice's GSTIN and PAN added, where they fit what is known of it."""
        new = c
        for change in ({"gstin": [*c["gstin"], notice["gstin"]]} if notice["gstin"] and notice["gstin"] not in c["gstin"] else None,
                       {"pan": notice["pan"]} if notice["pan"] and not c["pan"] else None):
            try:
                new = {**new, **cl.clean(change, new)} if change else new
            except Problem:
                log.info("the numbers on a notice don't fit its client")
        if new is not c:
            changes.append(cl.change(cl.clean({}, new), c["id"]))
        return new

    # ---------- the jobs ----------
    @_call()
    def work(self, filter: str | dict | None = None):  # noqa: A002 - its name in the contract with the page
        """filter: a state, or {state, handler, clientId}. The counts are of all jobs."""
        want = filter if isinstance(filter, dict) else {"state": filter}
        st = self._data()
        try:
            every = jobs.Desk(st, Engine(st, book())).all()
        finally:
            st.close()
        today, by = date.today().isoformat(), squash(want.get("handler")).casefold()
        counts = {s: sum(o["state"] == s for o in every) for s in jobs.STATES}
        counts["late"] = sum(o["state"] == "open" and "" < o["due"] < today for o in every)
        return {"counts": counts, "jobs": [o for o in every if want.get("state") in (None, "", "all", o["state"]) and by in ("", o["handler"].casefold())
                                           and want.get("clientId") in (None, o["clientId"])]}

    @_call()
    def job(self, id: int):  # noqa: A002
        with self._data_lock:   # it reads the files, and Windows doesn't move a file that is being read
            st = self._data()
            try:
                return {"job": self._full(st, id)}
            finally:
                st.close()

    @_call(writes=True)
    def save_job(self, id: int, change: dict):  # noqa: A002
        if not isinstance(change, dict) or not change or set(change) - set(jobs.CHANGES):
            raise Problem("There is nothing to save.")
        st = self._data()
        try:
            desk, j, eng = self._desk(st, id)
            kind, more = jobs.kind_of(j["kind"]), {}
            data = jobs.clean(change, j["data"], kind, date.today())
            if "step" in change:
                if change["step"] not in [s[0] for s in jobs.steps_of(kind)]:
                    raise Problem("That step isn't part of this notice.")
                more["step"] = change["step"]
            if jobs.same_ref(data.get("ref")) and jobs.same_ref(data["ref"]) != jobs.same_ref(j["data"].get("ref")):
                twin = next((x for x in desk.jobs.values() if x["id"] != id and jobs.same_ref(x["data"].get("ref")) == jobs.same_ref(data["ref"])), None)
                if twin:
                    raise Problem(f"Another notice of this client has that reference: {twin['data'].get('title') or 'Notice'}.")
            if (change.get("checks") or {}).get("read"):   # what was read is this text; a later change needs another look
                ctx, state = self._ctx(st, desk, j, data), self._letter_row(st, id, "reply")[1]
                on = date.today().isoformat()
                data["checks"] = {"read": True, "on": on, "of": self._as_of(ctx, "reply", state, on)}
            undo = self._write(st, [jobs.data_row(j, data, **more), *self._calendar_follows(eng, j, data)])
            return {"job": self._full(st, id), "undo": undo}
        finally:
            st.close()

    @staticmethod
    def _calendar_follows(eng: Engine, j: dict, data: dict) -> list[tuple]:
        """The calendar shows a notice's reference, its date and a title of its own: they follow the job. The reply date
        stays as it is, also where the calendar would count it from the date of the notice."""
        old, f = j["data"], jobs.filing_of(eng, j)
        if not f:
            return []
        if f["kind"] == "manual":
            return [("client_manual", {"id": int(f["key"].partition(":")[2])}, {"name": squash(papers.scrub(data["title"]))})] if data["title"] != old.get("title") and f["state"] == OPEN else []
        row = next((e for e in eng.events[j["client_id"]] if e["id"] == f["eventRowId"]), None)
        if not row:
            return []
        new, out = {}, []
        if data.get("ref") != old.get("ref"):
            extra = {k: v for k, v in json.loads(row["extra"] or "{}").items() if k != "ref"}
            ref = squash(papers.scrub(data["ref"]))
            new["extra"] = json.dumps({**extra, "ref": ref} if ref else extra)
        if data.get("dated") and data["dated"] != row["date"] and f["state"] == OPEN and jobs.counted_from(eng, row):
            if data["dated"] > f["due"]:
                raise Problem("The reply date is before the date of the notice. Check both.")
            new["date"] = data["dated"]
            now = next((x["origDue"] for x in eng.event_filings(eng.clients[j["client_id"]], {**row, **new}, preview=True) if x["key"] == f["key"]), f["due"])
            out.append(("filings_state", {"client_id": j["client_id"], "filing_key": f["key"]}, {"due_override": "" if now == f["due"] else f["due"]}))
        return [("client_events", {"id": row["id"]}, new), *out] if new else []

    @_call(writes=True)
    def set_job_due(self, id: int, date: str, reason: str = ""):  # noqa: A002
        due, why = cl.to_date(date, "reply date"), squash(reason)[:200]
        if due > datetime.now().date() + timedelta(days=731):
            raise Problem("Check the year of the reply date: it is more than two years ahead.")
        st = self._data()
        try:
            _, j, eng = self._desk(st, id)
            f, new, cid = jobs.filing_of(eng, j), due.isoformat(), j["client_id"]
            if not f:   # its date was taken off the calendar by an older version
                changes = [("client_manual", {"id": None}, {"client_id": cid, "name": squash(papers.scrub(j["data"]["title"])), "due": new, "created": _now()}),
                           ("jobs", {"id": id}, lambda done: {"filing_key": f"manual:{done[0][1]['id']}", "state": "open"}),
                           jobs.log_row(cid, id, f"Reply date set to {fl.nice(due)}.")]
                return {"undo": self._write(st, changes), "job": self._full(st, id)}
            if f["state"] != OPEN:
                raise Problem("This notice is no longer open. Open it again to change its reply date.")
            if new == f["due"]:
                raise Problem("That is the reply date already.")
            data = {k: v for k, v in j["data"].items() if k != "moreTime"}
            if new > f["due"]:
                data["moreTime"] = {"was": f["due"], "to": new, "reason": why}
            row = eng.changes(cid, f["key"], {"due": new})
            undo = self._write(st, [row, jobs.data_row(j, data), *jobs.follow(st, eng, [row], why=why)])
            return {"job": self._full(st, id), "undo": undo}
        finally:
            st.close()

    @_call(writes=True)
    def job_state(self, id: int, state: str, info: dict | None = None):  # noqa: A002
        """info: {ack, sentOn} when it was replied."""
        if state not in jobs.STATES:
            raise Problem("A notice is open, replied or closed.")
        info = info if isinstance(info, dict) else {}
        st = self._data()
        try:
            _, j, eng = self._desk(st, id)
            f, was, cid, changes = jobs.filing_of(eng, j), None, j["client_id"], []
            was = jobs.state_of(j, f)
            if state == "replied":
                sent = {k: info[v] for k, v in (("ack", "ack"), ("filedOn", "sentOn")) if info.get(v) is not None}
                if f and (f["state"] != FILED or sent):
                    changes.append(eng.changes(cid, f["key"], {"state": FILED, **sent}))
            elif f and state == "open" and f["state"] != OPEN:
                changes.append(eng.changes(cid, f["key"], {"state": OPEN}))
            elif f and state == "closed" and f["state"] == OPEN:
                changes.append(eng.changes(cid, f["key"], {"state": NA, "reason": "Closed without a reply."}))
            if changes:
                changes += jobs.follow(st, eng, changes, state)
            elif was != state:
                changes = [("jobs", {"id": id}, {"state": state}), jobs.log_row(cid, id, jobs._SAID[state])]
            if not f:   # nothing else holds these
                on = cl.to_date(info["sentOn"], "date the reply was sent").isoformat() if info.get("sentOn") else j["data"].get("sent_on") or date.today().isoformat()
                if state == "replied" and on > date.today().isoformat():
                    raise Problem("The date the reply was sent is in the future.")
                got = {"ack": squash(info.get("ack", j["data"].get("ack"))), "sent_on": on} if state == "replied" else {} if state == "closed" else {"ack": "", "sent_on": ""}
                changes.append(jobs.data_row(j, {**j["data"], **got}))
            if state == "replied" and j["step"] != "send":
                changes.append(("jobs", {"id": id}, {"step": "send"}))
            undo = self._write(st, changes) if changes else None
            return {"job": self._full(st, id), "undo": undo}
        finally:
            st.close()

    @_call(writes=True)
    def delete_job(self, id: int):  # noqa: A002
        """Takes the notice off the list and its date off the calendar. The files stay where they are: `kept`."""
        st = self._data()
        try:
            _, j, eng = self._desk(st, id)
            cid, head = j["client_id"], j["filing_key"].partition("|")[0]
            filed, folder = jobs.state_of(j, jobs.filing_of(eng, j)) == "replied", papers.root(self._out()) / (j["data"].get("folder") or "")
            table, rid = {"event": "client_events", "manual": "client_manual"}.get(head.partition(":")[0]), head.partition(":")[2]
            changes = jobs.gone(st, id)
            if table and rid.isdigit():
                changes += [("filings_state", {"client_id": cid, "filing_key": s["filing_key"]}, None) for s in st.rows("filings_state", client_id=cid)
                            if s["filing_key"] == head or s["filing_key"].startswith(head + "|")]
                changes += [(table, {"id": r["id"]}, None) for r in st.rows(table, id=int(rid))]
            return {"undo": self._write(st, changes), "filed": filed, "kept": str(folder) if j["data"].get("folder") and folder.exists() else ""}
        finally:
            st.close()

    # ---------- papers ----------
    @staticmethod
    def _paper(st: Store, paper_id) -> dict:
        row = next(iter(st.rows("job_papers", id=paper_id)), None) if isinstance(paper_id, int) and not isinstance(paper_id, bool) else None
        if not row:
            raise Problem("That paper is no longer on the list.")
        return row

    @_call(writes=True)
    def add_paper(self, job_id: int, data: dict):
        name, source = squash((data or {}).get("name"))[:200], (data or {}).get("source") or "client"
        if not name:
            raise Problem("Say which paper is needed.")
        if source not in ("client", "office"):
            raise Problem("Say who has the paper: the client or your office.")
        st = self._data()
        try:
            _, j, _ = self._desk(st, job_id)
            undo = self._write(st, [("job_papers", {"id": None}, {"client_id": j["client_id"], "job_id": job_id, "name": name, "source": source, "state": "want", "file": "", "size": 0,
                                                                  "sha": "", "enclose": 0, "created": _now()})])
            return {"job": self._full(st, job_id), "undo": undo}
        finally:
            st.close()

    @_call(writes=True)
    def set_paper(self, paper_id: int, change: dict):
        if not isinstance(change, dict) or not change or set(change) - {"name", "state", "source", "enclose"}:
            raise Problem("There is nothing to save.")
        st = self._data()
        try:
            row, new = self._paper(st, paper_id), {}
            if "name" in change:
                new["name"] = squash(change["name"])[:200]
                if not new["name"]:
                    raise Problem("Give the paper a name.")
            if "state" in change:
                if change["state"] not in jobs.PAPER_STATES:
                    raise Problem("A paper is awaited, here or not needed.")
                if change["state"] == "want" and row["file"]:
                    raise Problem("This paper has a file. Remove the file first.")
                new["state"] = change["state"]
            if "source" in change and change["source"] != row["source"]:
                if change["source"] not in ("client", "office") or row["source"] == "notice":
                    raise Problem("Say who has the paper: the client or your office.")
                new["source"] = change["source"]
            if "enclose" in change:
                new["enclose"] = int(bool(change["enclose"]))
            undo = self._write(st, [("job_papers", {"id": paper_id}, new)])
            return {"job": self._full(st, row["job_id"]), "undo": undo}
        finally:
            st.close()

    @_call(writes=True)
    def delete_paper(self, paper_id: int):
        """Takes a line off the list. Its file, if it has one, goes to Papers/Removed."""
        st = self._data()
        try:
            row, moves = self._paper(st, paper_id), []
            changes = [("job_papers", {"id": paper_id}, None)]
            if row["file"]:
                now = papers.remove(self._out(), row["file"])
                moves = [(now, row["file"])] if now else []
                changes.append(jobs.log_row(row["client_id"], row["job_id"], f"{row['name']} removed."))
            return {"undo": self._put(st, changes, moves), "job": self._full(st, row["job_id"])}
        finally:
            st.close()

    def _add_files(self, job_id: int, paper_id: int | str | None, files: list[tuple[str, bytes | Path]]) -> dict:
        """files: (name, contents or path). With a paper_id, the file is that paper's; one it had goes to Removed. paper_id
        "notice": the file is the notice itself."""
        with self._writing(), self._data_lock:
            st = self._data()
            moves: list[tuple[str, str]] = []
            try:
                _, j, _ = self._desk(st, job_id)
                own = paper_id == "notice"
                if own:
                    paper_id = next((p["id"] for p in st.rows("job_papers", job_id=job_id) if p["source"] == "notice"), None)
                row = self._paper(st, paper_id) if paper_id is not None else None
                if row and row["job_id"] != job_id:
                    raise Problem("That paper is no longer on the list.")
                folder, cid, changes = j["data"].get("folder") or self._new_folder(st, one(st, j["client_id"]), j["data"]["title"]), j["client_id"], []
                if not j["data"].get("folder"):
                    changes.append(jobs.data_row(j, {**j["data"], "folder": folder}))
                try:
                    for name, source in files:
                        stem, ext = papers.split(name)
                        # the old one first: if it is gone from the disk, the new one may get its very name
                        if row and row["file"] and (now := papers.remove(self._out(), row["file"])):
                            moves.append((now, row["file"]))
                        got = papers.add(self._out(), folder, self._notice_name(jobs.kind_of(j["kind"]), j["data"].get("dated") or "") if own else row["name"] if row else stem, ext, source)
                        moves.append(("", got["file"]))
                        label = row["name"] if row else "The notice" if own else papers.safe(stem)
                        if row:
                            changes.append(("job_papers", {"id": paper_id}, {**got, "state": "in", "created": _now()}))
                        else:
                            changes.append(("job_papers", {"id": None}, {"client_id": cid, "job_id": job_id, "name": label, "source": "notice" if own else "client", "state": "in", **got, "enclose": 0, "created": _now()}))
                        changes.append(jobs.log_row(cid, job_id, "PDF of the notice added." if own else f"{label} added."))
                except BaseException:
                    papers.abandon(self._out(), moves)
                    raise
                undo = self._put(st, changes, moves)
                return {"job": self._full(st, job_id), "undo": undo}
            finally:
                st.close()

    def _check_job(self, job_id: int, paper_id: int | str | None):
        """Before a dialog opens: is what it is for still there?"""
        st = self._data()
        try:
            self._desk(st, job_id)
            if paper_id not in (None, "notice"):
                self._paper(st, paper_id)
        finally:
            st.close()

    @_call()
    def paper_pick(self, job_id: int, paper_id: int | str | None = None):
        self._check_job(job_id, paper_id)
        got = self._window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=paper_id is None, file_types=_TYPES)
        if not got:
            return {"cancelled": True}
        picked = [Path(got)] if isinstance(got, str) else [Path(p) for p in got]
        return self._add_files(job_id, paper_id, [(p.name, p) for p in (picked[:1] if paper_id is not None else picked)])

    @_call()
    def paper_drop(self, job_id: int, paper_id: int | str | None, name: str, b64: str):
        return self._add_files(job_id, paper_id, [(str(name or "Paper"), _bytes(b64))])

    @_call()
    def open_paper(self, paper_id: int):
        st = self._data()
        try:
            row = self._paper(st, paper_id)
        finally:
            st.close()
        if not row["file"]:
            raise Problem("There is no file for this paper yet.")
        p = papers.locate(self._out(), row["file"])
        if not p.is_file():
            raise Problem(f"{p.name} is not in its folder any more. It may have been moved, renamed or deleted. Add it again.")
        if papers.is_program(p.name):   # a backup from elsewhere can hold anything
            raise Problem("That file is a program, so it is not opened from here.")
        self._show_file(p)

    @_call()
    def open_job_folder(self, job_id: int):
        st = self._data()
        try:
            _, j, _ = self._desk(st, job_id)
        finally:
            st.close()
        p = papers.locate(self._out(), j["data"]["folder"]) if j["data"].get("folder") else papers.root(self._out())
        p.mkdir(parents=True, exist_ok=True)
        self._show_file(p)
        return {"path": str(p)}

    # ---------- letters ----------
    @staticmethod
    def _letter_kind(kind: str):
        if kind not in ("reply", "request"):
            raise Problem("That kind of letter isn't in the app.")

    def _letter(self, st: Store, job_id: int, kind: str) -> dict:
        desk, j, _ = self._desk(st, job_id)
        return self._model(self._ctx(st, desk, j), kind, self._letter_row(st, job_id, kind)[1], j["data"].get("folder") or "")

    @_call()
    def letter(self, job_id: int, kind: str):
        self._letter_kind(kind)
        st = self._data()
        try:
            return {"letter": self._letter(st, job_id, kind)}
        finally:
            st.close()

    def _put_letter(self, st: Store, j: dict, kind: str, data: dict, *more):
        rid, _ = self._letter_row(st, j["id"], kind)
        row = {"client_id": j["client_id"], "job_id": j["id"], "kind": kind, "data": json.dumps(data, ensure_ascii=False)}
        return self._write(st, [("job_letters", {"id": rid}, row if rid else {**row, "created": _now()}), *more])

    @_call(writes=True)
    def save_letter(self, job_id: int, kind: str, change: dict):
        """change: any of fields {key: value}, parts {key: on}, edits {block id: {text, base}}; None for one of them brings the
        automatic one back. An edit without a base was made to, or kept against, the text as it is now."""
        from . import letters
        self._letter_kind(kind)
        if not isinstance(change, dict) or set(change) - {"fields", "parts", "edits"} or not all(isinstance(v, dict) for v in change.values()):
            raise Problem("There is nothing to save.")
        st = self._data()
        try:
            desk, j, _ = self._desk(st, job_id)
            _, state = self._letter_row(st, job_id, kind)
            new = {**state, **{k: dict(state.get(k) or {}) for k in ("fields", "parts", "edits")}}
            if any(len(str(v)) > most for part, most in (("fields", 20000), ("edits", 40000))
                   for v in ((x.get("text") if isinstance(x, dict) else x) for x in (change.get(part) or {}).values())):
                raise Problem("That text is too long for one paragraph. Shorten it, or finish the letter in Word.")   # never cut without a word
            for k, v in (change.get("fields") or {}).items():
                new["fields"][str(k)[:60]] = None if v is None else str(v)
            for k, v in (change.get("parts") or {}).items():
                new["parts"][str(k)[:60]] = None if v is None else bool(v)
            if change.get("edits"):
                auto = {b["id"]: letters._plain(b["auto"]) for b in letters.build(kind, self._ctx(st, desk, j), new)["blocks"]}
                for k, v in change["edits"].items():
                    text = v.get("text") if isinstance(v, dict) else v
                    if k not in auto:
                        continue   # its paragraph went while it was being typed in
                    if text is None:
                        new["edits"].pop(k, None)
                    else:
                        base = v.get("base") if isinstance(v, dict) else None
                        new["edits"][k] = {"text": str(text), "base": base if isinstance(base, str) else auto[k]}
            for part in ("fields", "parts"):
                new[part] = {k: v for k, v in new[part].items() if v is not None}
            undo = self._put_letter(st, j, kind, new)
            return {"letter": self._letter(st, job_id, kind), "job": self._full(st, job_id), "undo": undo}
        finally:
            st.close()

    def _job_folder(self, j: dict) -> str:
        if not j["data"].get("folder"):
            raise Problem("This notice has no folder yet. Add a paper to it first.")
        return j["data"]["folder"]

    @staticmethod
    def _write_letter(model: dict, path: Path, firm: dict):
        from . import letters
        (letters.write_docx if path.suffix == ".docx" else letters.write_pdf)(model, path, firm=firm)

    @_call(writes=True)
    def save_letter_file(self, job_id: int, kind: str, what: str):
        """Each file is a version of its own: one that was changed in Word is never written over."""
        self._letter_kind(kind)
        if what not in ("docx", "pdf"):
            raise Problem("A letter is saved as Word or PDF.")
        st = self._data()
        try:
            desk, j, _ = self._desk(st, job_id)
            ctx, (_, state) = self._ctx(st, desk, j), self._letter_row(st, job_id, kind)
            model = self._model(ctx, kind, state, j["data"].get("folder") or "")
            rel, path = papers.reserve(self._out(), self._job_folder(j), "Reply" if kind == "reply" else "Papers needed", "." + what)
            try:
                self._write_letter(model, path, ctx["firm"])
                files = [*(state.get("files") or []), {"name": path.name, "at": _now(), "sha_state": self._as_of(ctx, kind, state, _now())}]
                self._put_letter(st, j, kind, {**state, "files": files}, jobs.log_row(j["client_id"], job_id, f"{path.name} saved."))
            except BaseException:
                path.unlink(missing_ok=True)
                raise
            out = {"path": str(path), "name": path.name, "letter": self._letter(st, job_id, kind), "job": self._full(st, job_id)}
        finally:
            st.close()
        self._show_file(path)
        return out

    @_call(writes=True)
    def reply_pack(self, job_id: int):
        """A folder with the reply and what it encloses, numbered as in the letter, ready to upload. count: the enclosed papers."""
        st = self._data()
        try:
            desk, j, _ = self._desk(st, job_id)
            ctx, (_, state) = self._ctx(st, desk, j), self._letter_row(st, job_id, "reply")
            model = self._model(ctx, "reply", state, j["data"].get("folder") or "")
            sent = [p for p in desk.papers[job_id] if p["enclose"] and p["state"] == "in"]
            for p in sent:
                if not p["file"]:
                    raise Problem(f"{p['name']} is marked to be enclosed but has no file. Add the file, or don't enclose it.")
                if not papers.locate(self._out(), p["file"]).is_file():
                    raise Problem(f"{p['name']} is not in its folder any more. Add it again, or don't enclose it.")
            rel, folder = papers.reserve(self._out(), self._job_folder(j), f"Reply pack {date.today().isoformat()}")
            folder.mkdir()
            try:
                for ext in (".pdf", ".docx"):
                    self._write_letter(model, folder / f"Reply{ext}", ctx["firm"])
                for n, p in enumerate(sent, 1):
                    src = papers.locate(self._out(), p["file"])
                    ext = papers.split(src.name)[1]
                    room = max(20, papers.MAX_PATH - len(str(folder.absolute())) - len(ext) - 6)
                    shutil.copyfile(src, folder / f"{n:02d} {papers.safe(p['name'], min(papers.MAX_NAME, room))}{ext}")
                files = [*(state.get("files") or []), {"name": f"{folder.name}/Reply.pdf", "at": _now(), "sha_state": self._as_of(ctx, "reply", state, _now())}]
                n = len(sent)
                self._put_letter(st, j, "reply", {**state, "files": files}, jobs.log_row(j["client_id"], job_id, f"Reply pack made with {n} paper{'s' if n != 1 else ''}."))
            except BaseException:
                shutil.rmtree(folder, ignore_errors=True)
                raise
            out = {"path": str(folder), "count": len(sent), "job": self._full(st, job_id)}
        finally:
            st.close()
        self._show_file(folder)
        return out

    @_call()
    def request_text(self, job_id: int):
        from . import letters
        st = self._data()
        try:
            model = self._letter(st, job_id, "request")
        finally:
            st.close()
        return {"subject": model["subject"], "text": letters.as_text(model)}

    @_call()
    def open_portal(self, job_id: int):
        st = self._data()
        try:
            _, j, eng = self._desk(st, job_id)
            url = jobs.kind_of(j["kind"])["portal"] or (jobs.filing_of(eng, j) or {}).get("portal") or ""
        finally:
            st.close()
        if not url.startswith("https://"):
            raise Problem("No website is known for this kind of notice.")
        webbrowser.open(url)
        return {"url": url}
