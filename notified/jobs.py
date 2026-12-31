"""Jobs: a notice from the day it arrives to the reply. What a job says, its sums and its checks; no dialogs, no files.

A job belongs to a filing of the calendar, and the filing holds what both show: the reply date, whether and when it was
answered, and the acknowledgement number. So they can't differ, also when a 1.0 that doesn't know jobs changed the filing."""
from __future__ import annotations

import functools
import json
import logging
import re
import uuid
from collections import defaultdict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .clients import Problem, squash, to_date
from .filings import FILED, NA, OPEN, Engine, d_or_none, nice
from .paths import resource
from .store import Store

log = logging.getLogger("notified")

STEPS = [("read", "Read"), ("papers", "Papers"), ("figures", "Figures"), ("reply", "Reply"), ("check", "Check"), ("send", "Send")]
STATES = ("open", "replied", "closed")
SOURCES = ("client", "office", "notice")
PAPER_STATES = ("want", "in", "na")
CHANGES = ("title", "ref", "dated", "period", "to", "asked", "points", "figures", "handler", "notes", "step", "checks", "outcome", "drafts")
# typed in the page and not sent off yet: who should read the reply and why, the reader's remarks, how it was filed
DRAFTS = {"to": 80, "note": 2000, "say": 4000, "ack": 80, "on": 10}
_LIMITS = {"title": 200, "ref": 80, "period": 80, "handler": 120}   # on one line
_LONG = {"to": 600, "asked": 2000, "notes": 40000, "outcome": 4000}
_BLANK = {"name": "Notice", "short": "Notice", "area": "Other", "event": "", "extra": {}, "forms": [], "reply_form": "", "portal": "", "reply_days": None, "reply_unit": "days",
          "date_is": "", "about": "", "tip": "", "figures": "none", "interest": False, "papers": [], "opening": "", "points": [], "closing": [], "law": "",
          "source": "", "confidence": "check", "note": ""}
_OTHER = {**_BLANK, "id": "other", "name": "Other notice"}


# ---------------------------------------------------------------- notices.json

def load_notices(path) -> dict:
    """{"kinds": [...], "interest": {...}}. A file that is missing or broken leaves the kind "other", so the app still works."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        kinds = [{**_BLANK, **{f: v for f, v in k.items() if v is not None or f == "reply_days"}} for k in raw["kinds"]
                 if isinstance(k, dict) and re.fullmatch(r"[a-z0-9][a-z0-9_.-]*", str(k.get("id") or "")) and k.get("name")]
        interest = {k: v for k, v in (raw.get("interest") or {}).items() if isinstance(v, dict) and number(v.get("rate"))}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        log.error("notices.json: %s", e)
        kinds, interest = [], {}
    kinds = list({k["id"]: {**k, "short": k["short"] if k.get("short", "Notice") != "Notice" else k["name"]} for k in kinds}.values())
    if not any(k["id"] == "other" for k in kinds):
        kinds.append(_OTHER)
    return {"kinds": kinds, "interest": interest}


@functools.lru_cache(maxsize=1)
def notices() -> dict:
    return load_notices(resource("notices.json"))


def kinds() -> list[dict]:
    return notices()["kinds"]


def kind_of(kind_id: str) -> dict:
    """A kind that a later version dropped is shown like any other notice."""
    return next((k for k in kinds() if k["id"] == kind_id), None) or {**_OTHER, "id": kind_id}


def steps_of(kind: dict) -> list[tuple[str, str]]:
    return [s for s in STEPS if s[0] != "figures" or kind["figures"] != "none"]


# ---------------------------------------------------------------- numbers

def number(v, what: str = "amount") -> int | float | None:
    """Rupees from what was typed: 184000, "1,84,000.50", "₹ 500". None for a blank."""
    if v is None or isinstance(v, str) and not v.strip():
        return None
    try:
        if isinstance(v, bool):
            raise InvalidOperation
        d = Decimal(re.sub(r"(?i)^\s*(?:rs\.?|inr|₹)|[,\s]|/-\s*$", "", str(v)))
        if not d.is_finite() or not 0 <= d < 10 ** 14:
            raise InvalidOperation
    except InvalidOperation:
        raise Problem(f"Check the {what}: enter it in figures, such as 1,84,000.") from None
    d = d.quantize(Decimal("0.01"), ROUND_HALF_UP)
    return _plain(d)


def _plain(d: Decimal) -> int | float:
    return int(d) if d == d.to_integral_value() else float(d)


def _dec(v) -> Decimal:
    return Decimal(str(v or 0))


def inr(v) -> str:
    """₹1,84,000 the Indian way."""
    d = _dec(v).quantize(Decimal("0.01"), ROUND_HALF_UP)
    whole, _, paise = f"{abs(d):.2f}".partition(".")
    if len(whole) > 3:
        whole = re.sub(r"(?<=\d)(?=(?:\d\d)+$)", ",", whole[:-3]) + "," + whole[-3:]
    return f"{'-' if d < 0 else ''}₹{whole}{'' if paise == '00' else '.' + paise}"


def figures(f: dict, today: date, kind: dict | None = None) -> dict:
    """The sums of a job. kind: only one that calls for interest brings a rate of its own; any other needs the user's."""
    f = f or {}
    has = lambda k: f.get(k) is not None  # noqa: E731
    diff = _dec(f["shown"]) - _dec(f["paid"]) if has("shown") and has("paid") else _dec(f["claimed"]) if has("claimed") else None
    explained = sum((_dec(x.get("amount")) for x in f.get("explained") or []), Decimal(0))
    left = None if diff is None else diff - explained
    info = next(iter(notices()["interest"].values()), None) if kind and kind.get("interest") else None
    own = f.get("rate") is not None
    rate = f["rate"] if own else (info or {}).get("rate")
    start, end = d_or_none(f.get("due_on")), d_or_none(f.get("pay_on")) or today
    interest = None
    if f.get("use_interest") and left is not None and left > 0 and rate is not None and start and end > start:
        days, year = (end - start).days, 365 if own else int(info.get("days") or 365)
        amount = (left * _dec(rate) * days / (100 * year)).quantize(Decimal(1), ROUND_HALF_UP)
        interest = {"amount": int(amount), "days": days, "from": date.fromordinal(start.toordinal() + 1).isoformat(), "to": end.isoformat(),
                    "rate": rate, "own": own, "working": f"{inr(left)} × {rate:g}% × {days} day{'s' if days != 1 else ''} ÷ {year}",
                    "name": "Your own rate" if own else info.get("name") or "", "law": "" if own else info.get("law") or "",
                    "source": "" if own else info.get("source") or "", "checked": "" if own else info.get("checked") or "",
                    "note": "You typed this rate. Check it against the law." if own else info.get("note") or "", "estimate": True}
    return {"difference": None if diff is None else _plain(diff), "explained": _plain(explained), "left": None if left is None else _plain(left),
            "interest": interest, "total": None if left is None else _plain(max(left, Decimal(0)) + (interest["amount"] if interest else 0)),
            "builtInRate": info["rate"] if info else None}


# ---------------------------------------------------------------- what the user enters

def _day(v, what: str, today: date | None = None) -> str:
    if v in ("", None):
        return ""
    d = to_date(v, what)
    if today and d > today:
        raise Problem(f"The {what} is in the future.")
    return d.isoformat()


def _long(v, limit: int) -> str:
    return str(v or "").replace("\r\n", "\n").strip()[:limit]


def _items(v, what: str) -> list[dict]:
    if not isinstance(v, list) or len(v) > 200 or not all(isinstance(x, dict) for x in v):
        raise Problem(f"The {what} could not be read.")
    seen, out = set(), []
    for x in v:
        i = re.sub(r"[^\w-]", "", str(x.get("id") or ""))[:40]
        i = i if i and i not in seen else uuid.uuid4().hex[:8]
        seen.add(i)
        out.append({**x, "id": i})
    return out


def clean_figures(new: dict, old: dict | None = None) -> dict:
    if not isinstance(new, dict):
        raise Problem("The figures could not be read.")
    got = {"shown": None, "paid": None, "claimed": None, "explained": [], "due_on": "", "pay_on": "", "rate": None, "use_interest": False, **(old or {})}
    for k, what in (("shown", "amount shown"), ("paid", "amount paid"), ("claimed", "amount claimed"), ("rate", "rate of interest")):
        if k in new:
            got[k] = number(new[k], what)
    if got["rate"] is not None and got["rate"] > 100:
        raise Problem("Check the rate of interest: it is above 100% a year.")
    for k, what in (("due_on", "date the tax was due"), ("pay_on", "payment date")):
        if k in new:
            got[k] = _day(new[k], what)
    if "use_interest" in new:
        got["use_interest"] = bool(new["use_interest"])
    if "explained" in new:
        # point: the point of the notice the amount belongs to, where the notice asks for several amounts
        got["explained"] = [{"id": x["id"], "label": squash(x.get("label"))[:200], "amount": number(x.get("amount")), **({"point": x["point"][:40]} if isinstance(x.get("point"), str) and x["point"] else {})}
                            for x in _items(new["explained"] or [], "explained items")]
    return got


def clean_hearing(v) -> dict | None:
    """{on, time}, or None for none. The day can be over: a notice is also set up late."""
    if not v or not isinstance(v, dict) or not v.get("on"):
        return None
    return {"on": _day(v["on"], "date of the hearing"), "time": squash(v.get("time"))[:40]}


def guess_paper(stem: str, wanted: list[dict]) -> int | None:
    """Which of the papers still wanted a file is, going by its name. None when it is not plain, or fits two alike."""
    def words(s: str) -> set[str]:
        s = re.sub(r"gstr[\s_-]*(\d)[\s_-]*([a-c]?)(?![a-z])", r" gstr\1\2 ", s.casefold())
        got = {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", s)}
        return got - {"the", "for", "and", "of", "to", "from", "with", "in", "on", "any", "if", "all", "copy", "scan", "pdf", "file", "final", "new", "whatsapp", "image", "doc",
                      "paper", "year", "month", "period", "notice", *re.findall(r"(?<![a-z0-9])(?:\d{1,4}|jan\w*|feb\w*|mar\w*|apr\w*|may|jun\w*|jul\w*|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*)(?![a-z0-9])", s)}
    mine = words(stem)
    fits = sorted(((len(mine & words(p["name"])), p["id"]) for p in wanted), reverse=True)
    return fits[0][1] if fits and fits[0][0] and (len(fits) < 2 or fits[1][0] < fits[0][0]) else None


def clean(change: dict, old: dict, kind: dict, today: date) -> dict:
    """The job's data with a change laid over it. Problem when something in it can't be right."""
    out = dict(old)
    for k, limit in _LIMITS.items():
        if k in change:
            out[k] = squash(change[k])[:limit]
    for k, limit in _LONG.items():
        if k in change:
            out[k] = _long(change[k], limit)
    if not out.get("title"):
        raise Problem("Give the notice a title.")
    if "dated" in change:
        out["dated"] = _day(change["dated"], "date of the notice", today)
    if "points" in change:
        out["points"] = [{"id": p["id"], "ask": _long(p.get("ask"), 4000), "amount": number(p.get("amount")), "answer": _long(p.get("answer"), 20000)}
                         for p in _items(change["points"] or [], "points")]
    if "figures" in change:
        out["figures"] = clean_figures(change["figures"], old.get("figures"))
    if "checks" in change:
        if not isinstance(change["checks"], dict):
            raise Problem("There is nothing to save.")
        out["checks"] = {**(old.get("checks") or {}), "read": bool(change["checks"].get("read"))}
    if "drafts" in change:
        if not isinstance(change["drafts"], dict):
            raise Problem("There is nothing to save.")
        out["drafts"] = {k: t for k, limit in DRAFTS.items() if (t := _long(change["drafts"].get(k), limit))}
    return out


def without_drafts(d: dict, *done: str) -> dict:
    """The job's data once these drafts have been sent off."""
    return {**d, "drafts": {k: v for k, v in (d.get("drafts") or {}).items() if k not in done}}


def reached(step: str, d: dict, papers: list[dict], names: list[str]) -> str:
    """The step the work is at: the one gone on to, or a later one that has been worked on already."""
    done = {"papers": bool(d.get("asked_for")) or any(p["source"] != "notice" and p["state"] == "in" for p in papers),
            "figures": bool((d.get("figures") or {}).get("explained")),
            "reply": any(p.get("answer") for p in d.get("points") or []),
            "check": bool(d.get("review")) or bool((d.get("checks") or {}).get("read"))}
    return max([step, *(k for k, v in done.items() if v and k in names)], key=names.index)


def same_ref(ref: str) -> str:
    return re.sub(r"[\W_]", "", str(ref or "")).casefold()


# ---------------------------------------------------------------- the rows

def data_of(row: dict) -> dict:
    """What a row of jobs or job_letters holds. One that is damaged counts as empty, so that the rest still opens."""
    try:
        got = json.loads(row["data"] or "{}")
        if isinstance(got, dict):
            return got
    except ValueError:
        pass
    log.error("row %s of the notices is damaged", row["id"])
    return {}


def load(st: Store, **where) -> list[dict]:
    return [{**r, "data": data_of(r)} for r in st.rows("jobs", **where)]


def by_filing(st: Store) -> dict[tuple[int, str], int]:
    return {(c, k): i for i, c, k in st.db.execute("SELECT id, client_id, filing_key FROM jobs ORDER BY id DESC") if k}


def tag(owner: dict[tuple[int, str], int], *lists):
    """Adds jobId to filings on their way to the page. owner: by_filing()."""
    for filings in lists:
        for f in filings:
            f["jobId"] = owner.get((f["clientId"], f["key"]))


def log_row(client_id: int, job_id, text: str) -> tuple:
    return "job_log", {"id": None}, {"client_id": client_id, "job_id": job_id, "text": text, "created": datetime.now().isoformat(timespec="seconds")}


def data_row(job: dict, data: dict, **more) -> tuple:
    return "jobs", {"id": job["id"]}, {"data": json.dumps(data, ensure_ascii=False), **more}


def hearing_gone(st: Store, job: dict) -> list[tuple]:
    """The rows that take a hearing off the calendar."""
    key = (job["data"].get("hearing") or {}).get("key") or ""
    rid = key.partition(":")[2]
    if not rid.isdigit() or not st.rows("client_manual", id=int(rid)):
        return []
    return [("client_manual", {"id": int(rid)}, None),
            *(("filings_state", {"client_id": job["client_id"], "filing_key": key}, None) for _ in st.rows("filings_state", client_id=job["client_id"], filing_key=key))]


def gone(st: Store, job_id: int) -> list[tuple]:
    """The rows that take a job away, and its hearing off the calendar. Its files stay."""
    return [*(x for j in load(st, id=job_id) for x in hearing_gone(st, j)), *((t, {"id": r["id"]}, None) for t in ("job_papers", "job_letters", "job_log") for r in st.rows(t, job_id=job_id)), ("jobs", {"id": job_id}, None)]


def gone_with(st: Store, client_id: int, prefix: str) -> list[tuple]:
    """The same for the job of an event or a date that is being removed."""
    return [x for j in st.rows("jobs", client_id=client_id) if j["filing_key"] == prefix or j["filing_key"].startswith(prefix + "|") for x in gone(st, j["id"])]


def filing_of(eng: Engine, job: dict) -> dict | None:
    """None when the date was removed by a 1.0 that doesn't know jobs."""
    try:
        return eng.one(job["client_id"], job["filing_key"]) if job["filing_key"] else None
    except Problem:
        return None


def state_of(job: dict, filing: dict | None) -> str:
    if not filing:
        return job["state"]
    if filing["state"] == FILED:
        return "closed" if job["state"] == "closed" else "replied"
    return "open" if filing["state"] == OPEN else "closed"


def _stop(s: str | None) -> str:
    """What the user gave as a reason, as a sentence after another."""
    return f" {s}" if s and s[-1] in ".!?" else f" {s}." if s else ""


_SAID = {"open": "Opened again.", "replied": "Marked replied.", "closed": "Closed."}


def follow(st: Store, eng: Engine, rows: list[tuple], state: str = "", why: str = "") -> list[tuple]:
    """The rows that keep jobs in step with a change to their filings, for the same transaction. state: what the user
    chose on the job itself, where the filing alone doesn't say it."""
    owner, out = by_filing(st), []
    for table, key, new in rows:
        job_id = owner.get((key.get("client_id"), key.get("filing_key"))) if table == "filings_state" and new else None
        if not job_id:
            continue
        job = load(st, id=job_id)[0]
        f = filing_of(eng, job)
        if not f:
            continue
        was = state_of(job, f)
        now = state or ("open" if new["state"] == OPEN else "closed" if new["state"] == NA or was == "closed" and f["state"] == FILED else "replied")
        if job["state"] != now:
            out.append(("jobs", {"id": job_id}, {"state": now}))
        if was != now:
            out.append(log_row(job["client_id"], job_id, _SAID[now]))
        due = new.get("due_override") or f["origDue"]
        if due != f["due"]:
            data = {k: v for k, v in job["data"].items() if k not in ("moreTime", "timeAsked")}
            if due > f["due"]:
                data["moreTime"] = {"was": f["due"], "to": due, "reason": why}
            if data != job["data"]:
                out.append(data_row(job, data))
            out.append(log_row(job["client_id"], job_id, f"Reply date moved to {nice(date.fromisoformat(due))}.{_stop(why)}"))
    return out


def follow_event(st: Store, eng: Engine, old: dict, new: dict) -> list[tuple]:
    """The same when the event itself is corrected: its reference and date, and which reply it calls for."""
    out, cid, rid = [], old["client_id"], old["id"]
    for j in load(st, client_id=cid):
        if not j["filing_key"].startswith(f"event:{rid}|"):
            continue
        data, more = dict(j["data"]), {}
        ref = (json.loads(new["extra"] or "{}")).get("ref") or ""
        if ref != ((json.loads(old["extra"] or "{}")).get("ref") or ""):
            data["ref"] = ref
        if new["date"] != old["date"] and not counted_from(eng, new):
            data.pop("moreTime", None)
        elif new["date"] != old["date"]:
            data["dated"] = new["date"]
            data.pop("moreTime", None)
        keys = [f["key"] for f in eng.event_filings(eng.clients[cid], {**new, "id": rid}, preview=True)]
        f = filing_of(eng, j)
        if keys and j["filing_key"] not in keys and (not f or f["state"] != FILED):   # a filed one stays on record as it was
            more["filing_key"] = keys[0]
            state = eng.states[cid].get(j["filing_key"])
            if state:   # closed, or with a reply date of its own: so is the one that takes its place
                own = {"due_override": "", "moved_by": ""} if new["date"] != old["date"] else {}
                out += [("filings_state", {"client_id": cid, "filing_key": keys[0]}, {**{k: v for k, v in state.items() if k not in ("client_id", "filing_key", "updated")}, "snap": "", "steps": "", **own}),
                        ("filings_state", {"client_id": cid, "filing_key": j["filing_key"]}, None)]
        if data != j["data"] or more:
            out.append(data_row(j, data, **more))
    return out


def counted_from(eng: Engine, row: dict) -> bool:
    """True for an event whose date is that of the notice, from which the reply date is counted; for the others the date
    entered is the reply date itself."""
    e = eng.book.events.get(row["event_id"]) or json.loads(row.get("snap") or "null") or {}
    return not e.get("date_is")


# ---------------------------------------------------------------- as the page sees it

def _s(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


class Desk:
    """One look at the jobs; make a new one after a change. eng: an Engine for the same clients."""

    def __init__(self, st: Store, eng: Engine, client_id: int | None = None):
        only = {} if client_id is None else {"client_id": client_id}
        self.eng = eng
        self.jobs = {j["id"]: j for j in load(st, **only) if j["client_id"] in eng.clients}   # 1.0 leaves the jobs of a client it deletes
        self.papers: dict[int, list[dict]] = defaultdict(list)
        for p in st.rows("job_papers", **only):
            self.papers[p["job_id"]].append(p)
        self.touched: dict[int, str] = {}
        for t in ("job_papers", "job_letters", "job_log"):
            for i, when in st.db.execute(f"SELECT job_id, MAX(updated) FROM {t} GROUP BY job_id"):
                self.touched[i] = max(self.touched.get(i, ""), when or "")

    def job(self, job_id) -> dict:
        j = self.jobs.get(job_id) if isinstance(job_id, int) and not isinstance(job_id, bool) else None
        if not j:
            raise Problem("That notice is no longer in the app.")
        return j

    def shape(self, j: dict) -> dict:
        d, kind, f = j["data"], kind_of(j["kind"]), filing_of(self.eng, j)
        state, steps = state_of(j, f), steps_of(kind)
        names = [s[0] for s in steps]
        step = reached(j["step"] if j["step"] in names else "reply" if j["step"] == "figures" else "read", d, self.papers[j["id"]], names)
        papers = [p for p in self.papers[j["id"]] if p["source"] != "notice" and p["state"] != "na"]
        want = sum(p["state"] == "want" for p in papers)
        asks, hearing = self._asks(d, papers), self._hearing(j, d)
        points = d.get("points") or []
        unsaid = sum(not p.get("answer") for p in points)
        more, due = d.get("moreTime") or {}, f["due"] if f else ""
        note = ""
        if more and more.get("to") == due:
            note = f"Was {nice(date.fromisoformat(more['was']))}.{_stop(more.get('reason'))}"
        event = re.match(r"event:(\d+)\|", j["filing_key"])
        d = d if d.get("title") else {**d, "title": kind["short"]}   # a damaged one can still be opened and deleted
        out = {"id": j["id"], "clientId": j["client_id"], "clientName": self.eng.clients[j["client_id"]]["name"], "kind": j["kind"], "kindName": kind["name"],
               "area": kind["area"], **{k: d.get(k) or "" for k in ("title", "ref", "dated", "period", "to", "asked", "handler")}, "due": due, "dueNote": note,
               "state": state, "step": step, "steps": [{"key": k, "name": n, "done": state != "open" or names.index(k) < names.index(step)} for k, n in steps],
               "filingKey": j["filing_key"] if f else "", "eventId": int(event[1]) if event and f else None,
               "ack": f["ack"] if f and f["state"] == FILED else "" if f else d.get("ack") or "",
               "sentOn": f["filedOn"] if f and f["state"] == FILED else "" if f else d.get("sent_on") or "",
               "updated": max(j["updated"] or "", self.touched.get(j["id"], "")), "created": j["created"] or "",
               "missingPapers": want, "papersIn": len(papers) - want, "papersWanted": len(papers), "pointsLeft": unsaid, "pointCount": len(points),
               "asks": asks, "hearing": hearing, "review": d.get("review"), "dueWas": more["was"] if note else "",
               "timeAsked": d.get("timeAsked") if state == "open" else None}
        out["next"] = self._next(out, d)
        out["turn"] = self._turn(out)
        for s in out["steps"]:   # what is still open in a step, whether or not it has been passed
            s["open"], s["say"] = self._open_in(s["key"], out)
        return out

    @staticmethod
    def _asks(d: dict, papers: list[dict]) -> dict | None:
        """What the client was asked for and has not sent: {n, on (first asked), by, late}."""
        got = [a for p in papers if p["state"] == "want" and (a := (d.get("asked_for") or {}).get(str(p["id"])))]
        if not got:
            return None
        by = min((a["by"] for a in got if a.get("by")), default="")
        return {"n": len(got), "on": min(a.get("first") or a["on"] for a in got), "last": max(a["on"] for a in got), "by": by, "late": bool(by) and by < date.today().isoformat()}

    def _hearing(self, j: dict, d: dict) -> dict | None:
        """The hearing as the calendar has it now: it can be moved or deleted there."""
        h = d.get("hearing")
        if not h:
            return None
        try:
            f = self.eng.one(j["client_id"], h.get("key") or "")
        except Problem:
            return None
        return {"on": f["due"], "time": h.get("time") or "", "key": f["key"], "done": f["state"] != OPEN}

    @staticmethod
    def _open_in(key: str, o: dict) -> tuple[int, str]:
        if o["state"] != "open":
            return 0, ""
        if key == "read" and not o["pointCount"]:
            return 1, "No points yet"
        if key == "papers" and o["missingPapers"]:
            return o["missingPapers"], f"{o['missingPapers']} missing"
        if key == "reply" and o["pointsLeft"]:
            return o["pointsLeft"], f"{o['pointsLeft']} to answer"
        return 0, ""

    @staticmethod
    def _turn(o: dict) -> dict:
        """Who has to do something now, and what: {who: office | client | reader | "", name, text, since, late}."""
        def say(who: str, text: str, name: str = "", since: str = "", late: bool = False) -> dict:
            return {"who": who, "name": name, "text": text, "since": since, "late": late}
        if o["state"] != "open":
            return say("", o["next"])
        r, asks = o["review"] or {}, o["asks"]
        if not o["due"]:
            return say("office", "Enter the reply date.")
        if r.get("state") == "asked":
            return say("reader", "Read the reply.", r.get("to") or "", r.get("asked") or "")
        if r.get("state") == "back":
            return say("office", f"Look at {r.get('to') or 'the reader'}'s remarks.", since=r.get("on") or "")
        if o["step"] in ("papers", "figures", "reply") and asks and asks["late"]:
            return say("office", f"Remind the client about {_s(asks['n'], 'paper')}.", since=asks["on"], late=True)
        if o["step"] == "papers" and asks and asks["n"] == o["missingPapers"]:
            return say("client", f"{_s(asks['n'], 'paper')}.", since=asks["on"])
        if o["step"] == "papers" and asks and asks["n"] < o["missingPapers"]:   # the rest is with the client already
            return say("office", f"Collect {_s(o['missingPapers'] - asks['n'], 'paper')}.")
        if o["step"] == "reply" and o["pointCount"] > 1 and 0 < o["pointsLeft"] < o["pointCount"]:
            return say("office", f"Answer {_s(o['pointsLeft'], 'point')}.")
        return say("office", o["next"])

    @staticmethod
    def _next(o: dict, d: dict) -> str:
        if o["state"] == "closed":
            return "Closed."
        if o["state"] == "replied":
            return f"Reply sent on {nice(date.fromisoformat(o['sentOn']))}." if o["sentOn"] else "Reply sent."
        if not o["due"]:
            return "Enter the reply date."
        left = sum(not p.get("answer") for p in d.get("points") or [])
        return {"read": "Read the notice.", "papers": f"Collect {_s(o['missingPapers'], 'paper')}." if o["missingPapers"] else "Check the papers.",
                "figures": "Work out the figures.", "reply": f"Answer {_s(left, 'point')}." if left else "Finish the reply.",
                "check": "Read the reply through.", "send": "Send the reply."}[o["step"]]

    def all(self, client_id: int | None = None) -> list[dict]:
        """Open ones first, by due date; then the rest, the newest first."""
        every = [self.shape(j) for j in self.jobs.values() if client_id in (None, j["client_id"])]
        first = sorted((o for o in every if o["state"] == "open"), key=lambda o: (o["due"] or "0", o["clientName"].casefold(), o["id"]))
        return first + sorted((o for o in every if o["state"] != "open"), key=lambda o: (o["sentOn"] or o["updated"][:10], o["id"]), reverse=True)


def checks(job: dict, papers: list[dict], letter: dict, today: date | None = None) -> list[dict]:
    """What to look at before the reply goes out. job: the page's shape with points. letter: {blanks: number of them, stale:
    edited paragraphs whose figures changed, differs: amounts typed over, saved: "no" | "old" | "yes", read: whether a person has read it as it is now}."""
    points, today = job.get("points") or [], today or date.today()
    open_points = sum(not p.get("answer") for p in points)
    want = [p for p in papers if p["state"] == "want"]
    lost = [p for p in papers if p.get("status") in ("missing", "changed") and p.get("enclose")]
    late, due = bool(job["due"]) and job["due"] < today.isoformat() and job["state"] == "open", d_or_none(job["due"])
    done = [p for p in papers if p["source"] != "notice" and p["state"] == "in"]

    def row(key: str, ok: bool, text: str, sub: str = "", go: str | None = None, person: bool = False) -> dict:
        return {"key": key, "ok": ok, "text": text, "sub": sub, "go": go, "person": person}
    out = [
        row("points", bool(points) and not open_points, "Every point is answered",
            f"{_s(open_points, 'point')} still to answer." if open_points else "" if points else "Set down what the notice asks first.", "reply"),
        row("blanks", not letter["blanks"], "Nothing is blank in the reply", f"{_s(letter['blanks'], 'blank')} still to fill in." if letter["blanks"] else "", "reply"),
        row("stale", not letter["stale"] and not letter.get("differs"), "The text matches the figures",
            f"{_s(letter['stale'], 'paragraph')} you edited {'was' if letter['stale'] == 1 else 'were'} written for other figures or details." if letter["stale"]
            else f"{_s(letter['differs'], 'amount')} in the reply {'is' if letter['differs'] == 1 else 'are'} not the one from the working." if letter.get("differs") else "", "reply"),
        row("papers", not want and not lost, "The papers are in",
            f"{_s(len(want), 'paper')} still awaited." if want else f"{lost[0]['name']} is {'missing from its folder' if lost[0]['status'] == 'missing' else 'not the file you added any more'}." if lost
            else f"{_s(len(done), 'paper')} collected." if done else "", "papers"),
        row("due", bool(due) and not late, "The reply date has not passed" if due else "There is a reply date",
            "" if not due else f"It was {nice(due)}. If more time was given, enter the new date." if late else f"Due {nice(due)}." + (f" {job['dueNote']}" if job.get("dueNote") else ""), "send"),
        row("saved", letter["saved"] == "yes", "The reply is saved as a file",
            {"no": "Save it as Word or PDF.", "old": "It was changed after it was last saved. Save it again.", "yes": ""}[letter["saved"]], "reply"),
        row("read", letter["read"], "A person has read the whole reply", "Read it once from start to end, then tick this.", None, True),
    ]
    return out
