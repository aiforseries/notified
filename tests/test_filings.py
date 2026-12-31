"""Tests for due dates, who a rule applies to, events, and what is recorded about a filing.
Run: python tests/test_filings.py  (no network, no window)"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

from notified import clientapi, compliance, filings, webapp  # noqa: E402
from notified.compliance import Who, add_months, agm_last_day, applies, event_due, fy_name, fy_year, load, occurrence, occurrences, parse_fy  # noqa: E402
from notified.filings import Engine, agm_year, extension_matches, form_codes, period_named  # noqa: E402
from notified.runner import Settings  # noqa: E402
from notified.store import Store  # noqa: E402

T = date.today()
D = date.fromisoformat
TEXT = {"regulator": "Test regulator", "who": "Everyone it applies to.", "steps": ["One", "Two"], "keep_ready": ["Papers"],
        "portal": "https://example.org/portal", "law": "Section 1", "source": "https://example.org/law", "confidence": "sure", "note": ""}


def rule(id_: str, due: dict, cond: dict | None = None, area: str = "GST", form: str = "", **more) -> dict:
    return {"id": id_, "name": f"Return {id_}", "form": form or id_.upper(), "area": area, "applies": cond or {}, "due": due, **TEXT, **more}


def form(id_: str, days=None, months=None, **more) -> dict:
    return {"id": id_, "name": f"Form {id_}", "form": id_.upper(), "days": days, "months": months, **TEXT, **more}


FAR = {"every": "month", "day": 20, "after_months": 1}
RULES = [
    rule("g3b", FAR, {"facts": {"gst": True}, "scheme": "monthly"}, maybe=["gst", "gst_scheme"]),
    rule("q3b", {"every": "quarter", "dates": {"Q1": "07-22", "Q2": "10-22", "Q3": "01-22", "Q4": "04-22"}}, {"facts": {"gst": True}, "scheme": "qrmp"}),
    rule("tds", {"every": "month", "day": 7, "after_months": 1, "month_days": {"3": "04-30"}}, {"facts": {"tds": True}}, "TDS", confidence="check"),
    rule("aoc4", {"after": "agm", "days": 30}, {"types": ["private", "public", "listed"]}, "MCA", "AOC-4"),
    rule("agm", {"after": "agm", "days": 0}, {"types": ["private", "public", "listed"]}, "MCA", "AGM"),
    rule("aoc4_old", {"every": "year", "date": "01-31", "until": "2026-03-31"}, {"types": ["private", "opc"]}, "MCA", "AOC-4"),
    rule("llp8", {"every": "year", "date": "10-30"}, {"types": ["llp"]}, "MCA", "Form 8"),
    rule("gstr9", {"every": "year", "date": "12-31"}, {"facts": {"gst": True}}, form="GSTR-9 / GSTR-9C"),
]
EVENTS = [
    {"id": "director", "name": "Director appointed", "ask": "When did it take effect?", "who": "", "applies": {"types": ["private", "public", "listed", "opc"]},
     "extra": [{"key": "kmp", "label": "Is it also a KMP?", "type": "yesno"}],
     "forms": [form("dir12", 30), form("mr1", 60, when={"kmp": True}), form("two", None, 2)]},
    {"id": "agm_held", "name": "AGM held", "ask": "When?", "who": "", "applies": {"types": ["private", "public", "listed"]}, "extra": [], "forms": [form("mgt15", 30)]},
]


def book_of(rules=RULES, events=EVENTS, checked="2026-12-30"):
    p = Path(tempfile.mkdtemp()) / "rules_test.json"
    p.write_text(json.dumps({"checked": checked, "rules": rules, "events": events}), encoding="utf-8")
    return load([p])


BOOK = book_of()


def make_api():
    s = Settings()
    s.output_dir = tempfile.mkdtemp()
    s.save()
    clientapi.book = lambda: BOOK
    return webapp.Api()


def ok(res: dict) -> dict:
    assert res["ok"] is True, res
    return res


def bad(res: dict, words: str = "") -> str:
    assert res["ok"] is False and res["error"].strip().endswith(".") and words.lower() in res["error"].lower(), res
    return res["error"]


def client(api, name="Alpha Tools Pvt Ltd", type_="private", *, since: str | None = None, **facts) -> int:
    more = {k: facts.pop(k) for k in ("gst_scheme", "incorporated") if k in facts}
    cid = ok(api.save_client({"name": name, "type": type_, "facts": facts, **more}))["client"]["id"]
    if since:   # as if it had been entered in the app then
        st = api._data()
        st.db.execute("UPDATE clients SET created=? WHERE id=?", (since + "T10:00:00", cid))
        st.db.commit()
        st.close()
    return cid


def due(d: dict, period: str, who: Who = Who()) -> str | None:
    o = occurrence(d, period, who)
    return o and o.due.isoformat()


# ---------------------------------------------------------------- the calendar

def test_financial_years():
    assert [fy_year(D(x)) for x in ("2026-03-31", "2026-04-01", "2026-12-31", "2027-01-01")] == [2025, 2026, 2026, 2026]
    assert fy_name(2026) == "2026-27" and fy_name(2099) == "2099-00"
    assert parse_fy("2026-27") == 2026 and parse_fy("2099-00") == 2099
    for x in ("2026-28", "2026-12", "2026", "FY 2026-27", "", None):
        assert parse_fy(x) is None, x


def test_monthly():
    assert due(FAR, "2026-11") == "2026-12-20" and due(FAR, "2026-12") == "2027-01-20" and due(FAR, "2027-03") == "2027-04-20"
    last = {"every": "month", "day": "last", "after_months": 1}
    assert [due(last, p) for p in ("2026-12", "2027-01", "2028-01", "2027-03")] == ["2027-01-31", "2027-02-28", "2028-02-29", "2027-04-30"]
    assert [due({**last, "day": 31}, p) for p in ("2026-12", "2027-01", "2028-01", "2027-03")] == ["2027-01-31", "2027-02-28", "2028-02-29", "2027-04-30"]
    assert due({**FAR, "after_months": 0}, "2026-12") == "2026-12-20" and due({**FAR, "after_months": 14}, "2026-12") == "2028-02-20"
    march = {**FAR, "day": 7, "month_days": {"3": "04-30"}}
    assert [due(march, p) for p in ("2027-02", "2027-03", "2027-04")] == ["2027-03-07", "2027-04-30", "2027-05-07"]
    assert due({**FAR, "month_days": {"12": "01-05"}}, "2026-12") == "2027-01-05"
    assert occurrence(FAR, "2026-12").label == "December 2026"
    for p in ("2026-13", "2026-00", "2026-27", "2026-27-Q1", "", "26-12"):
        assert occurrence(FAR, p) is None, p


def test_quarters_halves_years():
    q = {"every": "quarter", "dates": {"Q1": "07-31", "Q2": "10-31", "Q3": "01-31", "Q4": "05-31"}}
    assert [due(q, f"2026-27-Q{n}") for n in range(1, 5)] == ["2026-07-31", "2026-10-31", "2027-01-31", "2027-05-31"]
    assert occurrence(q, "2026-27-Q3").label == "October to December 2026" and occurrence(q, "2026-27-Q4").end == D("2027-03-31")
    assert due({"every": "quarter", "dates": {"Q1": "07-31"}}, "2026-27-Q2") is None
    h = {"every": "half", "dates": {"H1": "10-31", "H2": "04-30"}}
    assert [due(h, f"2026-27-{x}") for x in ("H1", "H2")] == ["2026-10-31", "2027-04-30"]
    assert occurrence(h, "2026-27-H2").label == "October 2026 to March 2027"
    y = {"every": "year", "date": "10-30"}
    assert due(y, "2025-26") == "2026-10-30" and due({**y, "date": "12-31"}, "2025-26") == "2026-12-31"
    assert due({**y, "date": "03-31"}, "2025-26") == "2027-03-31"   # "first such date after" the year's own last day
    assert due({**y, "date": "04-01"}, "2025-26") == "2026-04-01" and due({**y, "years_after": 1}, "2025-26") == "2027-10-30"
    assert due({**y, "date": "02-29"}, "2025-26") == "2027-02-28" and due({**y, "date": "02-29"}, "2026-27") == "2028-02-29"


def test_counted_from_january():
    y = {"every": "year", "date": "12-31"}
    assert occurrence(y, "2025-26").label == "FY 2025-26" and occurrence({**y, "calendar_year": True}, "2025-26").label == "2026"


def test_instalments():
    d = {"every": "instalments", "dates": ["06-15", "09-15", "12-15", "03-15"]}
    assert [due(d, f"2026-27-I{n}") for n in range(1, 5)] == ["2026-06-15", "2026-09-15", "2026-12-15", "2027-03-15"]
    assert due(d, "2026-27-I5") is None and due(d, "2026-27-I0") is None
    assert due(d, "2026-27-I1", Who("private", D("2026-08-01"))) is None and due(d, "2026-27-I2", Who("private", D("2026-08-01")))


def test_from_until():
    y = {"every": "year", "date": "09-30"}
    old, new = {**y, "until": "2026-03-31"}, {**y, "from": "2027-03-31"}
    assert due(old, "2025-26") and due(old, "2026-27") is None and due(new, "2025-26") is None and due(new, "2026-27")
    q = {"every": "quarter", "dates": {"Q4": "05-31", "Q1": "07-31"}, "from": "2026-06-30"}
    assert due(q, "2025-26-Q4") is None and due(q, "2026-27-Q1") == "2026-07-31"


def test_window_finds_what_single_periods_give():
    """No period is lost or doubled at any edge: every day of three years belongs to the window that asks for it."""
    kinds = [r["due"] for r in RULES if "until" not in r["due"]] + [{"every": "half", "dates": {"H1": "10-31", "H2": "04-30"}}, {"every": "month", "day": "last", "after_months": 13},
             {"every": "year", "date": "12-31", "years_after": 1}, {"every": "instalments", "dates": ["06-15", "09-15", "12-15", "03-15"]}]
    lo, hi = D("2026-01-01"), D("2028-12-31")
    for d in kinds:
        whole = [(o.period, o.due) for o in occurrences(d, lo, hi)]
        assert len(whole) == len(set(whole)) and whole, d
        days, day = [], lo
        while day <= hi:
            days += [(o.period, o.due) for o in occurrences(d, day, day)]
            day += timedelta(days=1)
        assert sorted(days) == sorted(whole), d
        n = {"month": 36, "quarter": 12, "half": 6, "year": 3, "instalments": 12}.get(compliance.kind_of(d), 3)
        assert len(whole) == n, (d, len(whole))
    assert [o.period for o in occurrences(FAR, D("2027-01-20"), D("2027-01-20"))] == ["2026-12"]
    assert occurrences(FAR, D("2027-01-21"), D("2027-02-19")) == []


def test_agm():
    d = {"after": "agm", "days": 30}
    o = occurrence(d, "2025-26", Who("private"))
    assert (o.due, o.estimated) == (D("2026-10-30"), True) and "30 September 2026" in o.note
    o = occurrence(d, "2025-26", Who("private", None, {2025: D("2026-09-05")}))
    assert (o.due, o.estimated, o.note) == (D("2026-10-05"), False, "")
    # the first AGM may be held up to nine months after the year; a company formed from January on has no books in March
    born = Who("private", D("2025-06-10"))
    assert due(d, "2025-26", born) == "2027-01-30" and due(d, "2024-25", born) is None and due(d, "2026-27", born) == "2027-10-30"
    late = Who("private", D("2026-02-10"))
    assert due(d, "2025-26", late) is None and due(d, "2026-27", late) == "2028-01-30"
    # not more than 15 months between two AGMs
    assert agm_last_day(2025, None, "private", D("2025-05-15")) == D("2026-08-15") and agm_last_day(2025, None, "private", D("2025-09-30")) == D("2026-09-30")
    planned = occurrence(d, fy_name(fy_year(T) - 1), Who("private", None, {fy_year(T) - 1: T + timedelta(days=9)}))
    assert planned.estimated and planned.due == T + timedelta(days=39) and "planned" in planned.note


def test_days_after_an_event():
    f = {"days": 30}
    assert event_due(f, D("2027-01-01")) == D("2027-01-31") and event_due(f, D("2026-12-05")) == D("2027-01-04")
    assert event_due(f, D("2028-01-31")) == D("2028-03-01") and event_due(f, D("2027-01-31")) == D("2027-03-02")
    assert event_due({"days": 0}, D("2026-12-30")) == D("2026-12-30") and event_due({"days": 15}, D("2026-12-31")) == D("2027-01-15")
    m = {"months": 2, "days": None}
    assert event_due(m, D("2026-12-31")) == D("2027-02-28") and event_due(m, D("2027-12-31")) == D("2028-02-29")
    assert add_months(D("2026-11-30"), 3) == D("2027-02-28") and add_months(D("2026-12-15"), 1) == D("2027-01-15")


# ---------------------------------------------------------------- who it applies to

def test_applies():
    def ask(r, type_="private", scheme="", **facts):
        yes, q, why = applies(r, {"type": type_, "facts": facts, "gst_scheme": scheme})
        return yes, q
    g = RULES[0]
    assert ask(g, gst=True, scheme="monthly") == (True, []) and ask(g, gst=True, scheme="qrmp") == (False, [])
    assert ask(g, gst=False) == (False, []) and ask(g) == (None, ["gst"]) and ask(g, gst=True) == (None, ["gst_scheme"])
    small = rule("s", FAR, {"facts": {"small_company": False}})
    assert ask(small) == (None, ["small_company"]) and ask(small, "listed") == (True, []) and ask(small, small_company=True) == (False, [])
    assert ask(rule("n", FAR, {"not_types": ["trust"]}), "trust") == (False, []) and ask(rule("n", FAR, {"not_types": ["trust"]}))[0] is True
    assert ask(rule("m", FAR, maybe=["pf"])) == (None, ["pf"]) and ask(rule("m", FAR, maybe=["pf"]), pf=False) == (True, [])
    assert applies(g, {"type": "llp", "facts": {"gst": True}, "gst_scheme": "monthly"})[2] == ["Registered for GST", "Files GST returns monthly"]


def test_broken_rules_are_left_out():
    good = rule("fine", FAR)
    broken = [rule("fine", FAR), rule("a|b", FAR), rule("x1", {"every": "week"}), rule("x2", {"every": "month", "day": 32}), rule("x3", {"every": "year", "date": "02-30"}),
              rule("x4", FAR, {"types": ["ltd"]}), rule("x5", FAR, {"facts": {"gst": "yes"}}), rule("x6", FAR, source="http://example.org"), rule("x7", {"after": "agm"}),
              rule("x8", {"every": "quarter", "dates": {}}), rule("x9", {**FAR, "from": "2026-13-01"}), rule("y1", FAR, confidence="maybe"), "text", {}]
    b = book_of([good, *broken], [{**EVENTS[0], "forms": [form("f")]}, {**EVENTS[0], "id": "e2", "forms": [form("f", 1, when={"nope": True})]}])
    assert list(b.rules) == ["fine"] and not b.events and len(b.problems) >= len(broken) + 2, b.problems
    assert b.rules["fine"]["checked"] == "2026-12-30"
    p = Path(tempfile.mkdtemp()) / "rules_bad.json"
    p.write_text("{", encoding="utf-8")
    assert load([p]).problems and load([]).problems


def test_shipped_rules():
    """Whatever rule files are in the repository: complete, unique ids, https links, and dates that can be worked out."""
    folder = Path(compliance.__file__).parent
    files = sorted(folder.glob("rules_*.json"))
    if not files:
        print("    (no rule files yet)")
        return
    b = load(files)
    assert not b.problems, b.problems
    n_rules = n_events = 0
    for p in files:
        d = json.loads(p.read_text(encoding="utf-8"))
        assert D(d["checked"]) <= T, p.name
        n_rules, n_events = n_rules + len(d["rules"]), n_events + len(d["events"])
    assert (len(b.rules), len(b.events)) == (n_rules, n_events)
    for r in b.rules.values():
        assert r["steps"] and isinstance(r.get("keep_ready"), list) and r.get("law"), r["id"]
        got = occurrences(r["due"], D("2026-04-01"), D("2029-03-31"), Who("private"))
        assert got, f"{r['id']} is never due"
        assert all(o.due > o.end or compliance.kind_of(r["due"]) == "instalments" or r["due"].get("after_months") == 0 for o in got), r["id"]
    for e in b.events.values():
        for f in e["forms"]:
            assert event_due(f, T) < T if f.get("before") else event_due(f, T) >= T, (e["id"], f["id"])


# ---------------------------------------------------------------- what is recorded

def test_first_client_needs_no_fetch():
    api = make_api()
    assert not (api._out() / "history.db").exists()
    h = ok(api.home())
    assert h["firstRun"] is True and h["counts"]["clients"] == 0 and api.bootstrap()["lastRun"] is None
    cid = client(api, gst="yes", gst_scheme="monthly")
    h = ok(api.home())
    assert h["firstRun"] is False and len(h["strip"]) == 23 and h["next"] and h["next"][0]["clientId"] == cid
    assert api.bootstrap()["lastRun"] is None and api.results()["hasHistory"] is False
    ok(api.delete_client(cid))
    assert ok(api.home())["firstRun"] is False
    other = make_api()
    ok(other.skip_welcome())
    assert ok(other.home())["firstRun"] is False


def test_unknown_facts_are_asked_not_dropped():
    api = make_api()
    cid = client(api)
    f = ok(api.client(cid))["filings"]
    g = [x for x in f if x["ruleId"] == "g3b"]
    assert g and all(x["maybe"] == ["gst"] and x["why"] == "Check if this applies" and x["questions"] for x in g)
    assert not ok(api.clients())["clients"][0]["next"]["maybe"]  # only the AOC-4, which certainly applies
    ok(api.save_client({"id": cid, "facts": {"gst": "yes"}}))
    f = ok(api.client(cid))["filings"]
    assert {tuple(x["maybe"]) for x in f if x["ruleId"] in ("g3b", "q3b")} == {("gst_scheme",)}
    c = ok(api.client(cid))["client"]
    c = ok(api.save_client({**c, "facts": {**c["facts"], "gst_scheme": "yes"}}))["client"]   # as the page answers it
    assert c["gst_scheme"] == "qrmp"
    f = ok(api.client(cid))["filings"]
    assert "q3b" in {x["ruleId"] for x in f} and "g3b" not in {x["ruleId"] for x in f} and c["facts"]["gst"] == "yes"
    c = ok(api.save_client({**c, "gst_scheme": "monthly"}))["client"]   # the form sends the old answer along
    assert c["gst_scheme"] == "monthly" and c["facts"]["gst_scheme"] == "no"
    assert ok(api.save_client({"id": cid, "facts": {"gst": "no"}}))["client"]["gst_scheme"] == ""
    assert not [x for x in ok(api.client(cid))["filings"] if x["area"] == "GST"]


def test_overdue_starts_when_the_client_was_added():
    api = make_api()
    new, old = client(api, "New Co Pvt Ltd", tds="yes"), client(api, "Old Co Pvt Ltd", since=(T - timedelta(days=900)).isoformat(), tds="yes")
    since, until = (T - timedelta(days=75)).isoformat(), (T + timedelta(days=5)).isoformat()
    r = ok(api.filings(since, until))
    late = r["overdue"]
    assert {f["clientId"] for f in late} == {old} and late == sorted(late, key=lambda f: f["due"])
    assert min(f["due"] for f in late) >= (T - timedelta(days=183)).isoformat() and r["hiddenEarlier"] > 0
    assert not [f for f in r["filings"] if f["clientId"] == new and f["due"] < T.isoformat()]
    r = ok(api.filings(since, until, None, None, True, True))
    assert {f["clientId"] for f in r["overdue"]} == {old, new} and r["hiddenEarlier"] == 0
    assert ok(api.filings(since, until, new, "TDS", True, True))["overdue"] and not ok(api.filings(since, until, new, "SEBI", True, True))["overdue"]
    assert {c["name"]: bool(c["overdue"]) for c in ok(api.clients())["clients"]} == {"New Co Pvt Ltd": False, "Old Co Pvt Ltd": True}
    assert [f["clientId"] for f in ok(api.home())["overdue"]] == [old] * len(ok(api.home())["overdue"])
    # what somebody enters by hand is late even for a new client
    m = ok(api.add_manual(new, {"name": "Reply to notice", "due": (T - timedelta(days=3)).isoformat(), "note": "Sent by post"}))
    assert m["filing"]["manual"] and m["filing"]["note"] == "Sent by post" and m["filing"]["daysLeft"] == -3
    assert m["filing"]["key"] in [f["key"] for f in ok(api.home())["overdue"] if f["clientId"] == new]
    bad(api.filings(until, since), "after the end")
    bad(api.filings("2026-02-30", until), "full date")
    bad(api.filings(since, until, 999), "no longer in the app")


def future(api, cid: int, rule_id: str) -> dict:
    return next(f for f in ok(api.client(cid))["filings"] if f["ruleId"] == rule_id and f["daysLeft"] > 0)


def test_states_and_undo():
    api = make_api()
    cid = client(api, gst="yes", gst_scheme="monthly")
    f = future(api, cid, "g3b")
    bad(api.set_filing(cid, f["key"], {"state": "na"}), "why")
    bad(api.set_filing(cid, f["key"], {"state": "filed", "filedOn": (T + timedelta(days=1)).isoformat()}), "future")
    bad(api.set_filing(cid, f["key"], {"state": "late"}))
    bad(api.set_filing(cid, "g3b|2026-27", {"state": "filed"}), "no longer")
    bad(api.set_filing(cid, "llp8|2025-26", {"state": "filed"}), "no longer")
    r = ok(api.set_filing(cid, f["key"], {"state": "filed", "filedOn": T.isoformat(), "ack": " AA123 "}))
    assert (r["filing"]["state"], r["filing"]["ack"], r["filing"]["filedOn"], r["filing"]["due"]) == ("filed", "AA123", T.isoformat(), f["due"])
    assert f["key"] not in [x["key"] for x in ok(api.filings(T.isoformat(), D(f["due"]).isoformat(), cid, None, False))["filings"]]
    ok(api.undo(r["undo"]))
    assert future(api, cid, "g3b") == f
    bad(api.undo(r["undo"]), "no longer")
    # an undo that would overwrite a later change does nothing
    r = ok(api.set_filing(cid, f["key"], {"note": "one"}))
    ok(api.set_filing(cid, f["key"], {"note": "two", "stepsDone": [1, 0, 1]}))
    bad(api.undo(r["undo"]), "changed since")
    got = future(api, cid, "g3b")
    assert got["note"] == "two" and got["stepsDone"] == [0, 1] and got["state"] == "open"
    r = ok(api.set_filing(cid, f["key"], {"state": "na", "reason": "Cancelled registration"}))["filing"]
    assert r["state"] == "na" and r["reason"] and r["note"] == "two"
    r = ok(api.set_filing(cid, f["key"], {"state": "open"}))["filing"]
    assert (r["state"], r["reason"], r["note"]) == ("open", "", "two")


def test_many_at_once():
    api = make_api()
    a, b = client(api, "Alpha Pvt Ltd", tds="yes"), client(api, "Beta Pvt Ltd", tds="yes")
    key = future(api, a, "tds")["key"]
    items = [{"clientId": a, "key": key}, {"clientId": b, "key": key}, {"clientId": a, "key": key}]
    r = ok(api.set_filings(items, {"state": "filed", "filedOn": T.isoformat()}))
    assert r["changed"] == 2
    ok(api.set_filing(a, key, {"ack": "S1"}))   # the number is typed on the same sheet and must not block the undo
    ok(api.undo(r["undo"]))
    assert future(api, a, "tds")["state"] == future(api, b, "tds")["state"] == "open" and future(api, a, "tds")["ack"] == ""
    r = ok(api.set_filings(items, {"state": "filed"}))
    ok(api.set_filing(a, key, {"state": "open"}))
    bad(api.undo(r["undo"]), "changed since")
    assert future(api, b, "tds")["state"] == "filed"
    bad(api.set_filings([*items, {"clientId": b, "key": "llp8|2025-26"}], {"state": "open"}))   # all or nothing
    assert future(api, b, "tds")["state"] == "filed"


def test_moved_date():
    api = make_api()
    cid = client(api, tds="yes")
    f = future(api, cid, "tds")
    far = (D(f["due"]) + timedelta(days=200)).isoformat()
    g = ok(api.set_filing(cid, f["key"], {"due": far}))["filing"]
    assert (g["due"], g["origDue"], g["moved"]) == (far, f["due"], True)
    assert f["key"] in [x["key"] for x in ok(api.filings(far, far))["filings"]]       # found where it went
    assert f["key"] not in [x["key"] for x in ok(api.filings(f["due"], f["due"]))["filings"]]
    past = (T - timedelta(days=2)).isoformat()
    ok(api.set_filing(cid, f["key"], {"due": past}))
    assert f["key"] in [x["key"] for x in ok(api.filings(T.isoformat(), T.isoformat()))["overdue"]]
    g = ok(api.set_filing(cid, f["key"], {"due": ""}))["filing"]
    assert (g["due"], g["moved"]) == (f["due"], False)
    assert ok(api.set_filing(cid, f["key"], {"due": f["due"]}))["filing"]["moved"] is False
    bad(api.set_filing(cid, f["key"], {"due": "31/12/2026"}), "full date")


def test_filed_filing_outlives_its_reason():
    """Changing the client, the AGM or the rules never changes or hides what was filed."""
    global BOOK
    api = make_api()
    cid = client(api, tds="yes")
    f, a = future(api, cid, "tds"), None
    ok(api.set_filing(cid, f["key"], {"state": "filed", "ack": "77"}))
    ok(api.save_client({"id": cid, "facts": {"tds": "no"}}))
    got = [x for x in ok(api.client(cid))["filings"] if x["ruleId"] == "tds"]
    assert [(x["key"], x["ack"], x["due"]) for x in got] == [(f["key"], "77", f["due"])]
    fy = fy_name(fy_year(T) - 1)
    a = f"aoc4|{fy}"
    before = ok(api.set_filing(cid, a, {"state": "filed"}))["filing"]
    ok(api.set_agm(cid, fy, f"{fy_year(T)}-06-20"))
    eng = Engine(Store(api._out() / "history.db"), BOOK)
    assert eng.one(cid, a)["due"] == before["due"]
    keep = BOOK
    try:
        BOOK = book_of(RULES[:1], [])
        assert ok(api.set_filing(cid, a, {"note": "x"}))["filing"]["form"] == "AOC-4"
        assert f["key"] in [x["key"] for x in ok(api.client(cid))["filings"]]
    finally:
        BOOK = keep


def test_set_agm():
    api = make_api()
    cid, y = client(api), fy_year(T) - 1
    key, fy = f"aoc4|{fy_name(y)}", fy_name(y)
    get = lambda: Engine(Store(api._out() / "history.db"), BOOK).one(cid, key)  # noqa: E731
    f = get()
    assert f["estimated"] and f["due"] == f"{y + 1}-10-30" and f["fy"] == fy and "AGM" in f["ruleNote"]
    r = ok(api.set_agm(cid, f"FY {fy}", f"{y + 1}-08-10"))
    assert not get()["estimated"] and get()["due"] == f"{y + 1}-09-09"
    assert {"fy": fy, "date": f"{y + 1}-08-10"} in ok(api.client(cid))["agm"]
    ok(api.undo(r["undo"]))
    assert get()["estimated"]
    bad(api.set_agm(cid, fy, f"{y + 1}-03-31"), "after 31 March")
    bad(api.set_agm(cid, fy, f"{y + 11}-08-10"), "year")
    bad(api.set_agm(cid, "2025", "2026-08-10"), "financial year")


def test_the_agm_itself():
    """Marking the AGM as held, or recording its date, is one and the same thing."""
    api = make_api()
    y = fy_year(T) - 1
    cid, fy, key = client(api), fy_name(y), f"agm|{fy_name(y)}"
    one = lambda k=key: Engine(Store(api._out() / "history.db"), BOOK).one(cid, k)  # noqa: E731
    f = one()
    assert (f["due"], f["estimated"], f["state"]) == (f"{y + 1}-09-30", False, "open")   # the last day allowed is no estimate
    day = f"{y + 1}-04-02"
    r = ok(api.set_filing(cid, key, {"state": "filed", "filedOn": day}))
    assert ok(api.client(cid))["client"]["agm"] == {fy: day} and one(f"aoc4|{fy}")["due"] == f"{y + 1}-05-02"
    ok(api.set_filing(cid, key, {"state": "open"}))
    assert ok(api.client(cid))["client"]["agm"] == {} and one()["state"] == "open" and one(f"aoc4|{fy}")["estimated"]
    bad(api.undo(r["undo"]), "changed since")
    bad(api.set_filing(cid, key, {"state": "filed", "filedOn": f"{y + 1}-03-31"}), "after 31 March")
    other = client(api, "Beta Pvt Ltd")
    ok(api.set_agm(other, fy, day))
    eng = Engine(Store(api._out() / "history.db"), BOOK)
    assert (eng.one(other, key)["state"], eng.one(other, key)["filedOn"]) == ("filed", day)
    assert ok(api.set_filing(other, key, {"note": "Held online"}))["filing"]["filedOn"] == day
    # reopening after the date was entered takes the date back too
    assert ok(api.set_filing(other, key, {"state": "open"}))["filing"]["state"] == "open" and ok(api.client(other))["client"]["agm"] == {}


def test_first_accounts_of_a_new_company():
    api = make_api()
    keys = lambda c: {f["key"] for f in Engine(Store(api._out() / "history.db"), BOOK).window(D("2027-01-01"), D("2028-03-31"), {c}, "MCA")}  # noqa: E731
    young, older = client(api, "Young Pvt Ltd", incorporated="2026-02-10"), client(api, "Older Pvt Ltd", incorporated="2025-12-10")
    assert "aoc4_old|2025-26" in keys(older) and "aoc4_old|2025-26" not in keys(young)
    assert {"agm|2026-27", "aoc4|2026-27"} <= keys(young)


# ---------------------------------------------------------------- something happened

def test_event():
    api = make_api()
    cid = client(api)
    on = T - timedelta(days=5)
    p = ok(api.preview_event(cid, "director", on.isoformat(), {"kmp": False}))
    assert [(f["form"], f["due"]) for f in p["filings"]] == [("DIR12", (on + timedelta(days=30)).isoformat()), ("TWO", add_months(on, 2).isoformat())] and not p["already"]
    assert len(ok(api.preview_event(cid, "director", on.isoformat(), {"kmp": True}))["filings"]) == 3
    unsure = ok(api.preview_event(cid, "director", on.isoformat(), {}))["filings"]
    assert [f["maybe"] for f in unsure if f["form"] == "MR1"] == [["kmp"]]
    assert not ok(api.client(cid))["events"]   # a preview keeps nothing
    r = ok(api.add_event(cid, "director", on.isoformat(), {"kmp": True}))
    rid = r["eventRow"]["id"]
    assert all(f["key"].startswith(f"event:{rid}|") for f in r["filings"]) and "Director appointed on" in r["filings"][0]["why"]
    dir12, mr1 = f"event:{rid}|dir12", f"event:{rid}|mr1"
    ok(api.set_filing(cid, dir12, {"state": "filed", "ack": "SRN1"}))
    ok(api.set_filing(cid, mr1, {"due": (T + timedelta(days=90)).isoformat()}))
    bad(api.undo(r["undo"]), "changed since")   # it would take the filed form with it
    was = {f["key"]: f["due"] for f in r["filings"]}
    e = ok(api.edit_event(rid, (on - timedelta(days=10)).isoformat(), {"kmp": True}))
    now = {f["key"]: f for f in e["filings"]}
    assert now[dir12]["due"] == was[dir12] and now[dir12]["ack"] == "SRN1"               # filed: stays
    assert now[mr1]["due"] == (on + timedelta(days=50)).isoformat() and not now[mr1]["moved"]   # open: follows
    ok(api.undo(e["undo"]))
    assert ok(api.client(cid))["events"][0]["date"] == on.isoformat()
    assert Engine(Store(api._out() / "history.db"), BOOK).one(cid, mr1)["due"] == (T + timedelta(days=90)).isoformat()
    d = ok(api.delete_event(rid))
    assert d["filed"] == 1 and not ok(api.client(cid))["events"]
    ok(api.undo(d["undo"]))
    assert ok(api.client(cid))["events"][0]["id"] == rid and Engine(Store(api._out() / "history.db"), BOOK).one(cid, dir12)["ack"] == "SRN1"
    bad(api.edit_event(999, on.isoformat(), {}), "no longer")


def test_event_checks():
    api = make_api()
    llp, new = client(api, "Meera LLP", "llp"), client(api, "Young Pvt Ltd", incorporated=(T - timedelta(days=20)).isoformat())
    bad(api.preview_event(llp, "director", T.isoformat(), {}), "LLP")
    bad(api.add_event(new, "director", (T - timedelta(days=21)).isoformat(), {}), "formed")
    bad(api.add_event(new, "director", (T + timedelta(days=500)).isoformat(), {}), "year")
    bad(api.add_event(new, "nothing", T.isoformat(), {}), "what happened")
    bad(api.add_event(new, "director", "", {}), "date")
    r = ok(api.add_event(new, "director", T.isoformat(), {"kmp": False, "other": True}))
    assert r["eventRow"]["extra"] == {"kmp": False}
    ok(api.undo(r["undo"]))
    assert not ok(api.client(new))["events"]


def test_agm_event_gives_the_agm_date():
    assert agm_year(D("2026-09-28")) == "2025-26" and agm_year(D("2027-01-15")) == "2025-26" and agm_year(D("2026-04-01")) == "2025-26"
    api = make_api()
    cid = client(api)
    on = T - timedelta(days=3)
    r = ok(api.add_event(cid, "agm_held", on.isoformat(), {}))
    assert ok(api.client(cid))["client"]["agm"] == {agm_year(on): on.isoformat()}
    e = ok(api.edit_event(r["eventRow"]["id"], (on - timedelta(days=1)).isoformat()))
    assert ok(api.client(cid))["client"]["agm"][agm_year(on - timedelta(days=1))] == (on - timedelta(days=1)).isoformat()
    ok(api.undo(e["undo"]))
    ok(api.undo(r["undo"]))
    assert ok(api.client(cid))["client"]["agm"] == {}


# ---------------------------------------------------------------- extensions

def test_extension_reading():
    assert form_codes("due date for FORM GSTR-9C and AOC 4") == {"GSTR9C", "AOC4"} and "GSTR9" not in form_codes("GSTR-9C")
    assert form_codes("Statement in Form No. 24Q or Form 138") == {"24Q", "138"} and form_codes("Exposure draft of SA 600 for FY 2025-26") == set()
    assert period_named("for FY 2025-26") == (2025, None) and period_named("for AY 2026-27") == (2025, None) and period_named("for the tax year 2026-27") == (2026, None)
    assert period_named("for the month of December 2026") == (None, (2026, 12)) and period_named("Circular of 5 December 2026") == (None, None)
    assert form_codes("MSME Form 1") == {"MSME1"} == form_codes("Form MSME-1") and form_codes("LLP Form 8") == {"LLP8"} == form_codes("Form 8 (LLP)") != form_codes("Form 8")
    assert form_codes("AOC-4 and MGT-7/7A") == {"AOC4", "MGT7", "MGT7A"}

    def f(key, name, due_, **k):
        return {"key": key, "name": name, "form": name, "due": due_, "state": "open", "kind": "rule", **k}
    nine, old, three, nov = f("g9|2025-26", "GSTR-9 / GSTR-9C", "2026-12-31"), f("g9|2024-25", "GSTR-9 / GSTR-9C", "2025-12-31"), f("g3b|2026-12", "GSTR-3B", "2027-01-20"), f("g3b|2026-11", "GSTR-3B", "2026-12-20")
    every, jan = [nine, old, three, nov, {**nine, "state": "filed"}], D("2027-01-31")
    assert [x["key"] for x in extension_matches("Seeks to extend the due date for GSTR-9C for FY 2025-26 to 31 January 2027", jan, every)] == ["g9|2025-26"]
    assert [x["key"] for x in extension_matches("Due date for GSTR-3B for the month of December 2026 extended", jan, every)] == ["g3b|2026-12"]
    assert extension_matches("Due date for GSTR-3B extended", D("2026-12-20"), every) == [] and extension_matches("Due dates extended", jan, every) == []
    mca = [f("aoc4|2025-26", "AOC-4", "2026-12-31", area="MCA"), f("mgt7|2025-26", "MGT-7", "2026-12-31", area="MCA"), {**nine, "area": "GST"}]
    got = lambda t: [x["key"][:4] for x in extension_matches(t, jan, mca)]  # noqa: E731
    assert got("Relaxation of additional fees and extension of last date of filing of financial statements and annual returns") == ["aoc4", "mgt7"]
    assert got("Extension of due date of GST annual return") == ["g9|2"] and got("Extension of last date for comments") == []


def test_speed():
    """A practice with 300 clients: the Today screen and the calendar must not make anybody wait."""
    api = make_api()
    st = api._data()
    from notified import clients as cl
    st.write_rows([cl.change(cl.clean({"name": f"Client {n} Pvt Ltd", "type": "private", "gst_scheme": "monthly",
                                       "facts": {"gst": "yes", "tds": "yes"}})) for n in range(300)])
    st.close()
    for call in (api.home, api.clients, lambda: api.filings(T.isoformat(), (T + timedelta(days=41)).isoformat())):
        t = time.monotonic()
        ok(call())
        assert time.monotonic() - t < 8, call


# ---------------------------------------------------------------- the shipped rules, as a client meets them

def shipped_api():
    api = make_api()
    clientapi.book = compliance.book
    return api


def on_list(api, cid) -> dict[str, dict]:
    """{rule id: filing} for the year ahead."""
    return {f["ruleId"]: f for f in Engine(Store(api._out() / "history.db"), compliance.book()).window(T, T + timedelta(days=500), {cid}) if f["ruleId"]}


def test_a_board_meeting_that_is_planned():
    api = shipped_api()
    c = client(api, "Alpha Pvt Ltd")
    on, plan = (T + timedelta(days=20)).isoformat(), lambda: ok(api.client(c))["events"][0]  # noqa: E731
    r = ok(api.preview_event(c, "board_meeting", on, {}))
    f = r["filings"][0]
    assert f["key"].endswith("|notice") and f["due"] == (T + timedelta(days=13)).isoformat() and f["why"].startswith("Board meeting planned for") and f["who"] == "The Board will meet." and not f["notBefore"]
    r = ok(api.add_event(c, "board_meeting", on, {}))
    e = plan()
    assert e["name"] == "Board meeting planned" and e["planned"] and not e["askHeld"]
    notice = next(f["key"] for f in e["filings"] if f["key"].endswith("|notice"))
    ok(api.set_filing(c, notice, {"state": "filed", "filedOn": T.isoformat()}))
    # its day has come and gone, and nobody has said that it was held
    st = Store(api._out() / "history.db")
    gone = (T - timedelta(days=2)).isoformat()
    st.write_rows([("client_events", {"id": e["id"]}, {"date": gone, "created": (T - timedelta(days=30)).isoformat()})])
    e = plan()
    assert e["name"] == "Board meeting held" and e["askHeld"] and next(f for f in e["filings"] if f["key"] == notice)["state"] == "filed"
    r = ok(api.edit_event(e["id"], gone, e["extra"]))
    assert not plan()["askHeld"]
    ok(api.undo(r["undo"]))
    assert plan()["askHeld"]
    ok(api.edit_event(e["id"], on, e["extra"]))
    assert plan()["planned"] and not plan()["askHeld"]
    # recorded after it took place: no notice to send, and nothing to ask
    b = client(api, "Beta Pvt Ltd")
    ok(api.add_event(b, "board_meeting", T.isoformat(), {}))
    e = ok(api.client(b))["events"][0]
    assert e["name"] == "Board meeting held" and not e["askHeld"] and not any(f["key"].endswith("|notice") for f in e["filings"])


def test_month_end_events():
    """The law counts these from the end of a month; the user gives the real date."""
    ev = compliance.book().events
    form = lambda e, f: next(x for x in ev[e]["forms"] if x["id"] == f)  # noqa: E731
    want = {   # received or deducted: Tribunal appeal, Form 141, Form 132, TDS on a non-resident seller
        "2027-01-12": ("2027-03-31", "2027-03-02", "2027-03-17", "2027-02-07"), "2026-12-30": ("2027-02-28", "2027-01-30", "2027-02-14", "2027-01-07"),
        "2027-12-01": ("2028-02-29", "2028-01-30", "2028-02-14", "2028-01-07"), "2027-02-28": ("2027-04-30", "2027-03-30", "2027-04-14", "2027-03-07"),
        "2028-02-29": ("2028-04-30", "2028-03-30", "2028-04-14", "2028-03-07"), "2027-03-01": ("2027-05-31", "2027-04-30", "2027-05-15", "2027-04-30"),
        "2027-03-31": ("2027-05-31", "2027-04-30", "2027-05-15", "2027-04-30"), "2027-04-30": ("2027-06-30", "2027-05-30", "2027-06-14", "2027-05-07")}
    for on, dues in want.items():
        got = [event_due(form(*x), D(on)).isoformat() for x in (("it_appeal_order", "it_itat"), ("property_bought", "tds_form141"), ("property_bought", "tds_form132"), ("property_bought_nonresident", "tds_nr_property"))]
        assert tuple(got) == dues, (on, got)
    assert not ev["property_bought_nonresident"]["extra"]
    from notified.compliance import check_event
    for change in ({"from": "month"}, {"month_days": {"3": "04-30"}}, {"applies": {"typs": ["llp"]}}, {"maybe": ["nothing"]}):
        assert check_event({"id": "e", "name": "E", "ask": "When?", "forms": [form_("a", 7, **change)]}), change
    assert not check_event({"id": "e", "name": "E", "ask": "When?", "forms": [form_("a", 7, **{"from": "month_end", "month_days": {"3": "04-30"}})]})


form_ = form


def test_no_filing_is_certain_from_a_broader_answer():
    """Having a TAN doesn't mean salaries, and GST registration doesn't mean an annual return: those are asked."""
    api = shipped_api()
    asked = {
        ("proprietor", ("gst", "tds")): {"gstr9_annual": "gst_annual", "tds_salary_stmt": "tds_salary", "tds_cert_salary": "tds_salary", "tds_nr_stmt": "tds_nonresident", "tcs_stmt": "tcs", "advance_tax": "advance_tax"},
        ("trust", ()): {"trust_audit": "trust_audit", "trust_donations": "donations_80g"},
        ("listed", ()): {"csr2_fy2526": "csr", "fla": "foreign_investment", "sebi_results": "sme_exchange", "sebi_results_sme": "sme_exchange", "sebi_shareholding": "sme_exchange"}}
    for n, ((type_, yes), rules) in enumerate(asked.items()):
        cid = client(api, f"Client {n}", type_, **dict.fromkeys(yes, "yes"))
        have = on_list(api, cid)
        for rid, key in rules.items():
            assert key in have[rid]["maybe"], (type_, rid, have[rid]["maybe"])
            assert not set(have[rid]["maybe"]) & {"gst", "tds"}
        assert "tds" not in yes or not have["tds_deposit"]["maybe"] and not have["tds_other_stmt"]["maybe"]
    c = client(api, "Emerge Ltd", "listed", sme_exchange="yes")
    have = on_list(api, c)
    assert "sebi_results" not in have and "sebi_secretarial_compliance" not in have and not have["sebi_results_sme"]["maybe"] and have["sebi_results_sme"]["confidence"] == "check"
    assert [o.due.isoformat() for o in occurrences(compliance.book().rules["sebi_results_sme"]["due"], D("2027-01-01"), D("2027-12-31"))] == ["2027-05-30", "2027-11-14"]
    p = client(api, "Asha Stores", "proprietor", advance_tax="yes", presumptive="yes")
    q = client(api, "Ravi Traders", "proprietor", advance_tax="yes", presumptive="no")
    assert "advance_tax" not in on_list(api, p) and on_list(api, p)["advance_tax_presumptive"]["due"][5:] == "03-15"
    assert "advance_tax_presumptive" not in on_list(api, q) and "advance_tax" in on_list(api, q)
    co = client(api, "Alpha Pvt Ltd", advance_tax="yes")   # presumptive income is not for companies, so it isn't asked
    assert on_list(api, co)["advance_tax"]["maybe"] == [] and "presumptive" not in on_list(api, co)["advance_tax"]["why"]
    none = client(api, "Quiet Co", "partnership", gst="no", tds="no", advance_tax="no")
    assert not {"gstr9_annual", "tcs_stmt", "tds_salary_stmt", "advance_tax", "advance_tax_presumptive"} & set(on_list(api, none))
    clientapi.book = lambda: BOOK


def test_calendar_year():
    """Board meetings are counted from January, so a company formed in May has some this December."""
    due_ = compliance.book().rules["board_meetings_four"]["due"]
    got = occurrences(due_, D("2026-04-01"), D("2027-12-31"), Who("private", D("2026-05-10")))
    assert [(o.label, o.due.isoformat()) for o in got] == [("2026", "2026-12-31"), ("2027", "2027-12-31")]
    assert [o.label for o in occurrences(due_, D("2026-04-01"), D("2027-12-31"), Who("private", D("2027-02-10")))] == ["2027"]


def test_old_filings_do_not_vanish():
    api = make_api()
    old = (T - timedelta(days=300)).isoformat()
    cid = client(api, since=(T - timedelta(days=390)).isoformat(), gst="yes", gst_scheme="monthly")
    m = ok(api.add_manual(cid, {"name": "Reply to notice", "due": (T - timedelta(days=700)).isoformat()}))["filing"]["key"]
    e = ok(api.add_event(cid, "director", (T - timedelta(days=500)).isoformat(), {"kmp": False}))["filings"][0]["key"]
    eng = Engine(Store(api._out() / "history.db"), BOOK)
    months = [f for f in eng.window(T - timedelta(days=390), T - timedelta(days=200), {cid}, include_done=False) if f["ruleId"] == "g3b"]
    ok(api.set_filing(cid, months[0]["key"], {"note": "Client has no invoices yet"}))
    late, _, hidden = Engine(Store(api._out() / "history.db"), BOOK).overdue()
    keys = {f["key"] for f in late}
    assert {m, e, months[0]["key"]} <= keys and months[1]["key"] not in keys and hidden >= len(months) - 1   # counted, not silently gone
    assert months[1]["key"] in {f["key"] for f in Engine(Store(api._out() / "history.db"), BOOK).overdue(earlier=True)[0]}
    page = ok(api.client(cid))
    assert {m, e, months[0]["key"]} <= {f["key"] for f in page["filings"]} and page["hiddenEarlier"] >= len(months) - 1 and old
    assert months[1]["key"] in {f["key"] for f in ok(api.client(cid, True))["filings"]}
    assert {m, e} <= {f["key"] for f in ok(api.home())["overdue"]}


def test_a_record_is_never_lost_by_reopening():
    """A filing that no rule asks for any more is only a record: changing its state would delete it."""
    api = make_api()
    cid = client(api, gst="yes", gst_scheme="monthly")
    key = next(f["key"] for f in ok(api.client(cid))["filings"] if f["ruleId"] == "g3b")
    ok(api.set_filing(cid, key, {"state": "filed", "ack": "ARN1"}))
    ok(api.save_client({"id": cid, "facts": {"gst": "no"}}))
    for change in ({"state": "open"}, {"state": "na", "reason": "x"}):
        bad(api.set_filing(cid, key, change), "record only")
        bad(api.set_filings([{"clientId": cid, "key": key}], change), "record only")
    assert next(f for f in ok(api.client(cid))["filings"] if f["key"] == key)["ack"] == "ARN1"
    assert ok(api.set_filing(cid, key, {"note": "n", "ack": "ARN2"}))["filing"]["ack"] == "ARN2"
    ok(api.save_client({"id": cid, "facts": {"gst": "yes"}}))
    ok(api.set_filing(cid, key, {"state": "open"}))


def test_one_agm_date():
    """The AGM's date is kept once: whichever way it is changed, the AGM and the filings counted from it agree."""
    api = make_api()
    y = fy_year(T) - 1
    fy, key = fy_name(y), f"agm|{fy_name(y)}"
    a, b = f"{y + 1}-04-02", f"{y + 1}-04-09"
    cid = client(api)
    get = lambda k=key: Engine(Store(api._out() / "history.db"), BOOK).one(cid, k)  # noqa: E731
    ok(api.set_filing(cid, key, {"note": "Hall booked"}))
    r = ok(api.set_agm(cid, fy, a))
    assert (get()["state"], get()["filedOn"], get()["note"]) == ("filed", a, "Hall booked")   # a note doesn't keep it open
    ok(api.undo(r["undo"]))
    ok(api.set_filing(cid, key, {"state": "filed", "filedOn": a}))
    ok(api.set_agm(cid, fy, b))
    assert get()["filedOn"] == b and get(f"aoc4|{fy}")["due"] == (D(b) + timedelta(days=30)).isoformat()
    ok(api.set_filing(cid, key, {"note": "Minutes signed"}))     # a note writes no date
    assert ok(api.client(cid))["client"]["agm"] == {fy: b}
    r = ok(api.set_agm(cid, fy, ""))
    assert get()["state"] == "open" and get(f"aoc4|{fy}")["estimated"]
    ok(api.undo(r["undo"]))
    assert get()["filedOn"] == b
    # through the event
    other = client(api, "Beta Pvt Ltd")
    one = lambda: Engine(Store(api._out() / "history.db"), BOOK).one(other, key)  # noqa: E731
    e = ok(api.add_event(other, "agm_held", a, {}))
    assert [f["key"] for f in e["follows"]][:1] == [f"aoc4|{fy}"]
    ok(api.set_filing(other, key, {"state": "filed", "filedOn": a}))
    ok(api.edit_event(e["eventRow"]["id"], b))
    assert one()["filedOn"] == b
    ok(api.delete_event(e["eventRow"]["id"]))
    assert one()["state"] == "open" and ok(api.client(other))["client"]["agm"] == {}


def test_late_agm():
    """An AGM held after the next year ended can still be the one for the year before: the user says which."""
    api = make_api()
    cid = client(api)
    y = fy_year(T) - 1
    on, last, before = f"{y + 1}-04-03", fy_name(y), fy_name(y - 1)
    p = ok(api.preview_event(cid, "agm_held", on, {}))
    assert p["agmYears"] == [last, before] and p["agmYear"] == last
    e = ok(api.add_event(cid, "agm_held", on, {"agm_fy": before}))
    assert ok(api.client(cid))["client"]["agm"] == {before: on} and e["eventRow"]["extra"]["agm_fy"] == before
    ok(api.edit_event(e["eventRow"]["id"], on, {"agm_fy": last}))
    assert ok(api.client(cid))["client"]["agm"] == {last: on}
    ok(api.delete_event(e["eventRow"]["id"]))
    ok(api.set_agm(cid, before, f"{y}-09-20"))
    assert ok(api.preview_event(cid, "agm_held", on, {}))["agmYears"] == [last]   # that year has its AGM
    bad(api.add_event(cid, "agm_held", on, {"agm_fy": "2001-02"}), "financial year")


def test_filed_before_it_happened():
    api = make_api()
    cid = client(api)
    on = T - timedelta(days=5)
    f = ok(api.add_event(cid, "director", on.isoformat(), {"kmp": False}))["filings"][0]
    assert "Director appointed on" in bad(api.set_filing(cid, f["key"], {"state": "filed", "filedOn": (on - timedelta(days=1)).isoformat()}), "before it happened")
    ok(api.set_filing(cid, f["key"], {"state": "filed", "filedOn": on.isoformat()}))
    api = shipped_api()   # a reply is sent before its last day, and a form for a payment before the payment
    cid = client(api, "Gamma Pvt Ltd")
    for e in ("gst_notice", "nonresident_payment"):
        f = ok(api.add_event(cid, e, (T + timedelta(days=9)).isoformat(), {}))["filings"][0]
        ok(api.set_filing(cid, f["key"], {"state": "filed", "filedOn": T.isoformat()}))
    clientapi.book = lambda: BOOK


def test_extension_periods():
    def f(key, name, due_, **k):
        return {"key": key, "name": name, "form": name, "due": due_, "state": "open", "kind": "rule", "clientId": 1, **k}
    jan = D("2027-03-31")
    months = [f(f"g3b|2026-{m}", "GSTR-3B", f"2027-01-{m}") for m in (11, 12)]
    quarters = [f(f"tds|2026-27-Q{q}", "Form 140", f"2027-01-{q:02d}") for q in (2, 3)]
    got = lambda t, l: [(x["key"].split("|")[1], x["likely"]) for x in extension_matches(t, jan, l)]  # noqa: E731, E741
    assert got("Extension of due date of GSTR-3B for December 2026", months) == [("2026-12", True)]
    assert got("Extension of due date of GSTR-3B", months) == [("2026-11", False), ("2026-12", False)]   # which month isn't said: nothing is taken for granted
    assert got("Extension of due date of GSTR-3B", months[:1]) == [("2026-11", True)]
    assert got("Due date of Form 140 for the quarter ended December 2026 extended", quarters) == [("2026-27-Q3", True)]
    assert got("Due date of Form 140 for the quarter ending 30th September, 2026 extended", quarters) == [("2026-27-Q2", True)]
    assert got("Due date of Form 140 for Q3 of FY 2026-27 extended", quarters) == got("Form 140 for the third quarter: due date extended", quarters) == [("2026-27-Q3", True)]


def test_tasks_are_not_filings():
    """What is done rather than filed says so, and needs no portal."""
    b = compliance.book()
    assert all(b.rules[r].get("task") for r in ("agm_notice", "agm", "board_meetings_four", "sebi_trading_window", "tds_cert_salary")) and not b.rules["aoc4"].get("task")
    api = shipped_api()
    cid = client(api)
    have = on_list(api, cid)
    assert have["agm_notice"]["task"] and have["agm_notice"]["portal"] == "" and not have["aoc4"]["task"]
    clientapi.book = lambda: BOOK


def rule_dates(rid: str, lo: str, hi: str) -> list[tuple[str, str]]:
    return [(o.label, o.due.isoformat()) for o in occurrences(compliance.book().rules[rid]["due"], D(lo), D(hi))]


def test_trust_return_date_depends_on_the_audit():
    dates = lambda rid: [d for _, d in rule_dates(rid, "2026-04-01", "2027-12-31")]  # noqa: E731
    assert dates("itr_trust_ay2627") == ["2026-11-21"] and dates("itr_trust") == ["2027-10-31"]
    assert dates("itr_trust_noaudit_ay2627") == ["2026-07-31"] and dates("itr_trust_noaudit") == ["2027-07-31"]
    api = shipped_api()
    for n, (said, want, asked) in enumerate((("yes", {"itr_trust"}, False), ("no", {"itr_trust_noaudit"}, False), ("", {"itr_trust", "itr_trust_noaudit"}, True))):
        have = on_list(api, client(api, f"Trust {n}", "trust", trust_audit=said))
        got = {r for r in ("itr_trust", "itr_trust_noaudit") if r in have}
        assert got == want and all(("trust_audit" in have[r]["maybe"]) == asked for r in got), (said, got)
    clientapi.book = lambda: BOOK


def test_new_yearly_and_monthly_dates():
    assert rule_dates("esi_form8b", "2026-11-01", "2027-02-28") == [("December 2026", "2026-12-31"), ("January 2027", "2027-01-31"), ("February 2027", "2027-02-28")]
    for r in ("board_meetings_small", "board_meetings_opc"):   # one in each half of the calendar year
        assert rule_dates(r + "_h1", "2027-01-01", "2027-12-31") == [("2027", "2027-06-30")] and rule_dates(r, "2027-01-01", "2027-12-31") == [("2027", "2027-12-31")]
    assert rule_dates("csr_unspent_ongoing", "2026-04-01", "2027-12-31") == [("FY 2025-26", "2026-04-30"), ("FY 2026-27", "2027-04-30")]
    assert rule_dates("csr_unspent_other", "2026-04-01", "2027-12-31") == [("FY 2025-26", "2026-09-30"), ("FY 2026-27", "2027-09-30")]
    assert [d for _, d in rule_dates("odi_apr", "2026-04-01", "2027-12-31")] == ["2026-12-31", "2027-12-31"]
    api = shipped_api()
    got = {k: on_list(api, client(api, f"C {k}", foreign_investment="yes", invested_abroad=k)) for k in ("yes", "no")}
    assert not got["yes"]["odi_apr"]["maybe"] and "odi_apr" not in got["no"] and "fla" in got["no"]
    assert "invested_abroad" in on_list(api, client(api, "C unsure", foreign_investment="yes"))["odi_apr"]["maybe"]
    assert "odi_apr" not in on_list(api, client(api, "C none", foreign_investment="no"))
    clientapi.book = lambda: BOOK


def test_periods_are_named_after_what_they_cover():
    """GST for January is paid in February, and a yearly disclosure at the first Board meeting is for the new year. Keys stay as they were."""
    got = {o.due.isoformat(): (o.period, o.label) for o in occurrences(compliance.book().rules["pmt06_qrmp"]["due"], D("2027-01-01"), D("2027-05-31"))}
    assert got["2027-02-25"] == ("2026-27-I7", "January 2027") and got["2027-05-25"][1] == "April 2027", got
    got = occurrences(compliance.book().rules["director_disclosures"]["due"], D("2027-04-01"), D("2028-03-31"))
    assert [(o.period, o.label, o.due.isoformat()) for o in got] == [("2026-27", "FY 2027-28", "2027-06-30")]
    f = [{"key": f"pmt06_qrmp|2026-27-I{n}", "name": "GST payment", "form": "PMT-06", "period": p, "due": d, "state": "open", "kind": "rule", "clientId": 1}
         for n, p, d in ((7, "January 2027", "2027-02-25"), (8, "February 2027", "2027-03-25"))]
    assert [x["key"][-2:] for x in extension_matches("Extension of due date of FORM PMT-06 for January 2027", D("2027-04-30"), f)] == ["I7"]
    assert compliance.check_rule(rule("x", {"every": "year", "date": "03-31", "label": "month_before"}))


def test_listed_company_events():
    ev = compliance.book().events
    form = lambda e, f: next(x for x in ev[e]["forms"] if x["id"] == f)  # noqa: E731
    api = shipped_api()
    ids = lambda cid, e, **x: [f["key"].split("|")[-1] for f in ok(api.preview_event(cid, e, "2027-01-12", x))["filings"]]  # noqa: E731
    main = client(api, "Main Board Ltd", "listed", sme_exchange="no", governance_exempt="no")
    sme, pvt = client(api, "Emerge Ltd", "listed", sme_exchange="yes"), client(api, "Close Pvt Ltd")
    for e, f in (("director_appointed_listed", "lodr_member_approval"), ("director_resigned_listed", "lodr_vacancy")):
        assert f in ids(main, e) and f not in ids(sme, e)
    assert "lodr_vacancy" in ids(main, "kmp_left_listed", officer=False) and "lodr_vacancy_officer" not in ids(main, "kmp_left_listed", officer=False)
    left = ids(sme, "kmp_left_listed", officer=True)
    assert "lodr_vacancy" not in left and {"lodr_vacancy_officer", "fill_vacancy"} <= set(left)
    due_ = {f: event_due(form("kmp_left_listed", f), D("2027-01-12")).isoformat() for f in ("lodr_vacancy", "lodr_vacancy_officer", "fill_vacancy")}
    assert due_ == {"lodr_vacancy": "2027-04-12", "lodr_vacancy_officer": "2027-04-12", "fill_vacancy": "2027-07-12"}, due_
    for e, f in (("capital_increased", "lodr_memorandum"), ("name_changed", "lodr_memorandum"), ("auditor_appointed", "lodr_auditor")):
        assert f in ids(main, e) and f not in ids(pvt, e) and event_due(form(e, f), D("2027-01-12")) == D("2027-01-12")
        assert ev[e]["forms"][0]["area"] == "MCA"
    # a buyer who lives abroad can be a proprietor
    man = client(api, "Asha Rao", "proprietor")
    assert [f["due"] for f in ok(api.preview_event(man, "property_bought_nonresident", "2027-01-12"))["filings"]][:1] == ["2027-02-07"]
    clientapi.book = lambda: BOOK


def test_notice_date_is_a_limit():
    """The date of a notice is the last day to reply, and a reference tells two notices apart."""
    api = shipped_api()
    cid = client(api, gst="yes")
    a = ok(api.add_event(cid, "gst_notice", "2027-01-12", {"ref": "  ZD27/1  " + "x" * 200}))
    f = a["filings"][0]
    assert f["why"] == "GST notice received, reply due 12 January 2027" and f["period"].startswith("ZD27/1 x") and len(f["period"]) <= 80, f
    e = ok(api.client(cid))["events"][0]
    assert e["dateIs"] == "reply due" and e["extra"]["ref"] == f["period"]
    assert ok(api.add_event(cid, "pf_started", "2026-12-12", {"ref": "no"}))["eventRow"]["extra"] == {}   # only where one is asked for
    bad_event = {**EVENTS[0], "date_is": 1}
    assert any("date_is" in p for p in compliance.check_event(bad_event))
    clientapi.book = lambda: BOOK


def test_editing_an_agm():
    """The date an event gave its AGM doesn't count against that event, and its year stays when the day is corrected."""
    api = make_api()
    y = fy_year(T) - 1
    last, before = fy_name(y), fy_name(y - 1)
    a, b = f"{y + 1}-04-02", f"{y + 1}-04-09"
    cid = client(api)
    e = ok(api.add_event(cid, "agm_held", a, {"agm_fy": before}))["eventRow"]["id"]
    assert ok(api.client(cid))["client"]["agm"] == {before: a}
    p = ok(api.preview_event(cid, "agm_held", b, {}, e))
    assert p["agmYear"] == before and p["agmYears"] == [last, before] and not p["already"]
    assert not ok(api.preview_event(cid, "agm_held", a, {}, e))["already"]
    ok(api.edit_event(e, b, {}))
    assert ok(api.client(cid))["client"]["agm"] == {before: b}
    p = ok(api.preview_event(cid, "agm_held", b, {"agm_fy": last}, e))
    assert p["agmYear"] == last and p["agmYears"] == [last, before]
    ok(api.edit_event(e, b, {"agm_fy": last}))
    assert ok(api.client(cid))["client"]["agm"] == {last: b}


def test_deleting_one_of_two_agm_events():
    api = make_api()
    y = fy_year(T) - 1
    fy, a, b = fy_name(y), f"{y + 1}-04-02", f"{y + 1}-04-09"
    cid = client(api)
    agm = lambda: ok(api.client(cid))["client"]["agm"]  # noqa: E731
    one, two = (ok(api.add_event(cid, "agm_held", d, {}))["eventRow"]["id"] for d in (a, b))
    assert agm() == {fy: b}
    r = ok(api.delete_event(two))
    assert agm() == {fy: a}      # the other record of the same AGM still stands
    ok(api.undo(r["undo"]))
    assert agm() == {fy: b}
    ok(api.delete_event(one))
    assert agm() == {fy: b}
    ok(api.delete_event(two))
    assert agm() == {}


def test_open_questions_are_counted():
    """A client nothing is known about is never shown as one with nothing due."""
    api = shipped_api()
    for n, t in enumerate(compliance.TYPES):
        cid = client(api, f"Client {n}", t)
        row = next(c for c in ok(api.clients())["clients"] if c["id"] == cid)
        asked = {k for f in ok(api.client(cid))["filings"] if f["state"] == "open" for k in f["maybe"]}
        assert set(row["toAsk"]) == asked and asked, t
    clientapi.book = lambda: BOOK


def test_clients_older_than_the_period_share_their_dates():
    seen = set()
    for r in [*compliance.book().rules.values(), *RULES]:
        for lo in (D("2024-04-01"), D("2026-03-31"), D("2026-12-15")):
            hi = lo + timedelta(days=400)
            for back in range(0, 9):
                for mmdd in ("03-31", "04-01", "10-15"):
                    who = Who("llp", D(f"{lo.year - back}-{mmdd}"))
                    seen.add(compliance.formed_before(r["due"], lo, who))
                    if compliance.formed_before(r["due"], lo, who):
                        assert occurrences(r["due"], lo, hi, who) == occurrences(r["due"], lo, hi, Who("llp")), (r["id"], lo, who)
    assert seen == {True, False}


def test_window_leaves_out_only_what_it_would_drop():
    """window() passes over closed filings by their row, and shares the due dates of older clients. Without either it must
    give the same list."""
    api = make_api()
    old = client(api, "Old Tools Pvt Ltd", since="2015-01-01", gst="yes", tds="yes", gst_scheme="monthly", incorporated="1999-08-01")
    new = client(api, "New Tools Pvt Ltd", since="2015-01-01", gst="yes", tds="yes", gst_scheme="monthly", incorporated=(T - timedelta(days=200)).isoformat())
    firm = client(api, "Old Firm", "partnership", since="2015-01-01", gst="yes", gst_scheme="qrmp")
    ok(api.set_agm(old, fy_name(fy_year(T) - 1), (T - timedelta(days=40)).isoformat()))
    ok(api.add_event(old, "director", (T - timedelta(days=100)).isoformat(), {"kmp": True}))
    ok(api.add_manual(firm, {"name": "Licence", "due": (T - timedelta(days=20)).isoformat()}))
    eng = api._engine()
    for n, f in enumerate(eng.window(T - timedelta(days=500), T + timedelta(days=120))):
        at = (f["clientId"], f["key"])
        if n % 5 == 1:   # moved first, then filed under the new date, in or out of the periods below
            ok(api.set_filing(*at, {"due": (D(f["due"]) + timedelta(days=(n % 3 - 1) * 90 + 3)).isoformat()}))
        if n % 5 in (0, 1, 2) and f.get("notBefore", "") <= T.isoformat() and f["state"] == "open":
            ok(api.set_filing(*at, {"state": "filed", "filedOn": T.isoformat()}))
        elif n % 5 == 3:
            ok(api.set_filing(*at, {"state": "na", "reason": "closed"}))
        elif n % 10 == 4:
            ok(api.set_filing(*at, {"note": "ask"}))
    ok(api.save_client({"id": old, "facts": {"tds": "no"}}))   # its filed TDS returns stay as a record
    st = api._data()
    st.db.execute("UPDATE filings_state SET snap='{}' WHERE client_id=? AND filing_key LIKE 'g3b|%' AND state='na'", (new,))   # no date to go by
    st.db.commit()
    st.close()
    edges = sorted({D(f["due"]) for f in eng.window(T - timedelta(days=300), T)})[::9]
    spans = [(a, b) for a in edges for b in (a, a + timedelta(days=45), a + timedelta(days=300))] + [(T - timedelta(days=900), T + timedelta(days=400))]
    asked = [(a, b, None, area, done, older) for a, b in spans for area in (None, "TDS") for done in (True, False) for older in (True, False)]
    fast = [api._engine().window(*q) for q in asked]
    outside, formed = Engine._closed_outside, filings.formed_before
    Engine._closed_outside, filings.formed_before = staticmethod(lambda *a: False), lambda *a: False
    try:
        slow = [api._engine().window(*q) for q in asked]
    finally:
        Engine._closed_outside, filings.formed_before = staticmethod(outside), formed
    assert fast == slow and any(f["moved"] and f["state"] == "filed" for q in fast for f in q) and any(f["ruleId"] == "tds" and f["clientId"] == old for q in fast for f in q)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
