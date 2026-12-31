"""Tests for the page's Api, deadlines in titles, the watchlist, scheduled checks and app updates.
Run: python tests/test_api.py  (no network, no window)"""
from __future__ import annotations

import hashlib
import inspect
import os
import sys
import tempfile
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # settings.json and friends: never the real ones

from notified import background, runner, updater, watch, webapp  # noqa: E402
from notified.duedates import suggest  # noqa: E402
from notified.models import Item  # noqa: E402
from notified.runner import RunResult, Settings  # noqa: E402
from notified.search import PdfIndex  # noqa: E402
from notified.store import Store  # noqa: E402

T = date.today()
ACTION, NOTED, IRRELEVANT = "Relevant - action needed", "Reviewed / noted", "Not relevant"


def D(n: int) -> str:
    return (T + timedelta(days=n)).isoformat()


# ---------------------------------------------------------------- deadlines in titles

def test_duedates_found():
    pub = date(2026, 12, 20)
    jan31 = date(2027, 1, 31)
    for title, want in {
        "Due date for filing Form 10B extended to 31st January 2027": jan31,
        "Extension of due date for furnishing FORM GSTR-9C for FY 2025-26 to 31st January, 2027": jan31,
        "Seeks to extend the due date for furnishing FORM GSTR-3B for the month of December 2026 till 31.01.2027": jan31,
        "CBDT extends due date for filing of ITR from 31st December 2026 to 31st January 2027": jan31,
        "Extension of last date for submission of comments on ED of SA 600 up to January 31, 2027": jan31,
        "Extension of time for filing AOC-4 and MGT-7 without additional fees upto 31-01-2027": jan31,
        "Extension of timeline for implementation of the RPT framework to April 1, 2027": date(2027, 4, 1),
        "Exposure Draft of revised SA 600 - comments by 31 January 2027": jan31,
        "Consultation paper on LODR: public comments invited till 31 Jan 2027": jan31,
        "Applications for empanelment to be submitted on or before 31/01/2027": jan31,
        "Last date: 31.01.2027 for registration of audit firms": jan31,
        "Last date for submission of nominations: 31 January 2027": jan31,
        "The due date for GSTR-3B is 20th January 2027": date(2027, 1, 20),
        "Submission of returns not later than 15th day of February, 2027": date(2027, 2, 15),
        "Last date 31 December 2026 for filing is extended to 31 January 2027": jan31,
    }.items():
        assert suggest(title, pub) == want, (title, suggest(title, pub))
    assert suggest("Comments by 31 January 2027", None) == jan31


def test_duedates_not_guessed():
    pub = date(2026, 12, 20)
    for title in (
        "Notification dated 31st January 2027",
        "RBI press release, 31 January 2027",
        "Statement for the quarter ended 31st March 2027",
        "Unaudited results for the period from 1 October 2026 to 31 January 2027",
        "Extension of due date for returns for the period from 1 January 2027 to 31 March 2027",
        "Rules come into force with effect from 1st April 2027",
        "Applicable from 1 April 2027",
        "Seeks to extend the levy of anti-dumping duty on saccharin up to 31 March 2027",
        "Extension of validity of registration certificates till 31 March 2027",
        "Central Government extends exemption from customs duty upto 31.03.2027",
        "Extension of tenure of the Chairperson to 31 March 2027",
        "Due date for filing Form 10B not extended to 31 January 2027",
        "Clarification on returns filed on or before 31 January 2027",
        "Applications received by 31 January 2027 will be processed",
        "Disposal of pending applications by 31 January 2027",
        "Exchange rates applicable as on 31 January 2027",
        "Extension of due date for filing GST returns - 31st January 2027",   # the circular's own date
        "Extension of due date relating to 31 January 2027",
        "Extension of due date pursuant to 31 January 2027 order",
        "Due date for filing extended to 31st January",                      # no year
        "Comments by 31.01.27",                                               # year not in full
        "Comments by 32 January 2027",
        "Due dates: GSTR-1 due date is 11 January 2027 and GSTR-3B due date is 20 January 2027",
        "Due date for filing extended to 31 January 2017",                    # before the document itself
        "Due date for filing extended to 31 January 2072",                    # a typo
        "Comments received till 31 January 2027",
        "Amendment to the timelines notification effective 31 January 2027",
        "Payment of dividend declared on 31 January 2027",
        "Returns for filing up to 31 January 2027",
        "Exemption from filing Form 26 for transactions before 31 March 2027",
        "Payment of interest on loans disbursed by 31 March 2027",
        "Interest subvention for registration of loans by 31 March 2027",
        "Applicability of BRSR core assurance extended to 1 April 2027",
        "Projects commenced on or before 31 March 2027",
        "GSTR-9 filing: over 40 lakh returns submission by 31 January 2027",   # a statistic
        "More than 5,000 applications by 31 January 2027",
        "Extension of due date for filing", "", "31 January 2027",
    ):
        assert suggest(title, pub) is None, (title, suggest(title, pub))


def test_duedates_period_or_class_is_not_a_deadline():
    """Found in review: the date ends the period, the class of cases or the contract, not the time to file."""
    pub = date(2026, 12, 10)
    for title in (
        "Extension of due date of GSTR-7 for deductions up to 31.12.2026",
        "Extension of due dates for filing returns relating to supplies made till 31st December 2026",
        "Extension in time period for filing returns for tax periods up to 31 December 2026",
        "Extension of time limit for filing refund applications for the period up to 31st December 2026",
        "Extension of last date for submission of Form 112 for articles registered up to 31.12.2026",
        "Extension of due date for filing FORM GSTR-10 for registrations cancelled up to 31.12.2026",
        "Extension of time for filing CHG-1 for charges created up to 31.12.2026",
        "Extension of timeline for filing Form DPT-3 for deposits outstanding up to 31.03.2027",
        "Extended timeline for registration of dealers importing goods up to 31.03.2027",
        "Extension of the last date for submission of bids for work to be completed by 31.03.2027",
        "Extension of last date for filing GST appeals for orders passed up to 31.03.2027",
        "Extension of time limit for issuing notices for FY 2023-24 up to 31.03.2027",
        "Payment of advance tax by 15th December 2026 crosses Rs 7 lakh crore",
        "Compounding order: penalty for delay in filing FC-GPR due by 31 December 2026",
        "Failure to pay tax by 31.12.2026 to attract interest under section 234B",
        "Penalty for non-filing of returns by 31.12.2026",
        "Non-compliance with minimum public shareholding by 31.12.2026",
        "Tender: bids for annual maintenance contract up to 31.03.2028",
        "Quotation for hiring of vehicle for the period up to 31.03.2027",
        "Applications for renewal of certificate of practice for the period up to 31.03.2027",
        "Comments on interim order effective till 31.03.2027",
        "Extension of import policy condition on filing of SIMS registration to 31.03.2027",
        "SEBI extends the facility of filing of applications through SI portal till 31.03.2027",
        "Extension of facility for filing of e-way bill registration up to 31.03.2027",
        "Extension of time for furnishing Bank Guarantee; contract valid till 31.03.2027",
        "Extension of suspension of filing of applications under sections 7, 9 and 10 of IBC to 24th March 2027",
        "Nominations for training programme to be conducted by 28.02.2027",
        # variations on the same themes
        "Extension of due date for payment of TDS for salaries paid till 31 March 2027",
        "Extension of due date for filing returns of supplies up to 31 March 2027",
        "Extension of time for submission of claims for exports made upto 31.03.2027",
        "Extension of due date for returns for the period October 2026 to 31st March 2027",
        "Waiver of late fee for applications up to 31 March 2027",
        "Invitation of bids for housekeeping services up to 31 March 2028",
        "Applications invited for posts to be filled by 31 March 2027",
    ):
        assert suggest(title, pub) is None, (title, suggest(title, pub))
    for title, want in {  # ... without losing the ordinary wording
        "Extension of time period for filing Form 10A up to 31 January 2027": date(2027, 1, 31),
        "Extension of last date of filing of e-forms MGT-7 and AOC-4 up to 31.01.2027": date(2027, 1, 31),
        "Extension of due date for GSTR-3B till 31 January 2027": date(2027, 1, 31),
        "Due date for filing ITR for AY 2026-27 further extended till 31 January 2027": date(2027, 1, 31),
        "Extension of time for holding AGM up to 31 March 2027": date(2027, 3, 31),
        "Applications invited up to 31 January 2027": date(2027, 1, 31),
        "Seeks to extend the due date for furnishing FORM GSTR-9 for FY 2025-26 till 28th February 2027": date(2027, 2, 28),
        "CBDT extends due date of filing of Income Tax Returns for AY 2026-27 till 15th January 2027": date(2027, 1, 15),
        "Extension of due date for furnishing return of income for the Assessment Year 2026-27 till 31st January 2027": date(2027, 1, 31),
        "Extension of due date for filing of FORM GSTR-9 and GSTR-9C for FY 2025-26 till 28th February 2027": date(2027, 2, 28),
        "Extension of due date for filing of ITR for the AY 2026-27 up to 15.01.2027": date(2027, 1, 15),
    }.items():
        assert suggest(title, pub) == want, (title, suggest(title, pub))


# ---------------------------------------------------------------- watchlist

def test_watch_terms():
    assert watch.clean_terms([" SA  600 ", "sa 600", "", "--", "GSTR-9C", "x" * 121]) == (["SA 600", "GSTR-9C"], ["--", "x" * 121])
    assert watch.clean_terms(None) == ([], [])
    many = [f"Client {n} Pvt Ltd" for n in range(502)]
    assert watch.clean_terms(many) == (many[:500], many[500:])
    f = watch.in_text
    assert f(["SA 600", "audit"], "Revised SA-600 (Auditing groups)") == ["SA 600"]
    assert f(["sa 600"], "SA 6000") == [] and f(["tax"], "Taxation") == []
    assert f(["GSTR-9C", "R&D", "Rule 11(g)"], "gstr-9c, r&d and rule 11(g)") == ["GSTR-9C", "R&D", "Rule 11(g)"]
    assert f(["लेखा"], "लेखा परीक्षा") == ["लेखा"] and f(["लेखा"], "लाखो") == []


# ---------------------------------------------------------------- the Api

def item(n, title, days_ago, sid="sebi_circulars", reg="SEBI", ref="", **kw):
    return Item(source_id=sid, regulator=reg, title=title, date=T - timedelta(days=days_ago),
                url=f"https://example.org/{n}", ref_no=ref, doc_type="Circular", **kw)


def make_api(items=(), second=()):
    """An Api on a new folder; `items` came with an earlier run, `second` with the latest."""
    out = Path(tempfile.mkdtemp())
    s = Settings(output_dir=str(out), check_updates=False)
    s.save()
    (runner.config_dir() / "auto_check.json").unlink(missing_ok=True)
    if items or second:
        st = Store(out / "history.db")
        st.upsert(list(items), "2026-01-01T09:00:00")
        st.upsert(list(second), "2026-01-02T09:00:00")
        st.set_last_run({i.uid for i in second or items}, T, "2026-01-02T09:00:00")
        st.close()
    api = webapp.Api()
    api._ensure_tray = lambda: None  # no tray here
    return api, out


SAMPLE = [
    item(1, "Framework on related party transactions", 9, ref="SEBI/HO/2026/1"),
    item(2, f"Due date for filing the compliance report extended to {date.fromisoformat(D(20)):%d %B %Y}", 8),
    item(3, "Master circular for stock brokers", 7),
    item(4, "Credit risk management directions", 6, "rbi_notifications", "RBI", "RBI/2026-27/9"),
]
LATEST = [item(5, "Group audits: guidance on SA 600", 1, "icai_announcements", "ICAI")]
U = [i.uid for i in SAMPLE + LATEST]


def uids(res):
    return {r["uid"] for r in res["rows"]}


def test_empty_history():
    api, _ = make_api()
    r = api.results()
    assert r["rows"] == [] and not r["hasHistory"] and r["counts"]["all"] == 0 and r["owners"] == []
    assert api.deadlines() == {"rows": [], "suggested": []} and api.share_text(["x"]) == ""
    assert {h["state"] for h in api.source_health().values()} == {"never"}
    assert api.digest_preview(D(-7), D(0), [], "all")["total"] == 0
    assert api.save_meta("x", "", "", "") and not api.open_pdf("x")
    assert api.today() == T.isoformat() and api.bootstrap()["settings"]["watchTerms"] == []


def test_new_count_is_what_the_register_shows():
    api, _ = make_api(SAMPLE, LATEST)
    _, _, shown, noise = api._new_summary(99)  # run() counts every source's copy and the hidden notices too
    r = api.results()
    assert (shown, noise) == (sum(x["new"] for x in r["rows"]), r["hidden"]) and shown


def test_results_filters_and_counts():
    api, _ = make_api(SAMPLE, LATEST)
    assert uids(api.results()) == {U[4]} and api.results()["rows"][0]["new"]
    api.save_meta(U[0], ACTION, " Asha ", "call client", D(3))
    api.save_meta(U[2], NOTED, "asha", "")
    api.save_meta(U[3], "To review", "Ravi", "", "")
    assert api.set_setting("watchTerms", ["SA 600", " sa 600"])["watchTerms"] == ["SA 600"]
    r = api.results(scope="all")
    assert r["counts"] == dict(all=5, open=3, action=1, noted=1, irrelevant=0, watch=1)
    assert r["owners"] == ["Asha", "Ravi"] or r["owners"] == ["asha", "Ravi"]
    row = next(x for x in r["rows"] if x["uid"] == U[0])
    assert (row["status"], row["owner"], row["notes"], row["due"]) == (ACTION, "Asha", "call client", D(3))
    assert uids(api.results(scope="all", status="open")) == {U[1], U[3], U[4]}
    assert uids(api.results(scope="all", status=NOTED)) == {U[2]}
    r = api.results(scope="all", owner="ASHA", status=ACTION)
    assert uids(r) == {U[0]} and r["counts"]["all"] == 2  # counts ignore the status tab, not the other filters
    r = api.results(scope="all", watch_only=True)
    assert uids(r) == {U[4]} and r["rows"][0]["watch"] == ["SA 600"] and r["counts"]["all"] == 5
    assert uids(api.results("directions", scope="all")) == {U[3]}


def test_watch_reads_pdf_text():
    api, out = make_api(SAMPLE)
    idx = PdfIndex(out / "history.db")
    idx._store(U[2], "obligations of Example Traders Ltd under auditing norms " * 9, "x.pdf", 1, 1, "ok")
    idx.db.commit()
    idx.close()
    api.set_setting("watchTerms", ["example traders", "audit"])  # the index alone would find "audit" in "auditing"
    r = api.results(scope="all", watch_only=True)
    assert uids(r) == {U[2]} and r["rows"][0]["watch"] == ["example traders"]


def test_watch_beats_noise():
    """Enforcement news is hidden from the register, but not when it names somebody on the watchlist."""
    raid = item(8, "DRI seizes smuggled gold worth Rs 40 crore from Alpha Textiles", 1, "pib_cbic", "CBIC")
    raid.doc_type = "Press Release"
    dull = item(9, "Webinar on GST annual return, 6 CPE hours", 1, "icai_events", "ICAI")
    api, _ = make_api(SAMPLE, [raid, dull])
    assert api.results()["counts"]["all"] == 0 and api.results()["hidden"] == 2
    api.set_setting("watchTerms", ["alpha textiles"])
    r = api.results(watch_only=True)
    assert uids(r) == {raid.uid} and r["counts"]["watch"] == 1 and r["hidden"] == 1
    events, notes = fetch_with(api, result(2), auto=True, asked=False)
    assert events[-1][1]["watch"] == 1 and "Alpha Textiles" in notes[0][1]


def test_large_watchlist():
    api, _ = make_api(SAMPLE, LATEST)
    r = api.set_setting("watchTerms", ["SA 600", *(f"Client {n} Pvt Ltd" for n in range(510)), "--"])
    assert len(r["watchTerms"]) == 500 and len(r["dropped"]) == 12 and r["dropped"][-1] == "--"
    assert Settings.load().watch_terms == r["watchTerms"]
    assert uids(api.results(scope="all", watch_only=True)) == {U[4]}


def test_match_rows_agrees_with_plain_matching():
    """The word look-up in match_rows is only a short cut."""
    terms = ["SA 600", "audit", "R&D", "Rule 11(g)", "लेखा", "₹", "M/s Alpha", "gstr-9c", "sa", "9C"]
    texts = ["Revised SA-600", "audit… of R & D", "R&D", "rule 11 (G)", "लेखा परीक्षा", "₹ 40 crore", "m/s. alpha", "GSTR-9C", "x_audit", ""]
    rows = [dict(uid=str(n), title=t, ref_no="") for n, t in enumerate(texts)]
    assert watch.match_rows(rows, terms, Path("none.db")) == {
        str(n): hit for n, t in enumerate(texts) if (hit := watch.in_text(terms, t))}


def test_no_items_is_no_history():
    """A first fetch in which every source failed leaves an empty history.db."""
    api, out = make_api()
    Store(out / "history.db").close()
    r = api.results()
    assert r["hasHistory"] is False and r["rows"] == []


def test_save_null_leaves_alone():
    api, _ = make_api(SAMPLE)
    api.save_meta(U[0], ACTION, "Asha", "note", D(3))
    api.save_meta(U[0], None, None, "new note", None)
    api.save_meta(U[0], NOTED, None, None, None)
    api.save_meta_bulk([U[0]], {"status": None, "owner": "Ravi", "due": None})
    r = next(x for x in api.results(scope="all")["rows"] if x["uid"] == U[0])
    assert [r[k] for k in ("status", "owner", "notes", "due")] == [NOTED, "Ravi", "new note", D(3)]


def test_save_keeps_what_it_is_not_told():
    api, _ = make_api(SAMPLE)
    api.save_meta(U[0], ACTION, "Asha", "note", D(3))
    api.save_meta_bulk(U[:2], {"owner": "Ravi"})
    api.save_meta_bulk(U[:2], {"status": "Bogus", "due": "soon", "notes": "not allowed here"})
    rows = {r["uid"]: r for r in api.results(scope="all")["rows"]}
    assert [rows[U[0]][k] for k in ("status", "owner", "notes", "due")] == [ACTION, "Ravi", "note", D(3)]
    assert [rows[U[1]][k] for k in ("status", "owner", "notes", "due")] == ["", "Ravi", "", ""]
    api.save_meta(U[0], ACTION, "Ravi", "note")  # an older caller without due
    assert api.results(scope="all", status=ACTION)["rows"][0]["due"] == D(3)
    api.save_meta_bulk([U[0]], {"due": "", "status": ""})
    assert api.results(scope="all", status=ACTION)["rows"] == []


def test_copies_of_one_document():
    """The gazette copy was stamped before the regulator's own copy arrived: one entry, one stamp, clearable."""
    t = "Reserve Bank of India (Commercial Banks - Credit Risk Management) Directions, 2026"
    a = item(1, t, 3, "egazette_rbi", "RBI", pdf_url="https://example.org/g.pdf")
    b = item(2, t, 3, "rbi_notifications", "RBI")
    api, out = make_api([a])
    api.save_meta(a.uid, ACTION, "Asha", "", D(5))
    st = Store(out / "history.db")
    st.upsert([b], "2026-01-02T09:00:00")
    st.set_last_run({b.uid}, T, "2026-01-02T09:00:01")
    st.close()
    rows = api.results(scope="all")["rows"]
    assert [(r["uid"], r["status"], r["due"]) for r in rows] == [(b.uid, ACTION, D(5))]
    api.save_meta(b.uid, "", "", "", "")
    r = api.results(scope="all")["rows"][0]
    assert (r["status"], r["owner"], r["due"]) == ("", "", "")


def test_deadlines():
    api, _ = make_api(SAMPLE + [item(9, "Due date for filing extended to 1 January 2026", 400)])
    api.save_meta(U[0], ACTION, "", "", D(4))
    api.save_meta(U[2], "", "", "", D(-4))
    api.save_meta(U[3], NOTED, "", "", D(1))
    d = api.deadlines()
    assert [r["uid"] for r in d["rows"]] == [U[2], U[0]]
    assert [(r["uid"], r["suggestedDue"]) for r in d["suggested"]] == [(U[1], D(20))]
    api.save_meta(U[1], "", "", "", D(20))
    assert api.deadlines()["suggested"] == []


def test_dismiss_suggestion():
    api, out = make_api(SAMPLE)
    assert api.dismiss_suggestion([U[1], U[0], "gone"]) is True
    row = lambda: next(r for r in api.results(scope="all")["rows"] if r["uid"] == U[1])  # noqa: E731
    assert row()["suggestedDue"] == "" and api.deadlines()["suggested"] == []
    assert webapp.Api().deadlines()["suggested"] == []  # after a restart
    api.dismiss_suggestion([U[1]], False)
    assert row()["suggestedDue"] == D(20) and len(api.deadlines()["suggested"]) == 1
    api.dismiss_suggestion([U[1]])
    st = Store(out / "history.db")  # the regulator corrects the date in the title
    st.db.execute("UPDATE items SET title=? WHERE uid=?", (f"Last date for filing: {date.fromisoformat(D(30)):%d %B %Y}", U[1]))
    st.db.execute("UPDATE kv SET v='2026-01-03T09:00:00' WHERE k='last_run'")
    st.db.commit()
    st.close()
    assert row()["suggestedDue"] == D(30)
    assert make_api()[0].dismiss_suggestion(["x"]) is True


def test_share_text():
    api, _ = make_api(SAMPLE)
    api.save_meta(U[0], ACTION, "Asha", "private note", "2027-01-05")
    one = api.share_text([U[0]])
    d = SAMPLE[0].date
    assert one.split("\n") == ["Framework on related party transactions", f"SEBI Circular, SEBI/HO/2026/1, {d.day} {d:%b %Y}",
                               "Due: 5 Jan 2027", "https://example.org/1"], one
    two = api.share_text([U[3], U[0], U[3], "gone"])
    assert two.startswith("1. Credit risk") and "\n\n2. Framework" in two and "3. " not in two
    assert "private" not in two and "Asha" not in two


def test_source_health():
    api, _ = make_api(SAMPLE)
    real = Store.source_state
    Store.source_state = lambda self: {
        "sebi_circulars": dict(last_ok="2026-12-01T09:00:00", last_count=3, last_item_date="2026-11-30", last_error_at="", last_error=""),
        "rbi_notifications": dict(last_ok="2026-12-01T09:00:00", last_count=3, last_item_date="2026-11-30",
                                  last_error_at="2026-12-02T09:00:00", last_error="timeout"),
        "icai_announcements": dict(last_ok="", last_count=0, last_item_date="", last_error_at="2026-12-02T09:00:00", last_error="403"),
        "cbdt_notifications": dict(last_ok="2026-12-02T09:00:00", last_count=2, last_item_date="", partial=True,
                                   last_error_at="2026-12-02T09:00:00", last_error="page 2: timeout")}
    try:
        h = api.source_health()
    finally:
        Store.source_state = real
    assert h["sebi_circulars"] == dict(state="ok", lastOk="2026-12-01T09:00:00", lastError="", lastErrorAt="", lastItem="2026-11-30", count=3)
    assert h["rbi_notifications"]["state"] == "error" and h["rbi_notifications"]["lastError"] == "timeout"
    assert h["icai_announcements"]["state"] == "error"
    assert sum(x["state"] == "never" for x in h.values()) == len(h) - 4
    assert (h["cbdt_notifications"]["state"], h["cbdt_notifications"]["lastError"]) == ("partial", "page 2: timeout")
    assert set(h) == set(api._by_id)


def test_bootstrap_source_notes():
    api, _ = make_api()
    api._sources[0].note = "Shows the last 20 items only"
    notes = [s["note"] for g in api.bootstrap()["groups"] for s in g["sources"]]
    assert "Shows the last 20 items only" in notes and all(isinstance(n, str) for n in notes)


def test_digest_preview():
    api, _ = make_api(SAMPLE, LATEST)
    p = api.digest_preview(D(-30), D(0), [], "all")
    assert p["total"] == 5 and sum(t["count"] for t in p["topics"]) == 5
    assert api.digest_preview(D(-30), D(0), ["RBI"], "all")["total"] == 1
    api.save_meta(U[2], ACTION, "", "")
    assert api.digest_preview(D(-30), D(0), [], "action")["total"] == 1
    # made from the register's own rows, which must give what the stored ones would and stay as they are
    from notified.digest import preview
    from notified.tagger import ensure_rules
    st = api._store()
    raw, user, cat = st.all_rows(), api._user_cols(st), api._catalog(st)
    st.close()
    before, day = repr(cat.rows), lambda n: date.fromisoformat(D(n))
    for only in ("all", "key", "action"):
        assert api.digest_preview(D(-30), D(0), [], only) == preview(raw, day(-30), day(0), None, only, user, ensure_rules(api._out()))
    assert repr(cat.rows) == before


# ---------------------------------------------------------------- fetching and the schedule

def fetch_with(api, result, **kw):
    """api.fetch with runner.run replaced; returns (events, notifications)."""
    events, notes = [], []

    class Tray:
        def notify(self, title, msg): notes.append((title, msg))
        def refresh(self): pass
        def stop(self): pass
    api._tray, api._emit = Tray(), lambda name, payload=None: events.append((name, payload))
    real = webapp.run

    def fake(*a, **k):
        if isinstance(result, Exception):
            raise result
        return result() if callable(result) else result
    webapp.run = fake
    try:
        kw.get("start", lambda: api.fetch(D(-7), **kw))()
        for _ in range(500):
            if not api._running:
                break
            time.sleep(0.01)
        assert not api._running
    finally:
        webapp.run = real
    return events, notes


def result(new=0, failed=False):
    return RunResult(Path("Notified_Tracker.xlsx"), new, new, 0, ["SEBI"] if failed else [], all_failed=failed)


def test_fetch_done_leads_with_watchlist():
    api, _ = make_api(SAMPLE, LATEST)
    api.set_setting("watchTerms", ["SA 600", "stock brokers"])  # the second matches an entry that isn't new
    events, notes = fetch_with(api, result(1), auto=True, asked=False)
    name, p = events[-1]
    assert name == "fetch:done" and p["watch"] == 1 and p["allFailed"] is False
    assert notes == [("Notified", "On your watchlist: Group audits: guidance on SA 600. 1 new update: ICAI 1")], notes
    assert api._s.last_auto_run


def test_only_one_fetch_at_a_time():
    api, _ = make_api()
    api._running = True
    assert api.fetch(D(-7)) is False


def test_failed_check_is_retried_then_reported_once():
    api, _ = make_api()
    s = api._s
    now = datetime.now()
    s.auto_check, s.auto_time, s.last_auto_run = "daily", f"{now:%H:%M}", (now - timedelta(days=2)).isoformat()
    before, all_notes = s.last_auto_run, []
    for n in range(1, 5):
        r = result(failed=True) if n % 2 else RuntimeError("disk full")
        events, notes = fetch_with(api, r, start=api._tick)
        assert events and api._attempts.count == n
        all_notes += notes
        assert fetch_with(api, r, start=api._tick) == ([], [])  # a minute later: wait
        if n < 4:
            assert "Trying again" in api._schedule_text()
            api._attempts.last -= timedelta(hours=3)
    assert s.last_auto_run == before and len(all_notes) == 1 and "didn't get through" in all_notes[0][0]
    api._attempts.last -= timedelta(hours=3)
    assert fetch_with(api, result(), start=api._tick) == ([], [])  # four tries is the day's limit
    assert "Next try" in api._schedule_text()
    again = webapp.Api()
    assert again._attempts.count == 4 and not again._attempts.tell_once()  # a restart doesn't reset it
    fetch_with(api, result())  # fetched by hand: settled
    assert s.last_auto_run != before and api._attempts.count == 0 and api._schedule_text().startswith("Next check")


def test_stop_and_the_schedule():
    def failed_once():
        api, _ = make_api()
        now = datetime.now()
        api._s.auto_check, api._s.auto_time = "daily", f"{now:%H:%M}"
        api._s.last_auto_run = (now - timedelta(days=2)).isoformat()
        fetch_with(api, result(failed=True), start=api._tick)
        return api, api._s.last_auto_run

    for failed in (True, False):  # allFailed is False when Stop came early
        def stopped(end):
            end()
            return result(failed=failed)
        api, before = failed_once()  # a fetch by hand, stopped: the check is still due
        fetch_with(api, lambda: stopped(api.cancel), auto=False)
        assert api._s.last_auto_run == before and api._attempts.count == 1 and "Trying again" in api._schedule_text()
        api, before = failed_once()  # the check itself, stopped: not again today
        fetch_with(api, lambda: stopped(api.cancel), auto=True, asked=False)
        assert api._s.last_auto_run > before and api._attempts.count == 0 and api._schedule_text().startswith("Next check")
        assert fetch_with(api, result(), start=api._tick) == ([], [])
        api, before = failed_once()  # cut short by quitting: still due at the next start
        fetch_with(api, lambda: stopped(api.quit), auto=True, asked=False)
        assert api._s.last_auto_run == before and api._attempts.count == 1


def test_closing_waits_for_a_save():
    """finish() is followed by os._exit: a note still on its way to the database would be lost without a word."""
    def note(api):
        return next(r for r in api.results(scope="all")["rows"] if r["uid"] == U[0])["notes"]
    for before_save, slow in ((0, 0.8), (0.1, 0)):  # under way when the window closes; sent as it closes
        api, _ = make_api(SAMPLE)
        read = api._user_cols
        api._user_cols = lambda st: (time.sleep(slow), read(st))[1]
        t = threading.Thread(target=lambda: (time.sleep(before_save), api.save_meta(U[0], None, None, "typed", None)))
        t.start()
        time.sleep(0.05 if slow else 0)
        api.finish(grace=0)
        done = not api._saves
        api._user_cols = read
        assert done and note(api) == "typed", (before_save, slow)
        t.join()
    api._saves = 1  # one that never ends
    t0 = time.monotonic()
    api.finish(grace=0, save_grace=0.5)
    assert time.monotonic() - t0 < 1.5
    api._saves = 0
    for name in ("save_meta", "save_meta_bulk", "dismiss_suggestion", "set_setting", "save_selection"):
        assert hasattr(getattr(api, name), "__wrapped__"), name
    assert inspect.getfullargspec(api.save_meta).args[1:] == ["uid", "status", "owner", "notes", "due", "notes_base"]


def test_note_changed_elsewhere_is_joined():
    api, out = make_api(SAMPLE)
    get = lambda: next(r for r in api.results(scope="all")["rows"] if r["uid"] == U[0])["notes"]  # noqa: E731
    assert api.save_meta(U[0], None, None, "base", None, "") is True
    st = Store(out / "history.db")
    st.set_user_meta(U[0], notes="from excel")
    st.close()
    assert api.save_meta(U[0], ACTION, None, "mine", None, "base") == {"notes": "from excel | mine"}
    assert get() == "from excel | mine"
    assert api.save_meta(U[0], None, None, "mine only", None, "from excel | mine ") is True and get() == "mine only"
    assert api.save_meta(U[0], None, None, "mine only", None, "older") is True   # stored is what we save
    assert api.save_meta(U[0], NOTED, None, None, None, "older") is True and get() == "mine only"
    assert api.save_meta(U[0], None, None, "", None, "older") == {"notes": "mine only"}  # cleared something else
    assert api.save_meta(U[0], None, None, "replaced", None) is True and get() == "replaced"  # no base: as before


def test_impossible_dates_are_refused():
    api, _ = make_api(SAMPLE)
    for since, word in (("0026-12-01", "0026"), ("1999-12-31", "1999"), (D(1), "future"), ("", "Enter")):
        events, _ = fetch_with(api, result(), start=lambda: api.fetch(since))
        assert [e[0] for e in events] == ["fetch:error"] and word in events[0][1], events
        p = api.digest_preview(since, D(0), [], "all")
        assert p["total"] == 0 and word in p["error"]
        r = api.make_digest(since, D(0), "", "", [])
        assert r["ok"] is False and word in r["error"]
    assert "0026" in api.make_digest(D(-7), "0026-12-01", "", "", [])["error"]
    assert "error" not in api.digest_preview(D(-30), D(30), [], "all")
    assert fetch_with(api, result(), start=lambda: api.fetch(D(0)))[0][-1][0] == "fetch:done"


def test_note_typed_just_before_closing():
    """The window waits until the page has sent it: afterwards it can't."""
    api, _ = make_api(SAMPLE)
    did = []

    class Window:
        def hide(self): did.append("hide")

        def evaluate_js(self, js):   # the page answers through another call, on another thread
            did.append(js)
            threading.Thread(target=lambda: (time.sleep(0.1), api.save_meta(U[0], None, None, "typed", None))).start()

        def destroy(self): did.append("destroy " + next(r for r in api.results(scope="all")["rows"] if r["uid"] == U[0])["notes"])
    api._window = Window()
    assert api.on_closing() is False and api.on_closing() is False   # a second click on X changes nothing
    t = time.monotonic()
    while len(did) < 3 and time.monotonic() - t < 5:
        time.sleep(0.01)
    assert did == ["hide", "flushDraft()", "destroy typed"] and api.on_closing() is True


def test_windows_may_shut_down():
    api, _ = make_api()

    class Closing(list):
        __iadd__ = lambda self, f: (self.append(f), self)[1]  # noqa: E731
    form = type("Form", (), {"FormClosing": Closing()})()
    api._window = type("Window", (), {"native": form})()
    api._heed_shutdown()
    for reason, cancel in (("WindowsShutDown", False), ("UserClosing", True)):
        args = type("Args", (), {"CloseReason": reason, "Cancel": True})()
        form.FormClosing[0](None, args)
        assert args.Cancel is cancel


def test_window_fits_the_screen():
    assert webapp._window_size(None) == webapp._window_size((1920, 1040)) == {"width": 1240, "height": 820, "min_size": (980, 640), "maximized": False}
    assert webapp._window_size((1093, 574)) == {"width": 1093, "height": 574, "min_size": (980, 574), "maximized": True}


def test_documents_moved_to_onedrive():
    from notified import paths
    home = Path(tempfile.mkdtemp())
    old, new, real = home / "Documents", home / "OneDrive" / "Documents", (paths._profile_documents, paths.documents)
    paths._profile_documents, paths.documents = lambda: old, lambda: new
    try:
        (new / "Work" / "Notified").mkdir(parents=True)
        old.mkdir()
        assert paths.default_output_dir() == new / "Notified"
        there = old / "Work" / "Notified"
        assert paths.moved(there) == there                                   # nothing there either
        (new / "Work" / "Notified" / "history.db").write_bytes(b"")
        assert paths.moved(there) == new / "Work" / "Notified"
        assert paths.moved(home / "Elsewhere") == home / "Elsewhere"
        s = runner.Settings(output_dir=str(there))
        s.save()
        assert runner.Settings.load().output_dir == str(new / "Work" / "Notified")
        there.mkdir(parents=True)
        (there / "history.db").write_bytes(b"")
        assert paths.moved(there) == there                                   # never away from data
        (old / "RegWatch").mkdir()
        (old / "RegWatch" / "history.db").write_bytes(b"")
        assert paths.default_output_dir() == old / "RegWatch"
    finally:
        paths._profile_documents, paths.documents = real
        (runner.config_dir() / "settings.json").unlink(missing_ok=True)


def test_unpacked_files_are_tidied():
    base = Path(tempfile.mkdtemp()) / "Notified-runtime"
    for n in ("_MEI1", "_MEI2", "_MEI3.old", "other"):
        (base / n).mkdir(parents=True)
        (base / n / "x.dll").write_bytes(b"")
    background.clear_unpacked(base / "_MEI1")
    assert len(list(base.iterdir())) == 4                # a copy that is just starting
    background.clear_unpacked(base / "_MEI1", now=time.time() + 90000)
    assert sorted(p.name for p in base.iterdir()) == ["_MEI1", "other"]


def test_first_notification_waits_for_the_icon():
    shown = []
    icon = type("Icon", (), {"visible": False, "notify": lambda self, m, t: shown.append((self.visible, t))})()
    tray = object.__new__(background.Tray)
    tray.icon = icon
    tray.notify("Five new updates", "x")
    time.sleep(0.15)
    assert not shown
    icon.visible = True
    t = time.monotonic()
    while not shown and time.monotonic() - t < 3:
        time.sleep(0.01)
    assert shown == [(True, "Five new updates")]


def test_quit_stops_a_running_fetch():
    api, _ = make_api()
    seen = []
    real = webapp.run

    def slow(*a, cancel, **k):
        while not cancel():
            time.sleep(0.01)
        time.sleep(0.1)  # still writing
        seen.append("written")
        return result()
    webapp.run = slow
    try:
        api.fetch(D(-7))
        api.quit()
        api.finish()
        assert seen == ["written"]
        for close in (api.quit, api.on_closing):
            api._cancel = api._quitting = False
            close()
            assert api._cancel
        while not api._quitting:   # on_closing first asks the page for an unsaved note
            time.sleep(0.01)
        api._running = True  # a source that never answers
        t = time.monotonic()
        api.finish(grace=0.2)
        assert time.monotonic() - t < 1
    finally:
        webapp.run = real


def test_last_run_in_the_future():
    """The clock was a year ahead during one check, then corrected."""
    now = datetime(2026, 12, 29, 10, 0)
    assert background.next_due("daily", "09:00", 0, datetime(2027, 12, 29, 9, 1), now) == datetime(2026, 12, 29, 9, 0)
    api, _ = make_api()
    api._s.last_auto_run = (datetime.now() + timedelta(days=300)).isoformat()
    since = []
    api.fetch = lambda d, **k: since.append(d)
    api._scheduled_fetch()
    assert since[0] < T.isoformat()


def test_check_now_failure_is_told_at_once():
    api, _ = make_api()
    _, notes = fetch_with(api, result(failed=True), auto=True, asked=True)
    assert len(notes) == 1 and api._attempts.count == 0 and not api._s.last_auto_run


def test_attempts_day_starts_at_the_scheduled_time():
    a = background.Attempts(Path(tempfile.mkdtemp()) / "a.json")
    t = datetime(2026, 12, 29, 9, 0)
    waits = []
    for _ in range(4):
        assert a.next_try("09:00", t) <= t
        a.start("09:00", t)
        waits.append(int((a.next_try("09:00", t) - t).total_seconds() // 60))
        t = a.next_try("09:00", t)
    assert waits[:3] == [15, 45, 120] and t == datetime(2026, 12, 30, 9, 0)
    night = datetime(2026, 12, 30, 2, 0)
    assert a.used_up("09:00", night) and not a.used_up("09:00", t)
    a._path.write_text("{broken")
    assert background.Attempts(a._path).count == 0


# ---------------------------------------------------------------- one instance (kernel32 faked)

class FakeKernel:
    """Named objects shared by several SingleInstance objects. Says nothing about real Windows."""
    def __init__(self): self.owner, self.err, self.set, self.reset, self.yields = None, 0, [], [], False
    def CreateMutexW(self, *_):
        self.err = 183 if self.owner else 0
        self.owner = self.owner or "first"
        return 1
    def CreateEventW(self, _a, _b, _c, name): return 2 if name.endswith("Show") else 3
    def SetEvent(self, h): self.set.append({2: "show", 3: "quit"}[h])
    def ResetEvent(self, h): self.reset.append({2: "show", 3: "quit"}[h])
    def WaitForSingleObject(self, *_): return 0x80 if self.yields else 0x102
    def AllowSetForegroundWindow(self, _): pass


def test_single_instance():
    def start(k, version, show=True):
        return background.SingleInstance(k, lambda: k.err).acquire(version, note, show)
    note = Path(tempfile.mkdtemp()) / "running.txt"
    k = FakeKernel()
    assert start(k, "0.6.0") and note.read_text() == "0.6.0" and k.set == []
    assert not start(k, "0.6.0") and k.set == ["show"]
    assert not start(k, "0.6.0", show=False) and k.set == ["show"]     # started with Windows: stay quiet
    assert not start(k, "0.5.9") and k.set == ["show", "show"]
    assert not start(k, "0.7.0") and k.set[-2:] == ["quit", "show"]    # the old one is still there: show it
    k.yields = True
    assert start(k, "0.10.0") and note.read_text() == "0.10.0"
    assert k.reset == ["quit"]  # or the new copy would read its own leftover request and close
    if sys.platform != "win32":
        inst = background.single_instance("0.6.0", note, True)
        inst.listen(lambda a: None)
        assert background.single_instance("0.6.0", note, True)


def test_old_copy_is_asked_to_quit():
    """Versions before 0.6 have no mutex, only a hidden window (the real window list needs Windows)."""
    old = (77, "Notified", "WindowsForms10.Window.8.app.0.1")
    others = [(os.getpid(), "Notified", old[2]), (5, "Notified", "CabinetWClass"), (6, "Other", old[2])]
    asked = []

    def gone(lists, answer=True):
        asked.clear()
        lists = iter(lists)
        return background.old_copy_gone(lambda: next(lists), lambda: asked.append(1) or answer)
    assert gone([others]) and not asked
    assert gone([[*others, old], [old], others]) and len(asked) == 2
    assert not gone([[old]], answer=False) and len(asked) == 1
    assert gone([[(77, "RegWatch", old[2])], []]) and len(asked) == 1
    assert gone([]) and not asked  # can't tell: start anyway


# ---------------------------------------------------------------- app updates, command line

def test_update_is_verified():
    body = b"MZ" + bytes(200_000)

    class R:
        headers = {}
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def raise_for_status(self): pass
        def iter_content(self, n): return [body[i:i + n] for i in range(0, len(body), n)]
    real, updater.requests.get = updater.requests.get, lambda *a, **k: R()
    try:
        def get(**kw):
            folder = Path(tempfile.mkdtemp())
            rel = updater.Release("9.9", "", "", "https://example.org/x.exe", **{"exe_size": len(body), **kw})
            try:
                return updater.download(rel, folder).read_bytes() == body
            except ValueError:
                assert list(folder.iterdir()) == []
                return False
        good = hashlib.sha256(body).hexdigest()
        assert get(digest="sha256:" + good) and get(digest="sha256:" + good.upper())
        assert get(digest="")  # older releases carry no digest
        assert not get(digest="sha256:" + "0" * 64) and not get(exe_size=5)
    finally:
        updater.requests.get = real


def test_cli_days():
    from notified import __main__ as cli_mod
    _, out = make_api()
    seen = []
    real, runner.run = runner.run, lambda since, *a, **k: seen.append(since) or result()
    try:
        s = Settings.load()
        for saved, args in ((-1, []), (30, ["--days", "-1"]), (-1, ["--days", "7"]), (14, [])):
            s.days = saved
            s.save()
            assert cli_mod.cli([*args, "--out", str(out)]) == 0
    finally:
        runner.run = real
    fy = background.fy_start(T)
    assert seen == [fy, fy, T - timedelta(days=7), T - timedelta(days=14)]
    assert background.fy_start(date(2027, 3, 31)) == date(2026, 4, 1) == background.fy_start(date(2026, 4, 1))


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
