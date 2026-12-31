"""Works out each client's filings from the rules, the events that happened and what the user has recorded.

Only what the user records is stored; everything else is worked out again each time. A filing that has been filed keeps
the due date it was filed against."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import date, timedelta

from . import clients as cl
from .clients import Problem, squash, to_date
from .compliance import QUESTIONS, TYPES, Book, Occ, Who, applies, event_due, first_fy, formed_before, fy_name, fy_year, is_agm, kind_of, occurrence, occurrence_end, occurrences, parse_fy
from .store import Store

OPEN, FILED, NA = "open", "filed", "na"
STATES = (OPEN, FILED, NA)
OVERDUE_DAYS = 183   # six months
LOOK_BACK = 400      # days; how far back older regular filings are listed at all
_ACCOUNTS = re.compile(r"AOC-4|MGT-7|CSR-2")
_SNAP = ("name", "form", "area", "regulator", "period", "due", "steps", "keepReady", "portal", "law", "source", "confidence", "why", "task")


def nice(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def is_planned(e: dict, on: date, today: date) -> bool:
    """An event that is recorded ahead, like a Board meeting that has been called."""
    return bool(e.get("planned")) and on > today


def event_when(e: dict, on: date, today: date) -> str:
    """"AGM held on 5 May 2027". Of a notice the date entered is the last day to reply, not the day it came."""
    if is_planned(e, on, today):
        return f"{e['planned']['name']} for {nice(on)}"
    return f"{e.get('name', '')}, {e['date_is']} {nice(on)}" if e.get("date_is") else f"{e.get('name', '')} on {nice(on)}"


def d_or_none(s: str | None) -> date | None:
    try:
        return date.fromisoformat(s or "")
    except ValueError:
        return None


def event_applies(event: dict, client: dict) -> bool | None:
    return applies(event, client)[0]


class Engine:
    """One look at the database; make a new one after a change."""

    def __init__(self, st: Store, book: Book, client_id: int | None = None, today: date | None = None):
        self.book, self.today = book, today or date.today()
        self.clients = {c["id"]: c for c in cl.load(st, client_id)}
        only = {} if client_id is None else {"client_id": client_id}
        self.states: dict[int, dict[str, dict]] = defaultdict(dict)
        for r in st.rows("filings_state", **only):
            self.states[r["client_id"]][r["filing_key"]] = r
        self.events: dict[int, list[dict]] = defaultdict(list)
        for r in st.rows("client_events", **only):
            self.events[r["client_id"]].append(r)
        self.manual: dict[int, list[dict]] = defaultdict(list)
        for r in st.rows("client_manual", **only):
            self.manual[r["client_id"]].append(r)
        self._occ: dict[tuple, list[Occ]] = {}
        self._who: dict[int, Who] = {}
        self._applies: dict[tuple[int, str], tuple] = {}

    # ---------- parts ----------
    def _client(self, cid) -> dict:
        c = self.clients.get(cid) if isinstance(cid, int) else None
        if not c:
            raise Problem("That client is no longer in the app.")
        return c

    def who(self, c: dict) -> Who:
        if c["id"] not in self._who:
            agm = {parse_fy(k): d_or_none(v) for k, v in c["agm"].items()}
            self._who[c["id"]] = Who(c["type"], d_or_none(c.get("incorporated")), {k: v for k, v in agm.items() if k and v})
        return self._who[c["id"]]

    def _occurrences(self, rule: dict, c: dict, lo: date, hi: date) -> list[Occ]:
        w = self.who(c)
        plain = not w.incorporated and (kind_of(rule["due"]) != "agm" or not w.agm)
        if plain or formed_before(rule["due"], lo, w):   # the same for most clients
            key = (rule["id"], lo, hi)
            if key not in self._occ:
                self._occ[key] = occurrences(rule["due"], lo, hi, w)
            return self._occ[key]
        return occurrences(rule["due"], lo, hi, w)

    def _covers(self, rule: dict, c: dict, occ: Occ) -> bool:
        """False for the accounts and annual return of a year in which a new company did not have to close its books."""
        first = first_fy(self.who(c).incorporated, c["type"])
        return not (first is not None and kind_of(rule["due"]) == "year" and fy_year(occ.end) < first and _ACCOUNTS.match(rule["form"]))

    def _applied(self, rule: dict, c: dict) -> tuple:
        key = (c["id"], rule["id"])
        if key not in self._applies:
            self._applies[key] = applies(rule, c)
        return self._applies[key]

    def _dress(self, c: dict, key: str, base: dict, due: date, *, estimated=False, manual=False, ask=()) -> dict:
        """A Filing as the page sees it: what was worked out, with what was recorded laid over it."""
        s = self.states[c["id"]].get(key) or {}
        state = s.get("state") or OPEN
        snap = json.loads(s["snap"]) if s.get("snap") and state != OPEN else {}
        orig = d_or_none(snap.get("due")) or due
        final = d_or_none(s.get("due_override")) or orig
        moved = final != orig
        if state != OPEN:
            estimated, ask = False, ()
        return {
            "key": key, "clientId": c["id"], "clientName": c["name"], "owner": c.get("owner") or "", "ruleId": base.get("ruleId", ""),
            "name": base["name"], "form": base.get("form", ""), "area": base.get("area", "Other"), "regulator": base.get("regulator", ""),
            "period": base.get("period", ""), "fy": base.get("fy", ""), "due": final.isoformat(), "origDue": orig.isoformat(),
            "estimated": estimated and not moved, "moved": moved, "movedBy": s.get("moved_by") or "" if moved else "",
            "confidence": base.get("confidence", "sure"), "state": state, "filedOn": s.get("filed_on") or "", "ack": s.get("ack") or "",
            "note": s.get("note") or "", "stepsDone": json.loads(s.get("steps") or "[]"), "reason": s.get("reason") or "", "why": base.get("why", ""), "who": base.get("who", ""),
            "steps": base.get("steps") or [], "keepReady": base.get("keepReady") or [], "portal": base.get("portal") or "",
            "law": base.get("law") or "", "source": base.get("source") or "", "checked": base.get("checked", ""), "maybe": list(ask),
            "questions": [QUESTIONS[k] for k in ask if k in QUESTIONS],
            "ruleNote": " ".join(x for x in (base.get("estimateNote") if estimated and not moved else "", base.get("note")) if x),
            "daysLeft": (final - self.today).days, "manual": manual,
            "task": bool(base.get("task")), "kind": "manual" if manual else "event" if key.startswith("event:") else "rule", "eventRowId": base.get("eventRowId"),
        }

    @staticmethod
    def _base(r: dict, **more) -> dict:
        return {**{k: r.get(k) for k in ("name", "form", "area", "regulator", "who", "steps", "portal", "law", "source", "confidence",
                                         "checked", "note", "task")}, "keepReady": r.get("keep_ready"), **more}

    def _regular(self, c: dict, rule: dict, occ: Occ, sure, ask: list[str], why: list[str]) -> dict:
        text = "Check if this applies" if sure is None else ", ".join(why) or rule.get("who", "")
        got = self._dress(c, f"{rule['id']}|{occ.period}", self._base(rule, ruleId=rule["id"], period=occ.label, fy=occ.period if kind_of(rule["due"]) == "agm" else "", why=text,
                           estimateNote=occ.note), occ.due, estimated=occ.estimated, ask=ask)
        held = self.who(c).agm.get(parse_fy(occ.period)) if is_agm(rule["due"]) else None
        if held and held <= self.today and got["state"] == OPEN:
            got.update(state=FILED, filedOn=held.isoformat(), maybe=[], questions=[])   # the AGM date says that it was held
        return got

    def _kept(self, c: dict, key: str) -> dict | None:
        """A closed filing whose rule, event or client profile has changed since: shown as it was recorded."""
        s = self.states[c["id"]].get(key)
        if not s or s["state"] != FILED or not s["snap"]:
            return None
        snap = json.loads(s["snap"])
        return self._dress(c, key, {**snap, "ruleId": key.split("|")[0] if not key.startswith("event:") else ""},
                           d_or_none(snap.get("due")) or self.today, manual=key.startswith("manual:"))

    def event_filings(self, c: dict, row: dict, *, preview: bool = False) -> list[dict]:
        """The forms one event calls for. A question left open keeps its forms in the list, to be checked."""
        on = date.fromisoformat(row["date"])
        extra = json.loads(row["extra"] or "{}")
        e = self.book.events.get(row["event_id"]) or json.loads(row["snap"] or "null")
        if not e:
            return []
        rid, out, labels = row.get("id") or "new", [], {x["key"]: x["label"] for x in e.get("extra") or ()}
        ahead = is_planned(e, on, self.today)
        for f in e["forms"]:
            if f.get("before") and not ahead:
                continue
            key = f"event:{rid}|{f['id']}"
            when = f.get("when") or {}
            if any(isinstance(extra.get(k), bool) and extra[k] != v for k, v in when.items()):
                continue
            sure, ask, _ = applies(f, c)
            if sure is False:
                continue
            open_q = [k for k in when if not isinstance(extra.get(k), bool)]
            base = self._base({**f, "area": f.get("area") or e.get("area") or "MCA", "regulator": f.get("regulator") or e.get("regulator") or f.get("area") or "MCA",
                               "checked": e.get("checked", "")}, ruleId="", why=event_when(e, on, self.today), who=(e["planned"] if ahead else e).get("who", ""), eventRowId=row.get("id"),
                              period=extra.get("ref") or "")
            got = self._dress(c, key, base, event_due(f, on), ask=[*ask, *open_q])
            got["notBefore"] = on.isoformat() if got["origDue"] > on.isoformat() and not f.get("early") else ""
            got["questions"] = [QUESTIONS[k] for k in ask if k in QUESTIONS] + [labels.get(k, k) for k in open_q]
            out.append(got)
        if not preview:
            have = {f["key"] for f in out}
            out += [k for key in self.states[c["id"]] if key.startswith(f"event:{rid}|") and key not in have and (k := self._kept(c, key))]
        return out

    def _manual(self, c: dict, row: dict) -> dict:
        return self._dress(c, f"manual:{row['id']}", {"name": row["name"], "area": "Other", "why": "Added by you"},
                           date.fromisoformat(row["due"]), manual=True)

    # ---------- questions ----------
    def one(self, cid: int, key: str) -> dict:
        """The filing with this key. Problem if the client has no such filing."""
        got = self._live(cid, key) or self._kept(self._client(cid), key)
        if not got:
            raise Problem("That filing is no longer on this client's list.")
        return got

    def _live(self, cid: int, key: str) -> dict | None:
        """The filing as the rules, events and dates give it today; None for one that is only on record."""
        c, got = self._client(cid), None
        head, _, period = str(key).partition("|")
        if head.startswith("event:"):
            row = next((e for e in self.events[cid] if f"event:{e['id']}" == head), None)
            got = next((f for f in self.event_filings(c, row, preview=True) if f["key"] == key), None) if row else None
        elif head.startswith("manual:"):
            row = next((m for m in self.manual[cid] if f"manual:{m['id']}" == key), None)
            got = self._manual(c, row) if row else None
        elif head in self.book.rules:
            rule = self.book.rules[head]
            occ = occurrence(rule["due"], period, self.who(c))
            sure, ask, why = self._applied(rule, c)
            got = self._regular(c, rule, occ, sure, ask, why) if occ and sure is not False and self._covers(rule, c, occ) else None
        return got

    def questions(self, cid: int) -> list[str]:
        """What is still to be answered about a client before all its regular filings are known."""
        c, out = self._client(cid), {}
        for rule in self.book.rules.values():
            if (rule["due"].get("until") or "9999") >= (self.today - timedelta(days=OVERDUE_DAYS)).isoformat():
                out.update(dict.fromkeys(self._applied(rule, c)[1]))
        return list(out)

    def window(self, lo: date, hi: date, client_ids=None, area: str | None = None, include_done: bool = True, older: bool = False) -> list[dict]:
        """Every filing due in lo..hi, as moved by the user, earliest first. older: also open ones due before lo that the
        user entered or changed."""
        out, a, b = [], lo.isoformat(), hi.isoformat()
        for cid, c in self.clients.items():
            if client_ids is not None and cid not in client_ids:
                continue
            mine: list[dict] = []
            for rule in self.book.rules.values():
                if area and rule["area"] != area:
                    continue
                sure, ask, why = self._applied(rule, c)
                if sure is False:
                    continue
                for occ in self._occurrences(rule, c, lo, hi):
                    if not self._covers(rule, c, occ):
                        continue
                    mine.append(self._regular(c, rule, occ, sure, ask, why))
            for row in self.events[cid]:
                mine += self.event_filings(c, row)
            mine += [self._manual(c, m) for m in self.manual[cid]]
            seen = {f["key"] for f in mine}
            for key, s in self.states[cid].items():   # moved into this period, or on record
                if key not in seen and (s["due_override"] or s["state"] != OPEN or older and s["note"]) and not self._closed_outside(s, a, b, include_done):
                    try:
                        mine.append(self.one(cid, key))
                    except Problem:
                        pass
            out += mine
        out = [f for f in out if (a <= f["due"] or older and f["state"] == OPEN and self._touched(f)) and f["due"] <= b and (not area or f["area"] == area) and (include_done or f["state"] == OPEN)]
        return sorted(out, key=lambda f: (f["due"], f["name"], f["clientName"].casefold()))

    @staticmethod
    def _closed_outside(s: dict, a: str, b: str, include_done: bool) -> bool:
        """A filing on record as filed or not applicable that window() would leave out again. There are tens of thousands
        after a few years, so they are told apart by their row alone, by the date _dress() would give them."""
        if (s["state"] or OPEN) == OPEN:
            return False
        if not include_done:
            return True
        due = d_or_none(s["due_override"]) or d_or_none(json.loads(s["snap"]).get("due") if s["snap"] else "")
        return due is not None and not a <= due.isoformat() <= b

    @staticmethod
    def _touched(f: dict) -> bool:
        return f["kind"] != "rule" or f["moved"] or bool(f["note"])

    def before_added(self, f: dict) -> bool:
        """An open regular filing that was due before the client was entered in the app. The app can't know whether it
        was filed, so it isn't called overdue. What the user entered or changed is never one of these."""
        return (f["kind"] == "rule" and f["state"] == OPEN and f["due"] < self.today.isoformat() and not self._touched(f)
                and f["due"] < self.clients[f["clientId"]]["created"])

    def hidden(self, f: dict) -> bool:
        """An open regular filing that isn't called overdue: from before the client was added, or over six months late
        without the user ever having touched it. The page says how many there are and shows them when asked."""
        return self.before_added(f) or (f["state"] == OPEN and not self._touched(f)
                                        and f["due"] < (self.today - timedelta(days=OVERDUE_DAYS)).isoformat())

    def overdue(self, client_ids=None, area: str | None = None, earlier: bool = False) -> tuple[list[dict], list[dict], int]:
        """(overdue filings, those that would be if they apply, number of hidden ones left out)."""
        late = self.window(self.today - timedelta(days=LOOK_BACK), self.today - timedelta(days=1), client_ids, area, False, older=True)
        keep = [f for f in late if earlier or not self.hidden(f)]
        return [f for f in keep if not f["maybe"]], [f for f in keep if f["maybe"]], len(late) - len(keep)

    # ---------- changes ----------
    def changes(self, cid: int, key: str, change: dict, moved_by: str = "") -> tuple[str, dict, dict]:
        """The row to write for a change the user made: any of {state, filedOn, ack, note, reason, due}."""
        f, old = self.one(cid, key), self.states[cid].get(key) or {}
        if not isinstance(change, dict):
            raise Problem("There is nothing to save.")
        out = {k: old.get(k) or "" for k in ("filed_on", "ack", "note", "due_override", "reason", "moved_by", "snap", "steps")}
        state = change.get("state") or f["state"]
        if state not in STATES:
            raise Problem("A filing is open, filed or not applicable.")
        out["state"] = state
        for k, to in (("ack", "ack"), ("note", "note"), ("reason", "reason")):
            if change.get(k) is not None:
                out[to] = str(change[k]).replace("\r\n", "\n").strip()
        if "due" in change:
            out["due_override"] = out["moved_by"] = ""
            if change["due"]:
                due = to_date(change["due"], "due date").isoformat()
                if due != f["origDue"]:
                    out["due_override"] = due
                    out["moved_by"] = moved_by or (f["movedBy"] if due == f["due"] else "")
        if change.get("stepsDone") is not None:
            out["steps"] = json.dumps(sorted({n for n in change["stepsDone"] if isinstance(n, int) and 0 <= n < 200}))
        if state != FILED and (change.get("state") or change.get("due")) and not self._live(cid, key):
            raise Problem(f"{f['name']} stays here as a record only: it no longer applies to {f['clientName']}. "
                          "Change the client's answers or the event first, then change this filing.")
        if state == FILED:
            on = to_date(change["filedOn"], "filing date") if change.get("filedOn") else d_or_none(out["filed_on"] or f["filedOn"]) or self.today
            if on > self.today:
                raise Problem("The filing date is in the future." if not f["task"] else "That date is in the future.")
            if on.isoformat() < f.get("notBefore", "") and (change.get("state") or change.get("filedOn")):
                raise Problem(f"That is before it happened: {f['why']}. Check the date.")
            out["filed_on"], out["reason"] = on.isoformat(), ""
        elif state == NA:
            if not out["reason"]:
                raise Problem("Say in a few words why this filing doesn't apply.")
            out["filed_on"] = out["ack"] = ""
        else:
            out["filed_on"] = out["ack"] = out["reason"] = ""
        if state == OPEN:
            out["snap"] = ""
        elif f["state"] == OPEN or not out["snap"]:
            out["snap"] = json.dumps({**{k: f[k] for k in _SNAP}, "due": f["origDue"]}, ensure_ascii=False)
        return "filings_state", {"client_id": cid, "filing_key": key}, out

    def event_row(self, cid: int, event_id: str, on, extra, row: dict | None = None) -> dict:
        """A checked client_events row. Problem when the event can't be recorded for this client."""
        c = self._client(cid)
        e = self.book.events.get(event_id) or (json.loads(row["snap"] or "null") if row else None)
        if not e:
            raise Problem("Choose what happened.")
        if event_applies(e, c) is False:
            raise Problem(f"{e['name']} doesn't apply to this client ({TYPES.get(c['type'], 'type not set').lower() if c['type'] != 'llp' else 'LLP'}).")
        d = to_date(on, "date it happened")
        if d > self.today + timedelta(days=366):
            raise Problem("Check the year: that date is more than a year ahead.")
        born = d_or_none(c.get("incorporated"))
        if born and d < born:
            raise Problem(f"That is before {c['name']} was formed, on {nice(born)}.")
        keys = {x["key"] for x in e.get("extra") or ()}
        fy = str((extra or {}).get("agm_fy") or "") if is_agm_event(event_id) else ""
        if row and is_agm_event(event_id) and not fy and (was := event_agm_year(row)) in agm_years(d):
            fy = was   # correcting the day doesn't change which year's AGM it was
        ref = squash((extra or {}).get("ref"))[:80] if e.get("ref") else ""
        extra = {k: v for k, v in (extra or {}).items() if k in keys and isinstance(v, bool)}
        if fy:
            if fy not in agm_years(d):
                raise Problem("Choose the financial year of the AGM.")
            extra["agm_fy"] = fy
        if ref:
            extra["ref"] = ref
        if row and e.get("planned") and d <= self.today:   # said again once its day has come: so it was held
            extra["held"] = True
        return {"client_id": cid, "event_id": event_id, "date": d.isoformat(), "extra": json.dumps(extra), "snap": json.dumps(e, ensure_ascii=False)}

    def event_info(self, row: dict, filings: bool = True) -> dict:
        e = self.book.events.get(row["event_id"]) or json.loads(row["snap"] or "{}")
        c, on, extra = self._client(row["client_id"]), date.fromisoformat(row["date"]), json.loads(row["extra"] or "{}")
        ahead = is_planned(e, on, self.today)
        # its day has passed since it was recorded, and nobody has said that it took place
        ask = bool(e.get("planned")) and not ahead and not extra.get("held") and (row.get("created") or row["date"])[:10] < row["date"]
        return {"id": row["id"], "eventId": row["event_id"], "name": (e["planned"] if ahead else e).get("name", ""), "askHeld": ask, "date": row["date"], "dateIs": e.get("date_is", ""), "extra": extra,
                "clientId": c["id"], "clientName": c["name"], "planned": on > self.today,
                **({"filings": sorted(self.event_filings(c, row), key=lambda f: f["due"])} if filings else {})}


def is_agm_event(event_id: str) -> bool:
    return event_id in ("agm_held", "agm_held_listed")


def agm_year(on: date) -> str:
    """The financial year an AGM held on that day belongs to: the last one that had ended."""
    return fy_name(fy_year(on) - 1)


def agm_years(on: date) -> list[str]:
    """The years it can have been for: the last one that had ended or, held late, the one before."""
    return [fy_name(fy_year(on) - n) for n in (1, 2)]


def event_agm_year(row: dict) -> str:
    """The year the user chose for a recorded AGM, or the usual one."""
    return json.loads(row["extra"] or "{}").get("agm_fy") or agm_year(date.fromisoformat(row["date"]))


# ---------------------------------------------------------------- an update that extends a due date

_CODE = re.compile(r"\b([A-Z]{2,5})[\s-]?(\d{1,3}[A-Z]{0,2})\b|\b(\d{2,3}[A-Z]{1,3})\b|\bForms?\s+(?:No\.?\s*)?(\d{1,3}[A-Z]{0,3})\b")
_NOT_FORMS = ("SA", "FY", "AY", "NO", "OF", "SO", "GSR", "IND", "AS", "RULE", "SEC")
_FY_IN = re.compile(r"\b(F\.?Y\.?|A\.?Y\.?|financial year|assessment year|tax year)\s*(\d{4})\s*[-–]\s*(?:20)?(\d{2})\b", re.I)
_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
_MONTH_IN = re.compile(rf"\b(?:month|period|quarter|months|tax period|half[- ]year)\b[^.;]{{0,25}}?\b({_MONTHS}),?\s+(\d{{4}})|\bfor\s+({_MONTHS}),?\s+(\d{{4}})", re.I)
_QUARTER_IN = re.compile(r"\bQ([1-4])\b|\b(first|second|third|fourth) quarter\b", re.I)


# notices that name what is filed rather than the form: (words in the title, form or name of the filing, its area)
_PHRASES = [(re.compile(a, re.I), re.compile(b, re.I), area) for a, b, area in (
    (r"^(?!.*\bLLP).*\bfinancial statements?\b", r"^AOC-4", "MCA"), (r"^(?!.*\b(?:GST|LLP|TDS)).*\bannual returns?\b", r"^MGT-7", "MCA"),
    (r"\bGST\b.*\bannual returns?\b|\bannual returns?\b.*\bGST\b", r"^GSTR-9", "GST"), (r"\btax audit\b", r"tax audit", "Income tax"),
    (r"\breturns? of income\b|\bincome[- ]tax returns?\b|\bITRs?\b", r"^ITR", "Income tax"),
    (r"\bLLP\b.*\bannual returns?\b", r"^LLP Form 11", "MCA"))]


def form_codes(text: str) -> set[str]:
    """{"GSTR9C", "AOC4"} in "FORM GSTR-9C and AOC-4", however they are spaced; {"LLP8"} in "LLP Form 8" and "Form 8 LLP"."""
    out = set()
    text = re.sub(r"\b(MSME|LLP)[\s-]+Form[\s-]*(?:No\.?\s*)?(\d+)", r"\1-\2", text)
    text = re.sub(r"\bForm[\s-]*(?:No\.?\s*)?(\d+)\s*\(?\s*(LLP|MSME)\b", r"\2-\1", text)
    text = re.sub(r"\b([A-Z]{3,5})-(\d+[A-Z]?)\s*/\s*(?=\d+[A-Z]?\b)", r"\1-\2 \1-", text)
    for a, b, c, d in _CODE.findall(text):
        if a not in _NOT_FORMS:
            out.add(a + b if a and a not in ("FORM", "FORMS") else b or c or d)
    return out


def period_named(title: str) -> tuple[int | None, tuple[int, int] | None]:
    """(year the financial year starts in, (year, month)) as far as a title names one."""
    m, n = _FY_IN.search(title), _MONTH_IN.search(title)
    fy = int(m[2]) - (m[1][0].upper() == "A") if m else None
    month = (int(n[2] or n[4]), _MONTHS.split("|").index((n[1] or n[3]).capitalize()) + 1) if n else None
    return fy, month


def quarter_named(title: str) -> str:
    """"Q3" in "for Q3 of FY 2026-27" and "for the third quarter"; "" if none is named."""
    m = _QUARTER_IN.search(title)
    return "" if not m else f"Q{m[1] or ('first', 'second', 'third', 'fourth').index(m[2].lower()) + 1}"


def extension_matches(title: str, new: date | None, filings: list[dict]) -> list[dict]:
    """The open filings an extension notice seems to be about. likely: False when it names the form but no period, and the
    client has several of that form open."""
    codes, (fy, month), quarter = form_codes(title), period_named(title), quarter_named(title)
    out = []
    for f in filings:
        if f["state"] != OPEN or f["kind"] != "rule" or new and f["due"] >= new.isoformat():
            continue
        period = f["key"].partition("|")[2]
        occ_fy, part = parse_fy(period[:7]), period[8:]
        if month and re.fullmatch(r"\d{4}-\d{2}", period) and occ_fy is None and period != f"{month[0]}-{month[1]:02d}":
            continue
        if part[:1] in ("Q", "H") and (quarter and part[:1] == "Q" and part != quarter or month and (last := occurrence_end(period)) and (last.year, last.month) != month):
            continue
        if month and part[:1] == "I" and re.match(rf"(?:{_MONTHS}) \d{{4}}$", f["period"]) and f["period"] != f"{_MONTHS.split('|')[month[1] - 1]} {month[0]}":
            continue
        if occ_fy is None:
            y, m = map(int, period.split("-"))
            occ_fy = fy_year(date(y, m, 1))
        if fy is not None and occ_fy != fy:
            continue
        if codes & form_codes(f["form"]) or not codes and any(
                a.search(title) and area == f["area"] and (b.search(f["form"]) or b.search(f["name"])) for a, b, area in _PHRASES):
            out.append(f)
    many = Counter((f.get("clientId"), f["key"].partition("|")[0]) for f in out)
    return [{**f, "likely": bool(fy is not None or month or quarter) or many[f.get("clientId"), f["key"].partition("|")[0]] == 1} for f in out]


def search_rank(q: str, name: str, *more: str) -> int:
    """How well an entry fits what was typed, best first: the name starts with it, has a word that does, has it anywhere, or
    only the rest does. "agm" is the AGM before "Yearly accounts", whose form it is not."""
    q, name = squash(q).casefold(), name.casefold()
    return 0 if name.startswith(q) else 1 if re.search(rf"(?<!\w){re.escape(q)}", name) else 2 if text_match(q, name) else 3


def word_match(q: str, *texts: str) -> bool:
    """As text_match, but each word typed has to start a word: "ESI" is not in "resigned"."""
    hay = " ".join(squash(t) for t in texts).casefold()

    def starts(w: str, text: str) -> bool:
        return bool(re.search(rf"(?<!\w){re.escape(w)}", text))
    return all(starts(w, hay) or starts(w.replace("-", ""), hay.replace("-", "")) for w in q.casefold().split())


def text_match(q: str, *texts: str) -> bool:
    hay = " ".join(squash(t) for t in texts).casefold()
    return all(w in hay or w.replace("-", "") in hay.replace("-", "") for w in q.casefold().split())
