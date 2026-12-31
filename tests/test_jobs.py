"""Tests for jobs: notices, their dates in the calendar, papers, figures, letters and what a backup does with them.
Run: python tests/test_jobs.py  (no network, no window)"""
from __future__ import annotations

import base64
import hashlib
import inspect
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
import time
import zipfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

from test_clients import Dialogs  # noqa: E402
from test_filings import bad, client, make_api, ok, shipped_api  # noqa: E402

from notified import backup, clientapi, clients as cl, compliance, jobs, noticeread, papers  # noqa: E402
from notified.store import CLIENT_TABLES, Store  # noqa: E402

T = date.today()
GSTIN, PAN = "27AAPFU0939F1ZV", "AAPFU0939F"
NEW = ("jobs", "job_papers", "job_letters", "job_log")


def D(n: int) -> str:
    return (T + timedelta(days=n)).isoformat()


KINDS = [
    {"id": "scrutiny", "name": "GST scrutiny notice", "short": "GST scrutiny", "area": "GST", "event": "gst_notice", "forms": ["ASMT-10"], "reply_form": "ASMT-11",
     "portal": "https://www.gst.gov.in", "reply_days": 30, "figures": "compare", "interest": True, "points": ["Why do the returns differ?"],
     "papers": [{"name": "GSTR-3B for {period}", "source": "client"}, {"name": "Reconciliation", "source": "office"}], "confidence": "sure"},
    {"id": "defective", "name": "Defective return notice", "short": "Defective return", "area": "Income tax", "event": "it_return_notice", "extra": {"defective": True},
     "figures": "none", "points": ["What is the defect?"], "papers": []},
    {"id": "scrutiny_it", "name": "Income tax scrutiny", "short": "Scrutiny", "area": "Income tax", "event": "it_notice", "figures": "demand", "papers": [], "points": []},
    {"id": "other", "name": "Other notice", "short": "Notice", "area": "Other", "event": "", "figures": "demand", "papers": [], "points": []},
]
RATE = {"gst50_1": {"name": "Interest under section 50(1)", "rate": 18, "per": "year", "days": 365, "law": "CGST Act section 50(1)", "source": "https://example.org/50",
                    "checked": "2026-12-31", "confidence": "sure", "note": "An estimate."}}


def fake_notices(folder=None) -> dict:
    p = Path(tempfile.mkdtemp()) / "notices.json"
    p.write_text(json.dumps({"checked": "2026-12-31", "kinds": KINDS, "interest": RATE}), encoding="utf-8")
    return jobs.load_notices(p)


REAL = jobs.notices
FAKE = fake_notices()
jobs.notices = lambda: FAKE


def an_api(name="Alpha Tools Pvt Ltd", **more):
    api = shipped_api()
    api.shown = []
    api._show_file = lambda p: api.shown.append(Path(p))
    cid = ok(api.save_client({"name": name, "type": "private", "owner": "Ravi", "address": "12 MG Road\nPune", **more}))["client"]["id"]
    return api, cid


def a_job(api, cid, kind="scrutiny", ref="ZD2712260001", days=20, **more) -> dict:
    return ok(api.start_job({"clientId": cid, "kind": kind, "ref": ref, "dated": D(-5), "replyBy": D(days), "period": "2024-25", "to": "The Superintendent", **more}))


def rows(api, table, **where) -> list[dict]:
    st = api._data()
    try:
        return st.rows(table, **where)
    finally:
        st.close()


def everything(api) -> dict:
    """All client tables, and every paper with its contents."""
    return {**{t: rows(api, t) for t in CLIENT_TABLES}, "files": files(api)}


def files(api, removed=False) -> dict[str, bytes]:
    return {r: p.read_bytes() for r, p in papers.walk(api._out()) if removed or not r.startswith("Removed/")}


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


def drop(api, job_id, paper_id=None, name="bank.pdf", raw=b"%PDF one") -> dict:
    return ok(api.paper_drop(job_id, paper_id, name, b64(raw)))


def reading(**found):
    """What noticeread gives, whatever the PDF."""
    noticeread.read = lambda raw, clients, kinds, today: {"text": "x", "pages": 1, "scanned": False, "locked": False, "spans": [], "because": {}, "found": found}


READ = noticeread.read


# ---------------------------------------------------------------- sums

def test_figures():
    k = jobs.kind_of("scrutiny")
    f = {"shown": 184000, "paid": 64000, "due_on": "2026-10-20", "pay_on": "2027-01-15", "use_interest": True, "explained": []}
    s = jobs.figures(f, T, k)
    assert s["difference"] == s["left"] == 120000 and s["interest"]["days"] == 87 and s["interest"]["working"] == "₹1,20,000 × 18% × 87 days ÷ 365"
    assert s["interest"]["amount"] == 5148 and s["total"] == 125148 and s["interest"]["from"] == "2026-10-21" and s["interest"]["source"] and s["interest"]["estimate"] is True
    own = jobs.figures({**f, "rate": 24, "explained": [{"amount": 20000.5}, {"amount": None}]}, T, k)
    assert own["left"] == 99999.5 and own["interest"]["own"] and not own["interest"]["source"] and "₹99,999.50 × 24%" in own["interest"]["working"]
    assert jobs.figures({**f, "use_interest": False}, T, k)["interest"] is None and jobs.figures({**f, "pay_on": "2026-10-20"}, T, k)["interest"] is None
    assert jobs.figures(f, T, jobs.kind_of("other"))["interest"] is None and jobs.figures({**f, "rate": 12}, T, jobs.kind_of("other"))["interest"]["rate"] == 12
    assert jobs.figures({"shown": 5}, T, k)["difference"] is None and jobs.figures({}, T, k)["total"] is None and jobs.figures(None, T)["left"] is None
    assert jobs.figures({"claimed": 700}, T, k)["difference"] == 700 and jobs.figures({"shown": 0, "paid": 500}, T, k)["total"] == 0
    half = jobs.figures({"claimed": 365, "rate": 50, "due_on": D(-1), "pay_on": D(0), "use_interest": True}, T, k)   # 0.50 rounds up
    assert half["interest"]["amount"] == 1 and "1 day ÷" in half["interest"]["working"]
    for v, want in (("1,84,000", 184000), ("₹ 500.50", 500.5), ("Rs. 12,000/-", 12000), ("", None), (None, None), (0, 0), (0.1 + 0.2, .3)):
        assert jobs.number(v) == want, v
    for v in ("abc", True, -5, float("nan"), float("inf"), "1e99", [], "12 lakh"):
        try:
            jobs.number(v)
        except cl.Problem:
            continue
        raise AssertionError(v)
    assert [jobs.inr(n) for n in (0, 999, 1000, 100000, 12345678.5, -1500)] == ["₹0", "₹999", "₹1,000", "₹1,00,000", "₹1,23,45,678.50", "-₹1,500"]


def test_notices_file():
    for text in ("", "[]", "{", '{"kinds": 5}'):
        p = Path(tempfile.mkdtemp()) / "n.json"
        p.write_text(text)
        assert [k["id"] for k in jobs.load_notices(p)["kinds"]] == ["other"]
    assert [k["id"] for k in jobs.load_notices(Path("nowhere"))["kinds"]] == ["other"]
    assert jobs.kind_of("from a later version")["name"] == "Other notice"


# ---------------------------------------------------------------- clients

def test_gstin_and_pan():
    api, cid = an_api()
    c = ok(api.save_client({"id": cid, "gstin": " 27aapfu0939f1zv ,", "pan": ""}))["client"]
    assert c["gstin"] == [GSTIN] and c["pan"] == PAN and c["address"] == "12 MG Road\nPune"
    assert {**ok(api.save_client(ok(api.client(cid))["client"]))["client"], "updated": ""} == {**c, "updated": ""}
    for change, words in (({"gstin": ["27AAPFU0939F1ZW"]}, "GSTIN"), ({"gstin": "27AAPFU0939F1Z"}, "GSTIN"), ({"pan": "AAPFU093F"}, "PAN"), ({"pan": "ABCDE1234F"}, "belong together")):
        bad(api.save_client({"id": cid, **change}), words)
    assert ok(api.save_client({"id": cid, "industry": "Tools"}))["client"]["gstin"] == [GSTIN]
    assert ok(api.save_client({"id": cid, "gstin": [], "pan": ""}))["client"]["pan"] == ""
    digest = ok(api.client_digest_preview(cid, D(-30), D(0), ""))
    assert "gstin" not in json.dumps(digest).lower() and PAN not in json.dumps(digest)


# ---------------------------------------------------------------- a notice becomes a job

def test_start():
    api, cid = an_api()
    was = everything(api)
    r = a_job(api, cid)
    j = r["job"]
    assert (j["title"], j["due"], j["state"], j["step"], j["next"], j["handler"]) == ("GST scrutiny, 2024-25", D(20), "open", "read", "Read the notice.", "Ravi")
    assert [p["name"] for p in j["papers"]] == ["GSTR-3B for 2024-25", "Reconciliation"] and j["missingPapers"] == j["papersWanted"] == 2 and j["points"][0]["ask"]
    assert [s["key"] for s in j["steps"]] == ["read", "papers", "figures", "reply", "check", "send"] and not any(s["done"] for s in j["steps"])
    e = rows(api, "client_events")
    assert len(e) == 1 and e[0]["event_id"] == "gst_notice" and json.loads(e[0]["extra"]) == {"ref": "ZD2712260001"} and j["eventId"] == e[0]["id"]
    assert not any(D(20) in json.dumps(json.loads(x["data"])) for x in rows(api, "jobs"))       # the date stands in one place
    page = ok(api.client(cid))
    mine = [f for f in page["filings"] if f["jobId"] == j["id"]]
    assert len(mine) == 1 and mine[0]["due"] == D(20) and mine[0]["key"] == j["filingKey"] and [w["id"] for w in page["work"]] == [j["id"]]
    assert all("jobId" in f for f in page["filings"]) and page["events"][0]["filings"][0]["jobId"] == j["id"]
    h = ok(api.home())
    assert [w["id"] for w in h["work"]] == [j["id"]] and h["workCount"] == 1 and any(f["jobId"] == j["id"] for d in h["strip"] for f in d["filings"])
    assert any(f["jobId"] == j["id"] for f in ok(api.filings(D(0), D(30)))["filings"])
    w = ok(api.work())
    assert w["counts"] == {"open": 1, "replied": 0, "closed": 0, "late": 0} and ok(api.work("replied"))["jobs"] == [] and len(ok(api.work({"handler": "ravi"}))["jobs"]) == 1
    bad(api.start_job({"clientId": cid, "kind": "scrutiny", "ref": "zd-2712260001", "replyBy": D(9)}), "GST scrutiny, 2024-25")
    ok(api.undo(r["undo"]))
    assert everything(api) == was
    for data, words in (({}, "kind"), ({"kind": "scrutiny"}, "reply date"), ({"kind": "scrutiny", "replyBy": D(5)}, "client"), ({"kind": "scrutiny", "replyBy": D(500), "clientId": cid}, "year"),
                        ({"kind": "scrutiny", "replyBy": "soon", "clientId": cid}, "reply date"), ({"kind": "scrutiny", "replyBy": D(-9), "dated": D(-3), "clientId": cid}, "before"),
                        ({"kind": "scrutiny", "replyBy": D(9), "dated": D(3), "clientId": cid}, "future"), ({"kind": "scrutiny", "replyBy": D(9), "clientId": 99}, "no longer"),
                        ({"kind": "scrutiny", "replyBy": D(9), "clientId": cid, "token": "x"}, "PDF again"), ({"kind": "defective", "replyBy": D(9), "clientId": cid}, "date of the notice"), (None, "")):
        bad(api.start_job(data), words)
        assert everything(api) == was, data


def test_dates_counted_from_the_notice():
    """1.0 counts 15 days from a defective return notice; the date printed on the notice is the one that holds."""
    api, cid = an_api()
    j = a_job(api, cid, "defective", days=12)["job"]
    assert j["due"] == D(12) and [s["key"] for s in j["steps"]].count("figures") == 0
    e = rows(api, "client_events")[0]
    assert e["date"] == D(-5) and json.loads(e["extra"]) == {"defective": True, "ref": "ZD2712260001"} and rows(api, "filings_state")[0]["due_override"] == D(12)
    j = ok(api.save_job(j["id"], {"dated": D(-3), "ref": "CPC/1"}))["job"]     # correcting the notice doesn't move the reply
    assert j["due"] == D(12) and rows(api, "client_events")[0]["date"] == D(-3) and rows(api, "filings_state")[0]["due_override"] == ""
    # on the 1.0 screen the other answer turns it into another reply; the job goes along
    ok(api.edit_event(e["id"], D(-3), {"defective": False, "ref": "CPC/2"}))
    j = ok(api.job(j["id"]))["job"]
    assert j["filingKey"].endswith("|it_adjustment") and j["due"] == D(27) and j["ref"] == "CPC/2"
    same = a_job(api, cid, "defective", "X1", 10)["job"]
    assert not [s for s in rows(api, "filings_state") if s["filing_key"] == same["filingKey"]]        # nothing to record: it is the counted date


def test_a_closed_notice_follows_its_corrected_event():
    api, cid = an_api()
    f = ok(api.add_event(cid, "it_return_notice", D(-5), {"defective": False, "ref": "CPC/1"}))["filings"][0]
    j = ok(api.start_job({"clientId": cid, "kind": "defective", "filingKey": f["key"], "replyBy": D(20), "ref": "CPC/1"}))["job"]
    ok(api.job_state(j["id"], "closed"))
    was = everything(api)
    undo = ok(api.edit_event(j["eventId"], D(-5), {"defective": True, "ref": "CPC/1"}))["undo"]
    now = ok(api.job(j["id"]))["job"]
    assert now["filingKey"] not in ("", f["key"]) and (now["state"], now["due"]) == ("closed", D(20)) and now["eventId"] == j["eventId"], now
    ok(api.undo(undo))
    assert everything(api) == was
    ok(api.edit_event(j["eventId"], D(-5), {"defective": True, "ref": "CPC/1"}))
    assert ok(api.job_state(j["id"], "open"))["job"]["due"] == D(20)


def test_other_notice_is_a_date():
    api, cid = an_api()
    j = a_job(api, cid, "other", ref="", title="Labour office letter")["job"]
    m = rows(api, "client_manual")
    assert m[0]["name"] == "Labour office letter" and j["filingKey"] == f"manual:{m[0]['id']}" and j["due"] == D(20) and j["eventId"] is None
    ok(api.save_job(j["id"], {"title": "Letter of the labour office"}))
    assert rows(api, "client_manual")[0]["name"] == "Letter of the labour office"
    r = ok(api.delete_manual(cid, j["filingKey"]))
    assert not rows(api, "jobs") and not rows(api, "job_papers")
    ok(api.undo(r["undo"]))
    assert ok(api.job(j["id"]))["job"]["due"] == D(20)


def test_attach_to_a_filing_of_1_0():
    api, cid = an_api()
    e = ok(api.add_event(cid, "gst_notice", D(9), {"ref": "ZD9"}))
    key = e["filings"][0]["key"]
    assert e["filings"][0]["jobId"] is None
    was = everything(api)
    r = a_job(api, cid, ref="", days=11, filingKey=key)
    assert len(rows(api, "client_events")) == 1 and r["job"]["ref"] == "ZD9" and r["job"]["due"] == D(11) and r["job"]["filingKey"] == key
    bad(api.start_job({"clientId": cid, "kind": "scrutiny", "ref": "other", "replyBy": D(9), "filingKey": key}), "already")
    ok(api.undo(r["undo"]))
    now = everything(api)
    assert {k: now[k] for k in now if k != "filings_state"} == {k: was[k] for k in was if k != "filings_state"} and ok(api.client(cid))["events"][0]["filings"][0]["due"] == D(9)
    assert a_job(api, cid, ref="zd 9", days=9)["job"]["filingKey"] == key      # the same reference: the same notice, not a second date
    rule = next(f for f in ok(api.filings(D(0), D(400)))["filings"] if f["kind"] == "rule")
    bad(api.start_job({"clientId": cid, "kind": "scrutiny", "ref": "n", "replyBy": D(9), "filingKey": rule["key"]}), "not one for a notice")
    # one that had been filed already
    e = ok(api.add_event(cid, "it_notice", D(-9), {"ref": "I1"}))
    ok(api.set_filing(cid, e["filings"][0]["key"], {"state": "filed", "filedOn": D(-1), "ack": "A7"}))
    j = a_job(api, cid, "scrutiny_it", ref="I1", days=-9, dated=D(-20), filingKey=e["filings"][0]["key"])["job"]
    assert (j["state"], j["ack"], j["sentOn"]) == ("replied", "A7", D(-1))


# ---------------------------------------------------------------- one state, one date

def test_replied_from_either_side():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    i, key = j["id"], j["filingKey"]
    was = everything(api)
    r = ok(api.job_state(i, "replied", {"ack": "ARN5", "sentOn": D(-1)}))
    f = next(f for f in ok(api.client(cid))["filings"] if f["key"] == key)
    assert (r["job"]["state"], r["job"]["ack"], r["job"]["sentOn"]) == ("replied", "ARN5", D(-1)) == ("replied", f["ack"], f["filedOn"]) and f["state"] == "filed"
    assert "ARN5" not in rows(api, "jobs")[0]["data"]
    ok(api.undo(r["undo"]))
    assert everything(api) == was
    # 1.0's own buttons, one and many
    for do in (lambda c: api.set_filing(cid, key, c), lambda c: api.set_filings([{"clientId": cid, "key": key}], c)):
        r = ok(do({"state": "filed", "filedOn": D(0)}))
        assert ok(api.job(i))["job"]["state"] == "replied" == rows(api, "jobs")[0]["state"]
        ok(api.set_filing(cid, key, {"ack": "N1"}))       # typed right after, which 1.0 lets pass on undoing many
        again = ok(api.job(i))["job"]
        assert again["ack"] == "N1" and [x["text"] for x in again["log"]].count("Marked replied.") == 1
        ok(do({"state": "open"}))
        assert ok(api.job(i))["job"]["state"] == "open" == rows(api, "jobs")[0]["state"] and ok(api.job(i))["job"]["ack"] == ""
        st = api._data()
        st.db.execute("DELETE FROM job_log WHERE id>1")
        st.db.commit()
        st.close()
    r = ok(api.set_filings([{"clientId": cid, "key": key}], {"state": "filed"}))
    ok(api.set_filing(cid, key, {"ack": "N2"}))
    ok(api.undo(r["undo"]))
    assert ok(api.job(i))["job"]["state"] == "open" == rows(api, "jobs")[0]["state"]
    bad(api.job_state(i, "replied", {"sentOn": D(1)}), "future")
    bad(api.job_state(i, "won"), "open, replied or closed")
    ok(api.job_state(i, "replied"))
    closed = ok(api.job_state(i, "closed"))
    assert closed["job"]["state"] == "closed" and closed["job"]["sentOn"] == D(0) and closed["job"]["next"] == "Closed."
    ok(api.set_filing(cid, key, {"ack": "N3"}))
    assert ok(api.job(i))["job"]["state"] == "closed" and ok(api.job(i))["job"]["ack"] == "N3"
    ok(api.job_state(i, "open"))
    assert ok(api.job(i))["job"]["state"] == "open"
    ok(api.job_state(i, "closed"))       # without a reply: nothing goes on chasing the date
    assert next(f for f in ok(api.client(cid))["filings"] if f["key"] == key)["state"] == "na" and ok(api.home())["work"] == []
    ok(api.set_filing(cid, key, {"state": "open"}))
    assert ok(api.job(i))["job"]["state"] == "open" == rows(api, "jobs")[0]["state"]
    ok(api.set_filing(cid, key, {"state": "na", "reason": "Not ours"}))
    assert ok(api.work("closed"))["counts"]["closed"] == 1


def test_nothing_is_half_written():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    was, real = everything(api), Store._put_row

    def fails(self, table, key, row):
        if table == "job_log":
            raise sqlite3.OperationalError("disk full")
        return real(self, table, key, row)
    Store._put_row = fails
    try:
        bad(api.job_state(j["id"], "replied"))
        bad(api.set_filing(cid, j["filingKey"], {"state": "filed"}))
        bad(api.paper_drop(j["id"], j["papers"][0]["id"], "a.pdf", b64(b"x")))
        bad(api.start_job({"clientId": cid, "kind": "scrutiny", "ref": "Q", "replyBy": D(4)}))
        bad(api.save_letter_file(j["id"], "reply", "docx"))
    finally:
        Store._put_row = real
    assert everything(api) == was and files(api, True) == {}


def test_due_date_moves_in_one_place():
    api, cid = an_api()
    j = a_job(api, cid, days=-2, dated=D(-30))["job"]
    due = next(c for c in j["checks"] if c["key"] == "due")
    assert not due["ok"] and "more time" in due["sub"] and ok(api.work())["counts"]["late"] == 1
    r = ok(api.set_job_due(j["id"], D(15), "Asked on the portal"))
    assert r["job"]["due"] == D(15) and "Asked on the portal" in r["job"]["dueNote"] and next(c for c in r["job"]["checks"] if c["key"] == "due")["ok"]
    assert next(f for f in ok(api.client(cid))["filings"] if f["key"] == j["filingKey"])["due"] == D(15) and "moved to" in r["job"]["log"][0]["text"]
    bad(api.set_job_due(j["id"], D(15)), "already")
    bad(api.set_job_due(j["id"], ""), "reply date")
    ok(api.undo(r["undo"]))
    assert ok(api.job(j["id"]))["job"]["due"] == D(-2)
    ok(api.set_filing(cid, j["filingKey"], {"due": D(8)}))         # and from the 1.0 panel
    moved = ok(api.job(j["id"]))["job"]
    assert moved["due"] == D(8) and moved["dueWas"] == D(-2) and "Was " in moved["dueNote"]
    ok(api.time_asked(j["id"], D(20)))
    ok(api.set_filing(cid, j["filingKey"], {"due": D(12)}))        # the time that was asked for is given, in the calendar
    moved = ok(api.job(j["id"]))["job"]
    assert moved["timeAsked"] is None and moved["dueWas"] == D(8)
    ok(api.set_filing(cid, j["filingKey"], {"due": D(8)}))
    assert ok(api.job(j["id"]))["job"]["dueNote"] == ""
    ok(api.edit_event(j["eventId"], D(6), {"ref": "NEW"}))
    assert (lambda x: (x["due"], x["ref"], x["dueNote"]))(ok(api.job(j["id"]))["job"]) == (D(6), "NEW", "")
    ok(api.job_state(j["id"], "replied"))
    bad(api.set_job_due(j["id"], D(20)), "open it again")


def test_deleting():
    api, cid = an_api()
    other = client(api, "Beta Foods Pvt Ltd")
    a_job(api, other, ref="B1")
    r0 = a_job(api, cid)
    j = drop(api, r0["job"]["id"], r0["job"]["papers"][0]["id"])["job"]
    ok(api.save_letter(j["id"], "reply", {"fields": {"to": "The Officer"}}))
    bad(api.undo(r0["undo"]), "changed since")
    was = everything(api)
    assert ok(api.client_record(cid)) == {"ok": True, "filed": 0, "events": 1, "dates": 0, "jobs": 1, "papers": 1}
    for do in (lambda: api.delete_job(j["id"]), lambda: api.delete_event(j["eventId"]), lambda: api.delete_client(cid)):
        r = ok(do())
        assert not any(rows(api, t, client_id=cid) for t in (*NEW, "client_events", "filings_state")) and len(rows(api, "jobs")) == 1
        assert files(api) == was["files"]          # what the client sent is never deleted
        bad(api.job(j["id"]), "no longer")
        ok(api.undo(r["undo"]))
        assert everything(api) == was
    r = ok(api.delete_job(j["id"]))
    assert Path(r["kept"]).is_dir() and r["filed"] is False
    again = a_job(api, cid)["job"]
    assert again["folder"] != j["folder"] and Path(again["folder"]).parent == Path(j["folder"]).parent     # not mixed with the files of the one deleted


# ---------------------------------------------------------------- papers

def test_papers():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    i, p = j["id"], j["papers"][0]["id"]
    r = drop(api, i, p, f"C:\\x\\{GSTIN}_3B.PDF", b"%PDF 1")
    row = r["job"]["papers"][0]
    assert (row["file"], row["state"], row["status"], row["size"]) == ("GSTR-3B for 2024-25.pdf", "in", "ok", 6) and r["job"]["missingPapers"] == 1
    path = Path(j["folder"]) / row["file"]
    assert path.read_bytes() == b"%PDF 1" and path.parent.parent.name == "Alpha Tools Pvt Ltd"
    ok(api.open_paper(p))
    assert api.shown == [path]
    # a better copy: the first one is kept, and undo brings it back
    r2 = drop(api, i, p, "again.xlsx", b"second")
    assert not path.exists() and files(api, True)["Removed/" + path.relative_to(papers.root(api._out())).as_posix()] == b"%PDF 1"
    ok(api.undo(r2["undo"]))
    assert path.read_bytes() == b"%PDF 1" and ok(api.job(i))["job"]["papers"][0]["status"] == "ok"
    # adding undone: the file is not deleted, only out of the way
    n = len(files(api, True))
    ok(api.undo(r["undo"]))
    assert not path.exists() and len(files(api, True)) == n and ok(api.job(i))["job"]["papers"][0]["state"] == "want"
    path_again = drop(api, i, p)["job"]["papers"][0]["file"]
    r = ok(api.delete_paper(p))
    assert files(api) == {} and len(r["job"]["papers"]) == 1
    drop(api, i, None, path_again)          # the name isn't given to another file, so it can come back
    ok(api.undo(r["undo"]))
    assert ok(api.job(i))["job"]["papers"][0]["status"] == "ok" and len(files(api)) == 2
    # loose files
    src = Path(tempfile.mkdtemp())
    for name in ("Bank statement.pdf", f"{PAN} ledger.xlsx"):
        (src / name).write_bytes(b"data " + name.encode())
    (src / "Bank statement.pdf").chmod(0o444)
    api._window = Dialogs(tuple(str(x) for x in sorted(src.iterdir())))
    r = ok(api.paper_pick(i))
    assert api._window.asked[0][1]["allow_multiple"] is True and len(list(src.iterdir())) == 2
    assert not any(PAN in f for f in files(api)) and {"Bank statement", "ledger"} <= {x["name"] for x in r["job"]["papers"]}
    ok(api.undo(r["undo"]))
    assert len(files(api)) == 2
    api._window = Dialogs(None)
    assert ok(api.paper_pick(i, p))["cancelled"]
    for call, words in ((lambda: api.paper_drop(i, None, "run.exe", b64(b"MZ")), "program"), (lambda: api.paper_drop(i, None, "a.pdf", "***"), "could not be read"),
                        (lambda: api.paper_drop(i, None, "a.pdf", ""), "empty"), (lambda: api.paper_drop(i, 999, "a.pdf", b64(b"x")), "no longer"), (lambda: api.paper_drop(999, None, "a.pdf", b64(b"x")), "no longer"),
                        (lambda: api.set_paper(p, {"state": "want"}), "file first"), (lambda: api.set_paper(p, {"state": "lost"}), "awaited"), (lambda: api.set_paper(p, {"name": " "}), "name"),
                        (lambda: api.add_paper(i, {}), "which paper"), (lambda: api.open_paper(j["papers"][1]["id"]), "no file")):
        bad(call(), words)
    r = ok(api.set_paper(j["papers"][1]["id"], {"state": "na", "enclose": True}))
    assert r["job"]["missingPapers"] == 0
    assert ok(api.add_paper(i, {"name": "E-way bills", "source": "office"}))["job"]["papers"][-1]["state"] == "want"


def test_files_changed_outside():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    i, p = j["id"], j["papers"][0]["id"]
    row = drop(api, i, p, raw=b"12345678")["job"]["papers"][0]
    path = Path(j["folder"]) / row["file"]
    status = lambda: ok(api.job(i))["job"]["papers"][0]["status"]  # noqa: E731
    path.write_bytes(b"87654321")
    os.utime(path, (1, 1))
    assert status() == "changed"
    path.write_bytes(b"12345678")
    assert status() == "ok"
    shutil.rmtree(papers.root(api._out()))
    assert status() == "missing"
    bad(api.open_paper(p), "not in its folder")
    r = ok(api.delete_paper(p))            # nothing to move, and nothing to bring back
    ok(api.undo(r["undo"]))
    assert status() == "missing"
    ok(api.open_job_folder(i))
    assert api.shown[-1] == Path(j["folder"]) and api.shown[-1].is_dir()
    r = drop(api, i, p)["job"]["papers"]
    assert r[0]["status"] == "ok", r
    ok(api.home())


def test_a_paper_open_in_another_program():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    p = j["papers"][0]["id"]
    r = drop(api, j["id"], p)
    was, real = everything(api), os.rename

    def held(a, b, **k):
        if "Removed" in str(b):
            raise PermissionError(13, "in use", str(a))
        return real(a, b, **k)
    os.rename = held
    try:
        bad(api.delete_paper(p), "open in another program")
        bad(api.paper_drop(j["id"], p, "new.pdf", b64(b"new")), "open in another program")
        bad(api.undo(r["undo"]), "open in another program")
        assert everything(api) == was
    finally:
        os.rename = real
    ok(api.undo(r["undo"]))      # and once it is closed there, it can be undone after all
    assert files(api) == {}


def test_names_that_collide():
    long = "Shree Ganesh Traders and Manufacturers of Pune"
    api, a = an_api(long + " North")
    b = ok(api.save_client({"name": long + " South", "type": "private"}))
    b = b["client"]["id"]
    folders = [a_job(api, c, ref=ref, title=t)["job"]["folder"] for c, ref, t in ((a, "1", "Notice?"), (a, "2", "Notice*"), (b, "3", "notice"), (b, "4", "CON"), (a, "5", "..\\..\\up"))]
    assert len({f.casefold() for f in folders}) == 5 and Path(folders[0]).parent == Path(folders[1]).parent == Path(folders[4]).parent != Path(folders[2]).parent
    assert all(Path(f).resolve().is_relative_to(papers.root(api._out()).resolve()) for f in folders)
    ok(api.save_client({"id": a, "name": "New Name Ltd"}))
    assert Path(a_job(api, a, ref="6")["job"]["folder"]).parent == Path(folders[0]).parent      # a client keeps its folder
    removed = ok(api.save_client({"name": "Removed", "type": "other"}))["client"]["id"]
    assert Path(a_job(api, removed, ref="7")["job"]["folder"]).parent.name != "Removed"
    s = papers.safe
    assert [s(x) for x in ("a<b>c", "nul.txt", "com1", " .x. ", "", "a\u202efdp.exe", "tab\tb", "LPT¹")] == ["a-b-c", "Paper nul.txt", "Paper com1", "x", "Paper", "afdp.exe", "tab b", "Paper LPT¹"]
    assert len(s("क" * 500)) == papers.MAX_NAME and papers.split("a.tar.GZ") == ("a.tar", ".gz") and papers.split("dir/no ext") == ("no ext", "")


def test_long_paths():
    api, cid = an_api("Very " * 30 + "Long Name Ltd")
    deep = Path(tempfile.mkdtemp())
    deep = deep / ("d" * (120 - len(str(deep))))
    ok(api.use_folder(str(deep), True))
    j = a_job(api, cid, title="T" * 200)["job"]
    for n in range(3):
        drop(api, j["id"], None, "name " * 60 + ".pdf", b"%d" % n)
    got = [p for _, p in papers.walk(deep)]
    assert len(got) == 3 and max(len(str(p)) for p in got) <= papers.MAX_PATH - len("Removed/")
    far = Path(tempfile.mkdtemp())
    far = far / ("e" * (200 - len(str(far))))
    ok(api.use_folder(str(far)))
    cid = client(api, "Short Ltd")
    bad(api.start_job({"clientId": cid, "kind": "scrutiny", "ref": "x", "replyBy": D(4)}), "too long")
    assert not rows(api, "jobs")


def test_paths_cannot_leave_papers():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    p = j["papers"][0]["id"]
    drop(api, j["id"], p)
    outside = api._out() / "secret.txt"
    outside.write_text("s")
    link = papers.root(api._out()) / "link"
    try:
        link.symlink_to(api._out(), target_is_directory=True)
    except OSError:      # Windows without the right to make links
        link = None
    for rel in ("../secret.txt", "..\\secret.txt", str(outside), "C:/secret.txt", "a/../../secret.txt", "a//b", "con/x", "x.", *(["link/secret.txt"] if link else [])):
        assert "link" in rel or not papers.good(rel), rel
        st = api._data()
        st.db.execute("UPDATE job_papers SET file=? WHERE id=?", (rel, p))
        st.db.commit()
        st.close()
        assert ok(api.job(j["id"]))["job"]["papers"][0]["status"] == "missing"
        bad(api.open_paper(p))
        bad(api.delete_paper(p))
        assert outside.exists()
    assert not any("secret" in r for r, _ in papers.walk(api._out()))
    if link:
        link.unlink()


# ---------------------------------------------------------------- reading a notice

def test_notice_to_job():
    api, cid = an_api()
    raw = b"%PDF-1.4 notice"
    reading(kind="scrutiny", clientId=cid, ref="ZD5", dated=D(-2), reply_by=D(28), period="April 2024", to="Officer", asked="Explain.", amounts={"shown": 500, "paid": 200}, gstin=GSTIN, pan=PAN)
    try:
        r = ok(api.notice_drop(f"{GSTIN}.pdf", "data:application/pdf;base64," + b64(raw)))
        g = r["guess"]
        assert g == {"clientId": cid, "type": "", "kind": "scrutiny", "ref": "ZD5", "dated": D(-2), "replyBy": D(28), "period": "April 2024", "to": "Officer", "asked": "Explain.", "amounts": {"shown": 500, "paid": 200}, "points": [], "hearing": None, "amountChoices": []}
        was = everything(api)
        s = ok(api.start_job({**g, "token": r["token"], "rememberId": True}))
        j = s["job"]
        assert j["papers"][0]["source"] == "notice" and j["papers"][0]["file"] == f"Notice ASMT-10 {D(-2)}.pdf" and list(files(api).values()) == [raw] and j["papersWanted"] == 2
        assert (lambda c: (c["gstin"], c["pan"]))(ok(api.client(cid))["client"]) == ([GSTIN], PAN) and j["figures"]["shown"] == 500 and j["sums"]["difference"] == 300
        assert not any(GSTIN in f or PAN in f for f in files(api))
        bad(api.start_job({**g, "ref": "ZD6", "token": r["token"]}), "PDF again")        # clicked twice
        ok(api.undo(s["undo"]))
        now = everything(api)
        assert files(api) == {} and len(files(api, True)) == 1 and {**now, "files": 0} == {**was, "files": 0}
        for _ in range(6):
            last = ok(api.notice_drop("a.pdf", b64(raw)))["token"]
        assert len(api._notices) == 4 and last in api._notices
        path = Path(tempfile.mkdtemp()) / "n.pdf"
        path.write_bytes(raw)
        api._window = Dialogs((str(path),))
        assert ok(api.notice_pick())["name"] == "n.pdf"
        api._window = Dialogs(None)
        assert ok(api.notice_pick())["cancelled"]
        noticeread.read = lambda *a: 1 / 0          # the form still opens, empty
        assert ok(api.notice_drop("a.pdf", b64(raw)))["guess"]["ref"] == ""
        # numbers of somebody else don't get into the client
        reading(gstin="29AAGCB7383J1Z4", pan="AAGCB7383J")
        ok(api.save_client({"id": cid, "pan": PAN, "gstin": GSTIN}))
        t = ok(api.notice_drop("a.pdf", b64(raw)))["token"]
        ok(api.start_job({"token": t, "clientId": cid, "kind": "other", "replyBy": D(3), "rememberId": True}))
        assert ok(api.client(cid))["client"]["gstin"] == [GSTIN]
    finally:
        noticeread.read = READ
    bad(api.notice_drop("a.pdf", b64(b"hello")))
    bad(api.notice_drop("a.pdf", "A" * (41 << 20) * 2), "40 MB")


# ---------------------------------------------------------------- saving, letters, checks

def test_save_job():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    i, point = j["id"], j["points"][0]
    r = ok(api.save_job(i, {"points": [{**point, "answer": "Timing."}, {"ask": "And this?", "amount": "1,000"}], "notes": "a\r\nb", "step": "reply", "figures": {"shown": "1,84,000", "paid": 64000}}))
    n = r["job"]
    assert n["points"][0]["id"] == point["id"] and n["points"][1]["amount"] == 1000 and n["points"][1]["id"] and n["notes"] == "a\nb" and n["sums"]["difference"] == 120000
    assert n["next"] == "Answer 1 point." and [s["done"] for s in n["steps"]] == [True] * 3 + [False] * 3
    assert ok(api.save_job(i, {"figures": {"pay_on": D(0)}}))["job"]["figures"]["shown"] == 184000
    was = everything(api)
    for change, words in (({}, "nothing"), ({"due": D(3)}, "nothing"), ({"step": "win"}, "step"), ({"title": ""}, "title"), ({"figures": {"shown": "x"}}, "amount shown"), ({"figures": {"rate": 180}}, "rate"),
                          ({"dated": "x"}, "date"), ({"points": "x"}, "points"), ({"checks": 1}, "")):
        bad(api.save_job(i, change), words)
    assert everything(api) == was
    ok(api.save_job(i, {"ref": "ZD-NEW"}))
    assert json.loads(rows(api, "client_events")[0]["extra"])["ref"] == "ZD-NEW"
    a_job(api, cid, ref="ZD-2")
    bad(api.save_job(i, {"ref": "zd2"}), "that reference")


def test_letters_and_checks():
    api, cid = an_api(gstin=GSTIN)
    j = a_job(api, cid)["job"]
    i = j["id"]
    state = lambda: {c["key"]: c["ok"] for c in ok(api.job(i))["job"]["checks"]}  # noqa: E731
    assert state() == {"points": False, "blanks": False, "stale": True, "papers": False, "due": True, "saved": False, "read": False}
    ok(api.save_job(i, {"points": [{**j["points"][0], "answer": "It is timing."}], "figures": {"shown": 500, "paid": 200}}))
    for p in j["papers"]:
        drop(api, i, p["id"], raw=p["name"].encode())
        ok(api.set_paper(p["id"], {"enclose": True}))
    r = ok(api.save_letter(i, "reply", {"fields": {"signatory": "A. Rao", "position": "Director"}}))
    assert r["letter"]["missing"] == [], r["letter"]["missing"]
    block = next(b for b in r["letter"]["blocks"] if b["id"] == "difference")
    r = ok(api.save_letter(i, "reply", {"edits": {"difference": {"text": "My own words."}, "gone": {"text": "x"}}}))
    assert next(b for b in r["letter"]["blocks"] if b["id"] == "difference")["text"] == "My own words." and block and state()["stale"]
    ok(api.save_job(i, {"checks": {"read": True}}))
    f = ok(api.save_letter_file(i, "reply", "docx"))
    assert Path(f["path"]).is_file() and api.shown[-1] == Path(f["path"]) and [x["current"] for x in f["letter"]["files"]] == [True]
    assert all(state().values()), state()
    assert ok(api.save_letter_file(i, "reply", "docx"))["name"] == "Reply (2).docx"
    ok(api.save_job(i, {"figures": {"paid": 100}}))
    assert [k for k, v in state().items() if not v] == ["stale"]      # the letter still says the same
    ok(api.save_job(i, {"points": [{**j["points"][0], "answer": "It is freight."}]}))
    assert [k for k, v in state().items() if not v] == ["stale", "saved", "read"]
    ok(api.save_letter(i, "reply", {"edits": {"difference": {"text": "My own words."}}}))      # kept as it is
    assert state()["stale"]
    r = ok(api.save_letter(i, "reply", {"edits": {"difference": None}, "parts": {"hear": False}}))
    assert next(b for b in r["letter"]["blocks"] if b["id"] == "difference")["text"] is None and not any(b["id"] == "hear" for b in r["letter"]["blocks"])
    pack = ok(api.reply_pack(i))
    assert sorted(p.name for p in Path(pack["path"]).iterdir()) == ["01 GSTR-3B for 2024-25.pdf", "02 Reconciliation.pdf", "Reply.docx", "Reply.pdf"] and pack["count"] == 2 and state()["saved"]
    assert ok(api.reply_pack(i))["path"].endswith("(2)")
    drop(api, i, j["papers"][0]["id"])
    (Path(j["folder"]) / ok(api.job(i))["job"]["papers"][0]["file"]).unlink()
    n = len(files(api))
    bad(api.reply_pack(i), "not in its folder")
    assert len(files(api)) == n
    t = ok(api.request_text(i))
    assert t["subject"] and "Alpha" not in t["subject"] and ok(api.letter(i, "request"))["letter"]["kind"] == "request"
    bad(api.letter(i, "poem"))
    bad(api.save_letter_file(i, "reply", "odt"))
    bad(api.save_letter(i, "reply", {"fields": 5}))
    # tomorrow the letter carries tomorrow's date, which is no change of the letter
    ctx_day, real = api._ctx, date
    ok(api.save_letter_file(i, "reply", "pdf"))
    api._ctx = lambda *a, **k: {**ctx_day(*a, **k), "today": real.today() + timedelta(days=1)}
    assert state()["saved"]


# ---------------------------------------------------------------- the rest of the app

def test_a_paragraph_is_never_cut_short():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    ok(api.save_letter(j["id"], "reply", {"edits": {"closing": "x" * 40000}}))
    bad(api.save_letter(j["id"], "reply", {"edits": {"closing": "x" * 40001}}), "too long")
    bad(api.save_letter(j["id"], "reply", {"edits": {"closing": {"text": "x" * 40001, "base": ""}}}), "too long")
    bad(api.save_letter(j["id"], "reply", {"fields": {"signatory": "x" * 20001}}), "too long")
    assert next(b for b in ok(api.letter(j["id"], "reply"))["letter"]["blocks"] if b["id"] == "closing")["text"] == "x" * 40000


def test_palette_and_options():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    ok(api.add_paper(j["id"], {"name": "Weighbridge slips"}))
    find = lambda q: [(h["kind"], h["id"], h["title"]) for h in ok(api.palette(q))["hits"] if h["kind"] == "job"]  # noqa: E731
    assert find("zd2712") == find("gst scrutiny") == [("job", j["id"], j["title"])] and find("weighbridge") == [("job", j["id"], "Weighbridge slips")] and find("zzz") == []
    o = ok(api.work_options())
    assert [k["id"] for k in o["kinds"]] == ["scrutiny", "defective", "scrutiny_it", "other"] and o["handlers"] == ["Ravi"] and [k["needsDated"] for k in o["kinds"]] == [False, True, False, False]
    for n in ("work_options notice_pick notice_drop start_job work job save_job set_job_due job_state delete_job add_paper set_paper delete_paper paper_pick paper_drop open_paper "
              "open_job_folder letter save_letter save_letter_file reply_pack request_text open_portal backup_size").split():
        assert callable(getattr(api, n)) and "a" not in inspect.signature(getattr(api, n)).parameters, n
        if n not in ("work_options", "notice_pick", "backup_size", "work"):
            args = [None] * len(inspect.signature(getattr(api, n)).parameters)
            bad(getattr(api, n)(*args))
    json.dumps([ok(api.job(j["id"])), ok(api.work()), o])


def test_real_notices():
    """Every kind that ships makes a job, a letter and a date."""
    real = REAL()
    assert len(real["kinds"]) > 15 and real["interest"], "notices.json is missing or broken"
    jobs.notices = REAL
    try:
        api, cid = an_api(gstin=GSTIN)
        for n, k in enumerate(real["kinds"]):
            j = ok(api.start_job({"clientId": cid, "kind": k["id"], "ref": f"R{n}x", "dated": D(-3), "replyBy": D(10), "period": "2024-25"}))["job"]
            assert j["due"] == D(10) and "{" not in json.dumps([p["name"] for p in j["papers"]]) and ok(api.letter(j["id"], "reply"))["letter"]["blocks"], k["id"]
            assert bool(j["eventId"]) == bool(k["event"]), k["id"]
        assert ok(api.work())["counts"]["open"] == len(real["kinds"])
    finally:
        jobs.notices = lambda: FAKE


def test_many_calls_at_once():
    """pywebview runs every call on a thread of its own."""
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    i, out = j["id"], []

    def run(fn):
        out.append(fn())
    calls = [lambda n=n: api.paper_drop(i, None, "same.pdf", b64(b"%d" % n)) for n in range(8)] + [lambda n=n: api.save_job(i, {"notes": str(n)}) for n in range(8)] + [lambda: api.job(i)] * 6 + [
        lambda: api.start_job({"clientId": cid, "kind": "scrutiny", "ref": "TWICE", "replyBy": D(3)})] * 3
    ts = [threading.Thread(target=run, args=(c,)) for c in calls]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum(not r["ok"] for r in out) == 2 and len(files(api)) == 8 and len(rows(api, "jobs")) == 2 and api._saves == 0
    assert all(p["status"] == "ok" for p in ok(api.job(i))["job"]["papers"] if p["file"])


def test_removing_a_paper_waits_until_it_is_read():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    paper = drop(api, j["id"])["job"]["papers"][-1]
    reading_it, real, papers._seen, held = threading.Event(), papers.sha, {}, []

    def slow(p):
        held.append(p)
        reading_it.set()
        time.sleep(0.3)
        held.pop()
        return real(p)
    rename = os.rename
    papers.sha, os.rename = slow, lambda a, b, **k: (_ for _ in ()).throw(PermissionError(13, "in use", str(a))) if held else rename(a, b, **k)
    try:
        t = threading.Thread(target=api.job, args=(j["id"],))
        t.start()
        reading_it.wait(5)
        ok(api.delete_paper(paper["id"]))
        t.join()
    finally:
        papers.sha, os.rename = real, rename


def test_closing_waits_for_a_paper():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    seen, real = [], papers.add
    papers.add = lambda *a: (seen.append(api._saves), real(*a))[1]
    try:
        drop(api, j["id"])
    finally:
        papers.add = real
    assert seen == [1]


# ---------------------------------------------------------------- backups

def save_to(api, papers_too=True) -> Path:
    api._window = Dialogs(str(Path(tempfile.mkdtemp()) / "b.zip"))
    r = ok(api.backup(papers_too))
    return Path(r["path"])


def restore(api, z) -> dict:
    api._window = Dialogs((str(z),))
    r = ok(api.restore_pick())
    return {**r["info"], **ok(api.restore(r["token"]))}


def test_backup_with_papers():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    a, b = (x["id"] for x in j["papers"])
    drop(api, j["id"], a, "a.pdf", b"first")
    drop(api, j["id"], b, "हिंदी.txt", b"text " * 500)
    size = ok(api.backup_size())
    assert size["papers"] == 2505 and size["files"] == 2 and size["data"] > 1000
    z, light, was = save_to(api), save_to(api, False), everything(api)
    with zipfile.ZipFile(z) as f:
        assert sum(n.startswith("Papers/") for n in f.namelist()) == 2 and json.loads(f.read("manifest.json"))["format"] == 2
    with zipfile.ZipFile(light) as f:
        assert not any(n.startswith("Papers/") for n in f.namelist())
    # one is edited, one is lost, one is new
    one, two = (papers.root(api._out()) / r["file"] for r in rows(api, "job_papers"))
    one.write_bytes(b"edited since")
    two.unlink()
    drop(api, j["id"], None, "later.pdf", b"later")
    got = restore(api, z)
    now = everything(api)
    assert got["papers"] == 2 and got["papersSize"] == 2505 and {t: now[t] for t in CLIENT_TABLES} == {t: was[t] for t in CLIENT_TABLES}
    assert all(p["status"] == "ok" for p in ok(api.job(j["id"]))["job"]["papers"])
    assert sorted(now["files"].values()) == sorted([b"first", b"text " * 500, b"edited since", b"later"])       # nothing was lost
    with zipfile.ZipFile(got["kept"]) as f:
        assert [f.read(n) for n in f.namelist() if n.startswith("Papers/")] == [b"edited since"]     # what was replaced, and no more
    n = files(api)
    restore(api, z)
    assert files(api) == n        # a second time adds nothing
    restore(api, light)
    assert files(api) == n
    # another PC, and another folder
    new = make_api()
    restore(new, z)
    clientapi.book = compliance.book
    assert ok(new.job(j["id"]))["job"]["papers"][0]["status"] == "ok" and len(files(new)) == 2
    folder = Path(tempfile.mkdtemp()) / "moved"
    (folder / "Papers").mkdir(parents=True)
    ok(api.use_folder(str(folder), True))
    assert files(api) == n and ok(api.job(j["id"]))["job"]["papers"][0]["status"] == "ok"


def test_back_to_before_the_restore():
    """The way back brings the edited paper to its line again, not only to the folder."""
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    drop(api, j["id"], j["papers"][1]["id"], "working.xlsx", b"v1 blank working")
    z, path = save_to(api), papers.root(api._out()) / rows(api, "job_papers")[1]["file"]
    path.write_bytes(b"v2: three weeks of work")
    got = restore(api, z)
    assert path.read_bytes() == b"v1 blank working" and b"v2: three weeks of work" in files(api).values()
    restore(api, got["kept"])
    assert path.read_bytes() == b"v2: three weeks of work" and b"v1 blank working" in files(api).values()


def test_names_that_only_python_takes_for_one():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    for name in ("Strasse.pdf", "Straße.pdf", "file.pdf", "ﬁle.pdf"):
        drop(api, j["id"], None, name, name.encode())
    was = files(api)
    assert len(was) == 4
    restore(api, save_to(api))
    assert files(api) == was
    twin = papers.root(api._out()) / j["title"]
    twin.mkdir()
    (twin / "a.txt").write_text("1")
    (twin / "A.txt").write_text("2")
    if len(list(twin.iterdir())) == 2:       # not on Windows
        api._window = Dialogs(str(Path(tempfile.mkdtemp()) / "b.zip"))
        bad(api.backup(True), "capital letters")


def test_restore_needs_room_only_for_what_is_missing():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    drop(api, j["id"], raw=b"x" * 5000)
    z, path = save_to(api), papers.root(api._out()) / rows(api, "job_papers")[-1]["file"]
    real = shutil.disk_usage
    shutil.disk_usage = lambda p: real(p)._replace(free=4000)
    try:
        assert restore(api, z)["papers"] == 1
        path.unlink()
        bad(api.restore(api._keep(api._restores, z)), "not enough room")
    finally:
        shutil.disk_usage = real


def test_papers_that_move_while_a_backup_runs():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    undo = drop(api, j["id"], None, "b.pdf", b"moved away")["undo"]
    drop(api, j["id"], None, "a.pdf", b"stays")
    real = backup._pack

    def pack(z, name, p):
        if p.name == "a.pdf":
            ok(api.undo(undo))
        return real(z, name, p)
    backup._pack = pack
    try:
        z = save_to(api)
    finally:
        backup._pack = real
    with zipfile.ZipFile(z) as f:
        got = sorted((n.split("/")[1], f.read(n)) for n in f.namelist() if n.startswith("Papers/"))
    assert [raw for _, raw in got] == [b"stays", b"moved away"] and got[1][0] == "Removed", got
    api._window = Dialogs((str(z),))
    assert ok(api.restore_pick())["info"]["papers"] == 2


def test_a_folder_with_a_path_too_long_for_the_papers():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    drop(api, j["id"], None, "n" * 100 + ".pdf", b"one")
    z, was = save_to(api), files(api)
    far = Path(tempfile.mkdtemp())
    far = far / ("e" * (180 - len(str(far))))
    bad(api.use_folder(str(far), True), "too long")
    assert files(api) == was and not (far / "Papers").exists()
    ok(api.use_folder(str(far)))
    bad(api.restore(api._keep(api._restores, z)), "too long")


def test_a_damaged_row_costs_only_itself():
    api, cid = an_api()
    one, two = a_job(api, cid)["job"], a_job(api, cid, ref="OTHER/2")["job"]
    ok(api.save_letter(one["id"], "reply", {"fields": {"signatory": "Meera Shah"}}))
    db = sqlite3.connect(api._out() / "history.db")
    db.execute("UPDATE jobs SET data=substr(data, 1, 40) WHERE id=?", (one["id"],))
    db.execute("UPDATE job_letters SET data='[1' WHERE job_id=?", (one["id"],))
    db.commit()
    db.close()
    assert len(ok(api.work())["jobs"]) == 2 and ok(api.home()) and ok(api.client(cid)) and ok(api.work_options()) and ok(api.palette("OTHER"))["hits"]
    assert ok(api.job(two["id"]))["job"]["ref"] == "OTHER/2"
    assert ok(api.job(one["id"]))["job"]["title"] == "GST scrutiny"
    ok(api.delete_job(one["id"]))
    assert [x["id"] for x in ok(api.work())["jobs"]] == [two["id"]]


def test_numbers_of_clients_stay_out_of_names_and_the_log():
    import logging
    from notified import __main__ as start
    for name in (f"{GSTIN}2025", f"PAN{PAN}", f"{PAN}AY2025", f"{PAN}2025", f"GSTIN{GSTIN}", f"GSTR3B_{GSTIN}_092025", f"x{GSTIN}x", f"{PAN.lower()}_x"):
        assert PAN.lower() not in papers.safe(name).lower(), name
    for name in ("Invoice1234A.pdf", "ITBA-AST-S-143(2)-2026-27-1070000001(1)", "SAMPLE1234FILE", "GSTR-1 for 2024-25"):
        assert papers.safe(name) == name
    try:
        open(f"/no such folder/{GSTIN}_092025.pdf", "rb")
    except OSError:
        said = start._Clean("%(message)s").format(logging.LogRecord("n", 40, "", 0, "notice_pick", (), sys.exc_info()))
    assert "FileNotFoundError" in said and "notice_pick" in said and PAN not in said


def test_restore_of_a_1_0_backup():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    drop(api, j["id"])
    z = save_to(api, False)
    old = Path(tempfile.mkdtemp()) / "old.zip"
    with zipfile.ZipFile(z) as src, zipfile.ZipFile(old, "w") as dst:
        for n in src.namelist():
            raw = src.read(n)
            if n == "manifest.json":
                m = {**json.loads(raw), "format": 1, "version": "1.0.0"}
                m.pop("papers")
                raw = json.dumps(m).encode()
            dst.writestr(n, raw)
    n = files(api)
    assert restore(api, old)["papers"] == 0 and files(api) == n


def test_bad_papers_in_a_backup():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    drop(api, j["id"], raw=b"good paper")
    z, was = save_to(api), everything(api)

    def rebuilt(change) -> Path:
        with zipfile.ZipFile(z) as f:
            entries = {n: f.read(n) for n in f.namelist()}
        m = json.loads(entries["manifest.json"])
        change(entries, m)
        entries["manifest.json"] = json.dumps(m).encode()
        p = Path(tempfile.mkdtemp()) / "bad.zip"
        with zipfile.ZipFile(p, "w") as f:
            for n, raw in entries.items():
                f.writestr(n, raw)
        return p

    def extra(name):
        def change(entries, m):
            entries[name] = b"evil"
            m["files"][name] = {"sha256": hashlib.sha256(b"evil").hexdigest(), "size": 4}
        return change
    paper = next(n for n in zipfile.ZipFile(z).namelist() if n.startswith("Papers/"))
    cases = [extra("Papers/" + n) for n in ("../evil.txt", "a/../../evil.txt", "/evil.txt", "C:/evil.txt", "a\\..\\..\\evil", "con", "nul.txt", "a:stream", "dir/", "x. ", "")] + [extra("papers/evil.txt"), extra(paper.upper().replace("PAPERS/", "Papers/"))]
    cases += [lambda e, m: e.update({paper: b"not the same"}), lambda e, m: e.pop(paper), lambda e, m: m["files"].pop(paper), lambda e, m: m["files"].update({paper: 5}), lambda e, m: m.update(format=3)]
    for n, change in enumerate(cases):
        bad_zip = rebuilt(change)
        api._window = Dialogs((str(bad_zip),))
        bad(api.restore_pick())
        bad(api.restore(api._keep(api._restores, bad_zip)))
        assert everything(api) == was, n
    assert not list(api._out().rglob("evil*")) and not list(api._out().parent.glob("evil*"))
    # a link in place of a folder leads out of Papers: refused, and nothing is written there
    away, top = Path(tempfile.mkdtemp()), papers.root(api._out())
    shutil.move(str(top / paper.split("/")[1]), str(away / "x"))
    try:
        (top / paper.split("/")[1]).symlink_to(away, target_is_directory=True)
    except OSError:
        return
    api._window = Dialogs((str(z),))
    bad(api.restore(ok(api.restore_pick())["token"]), "Papers folder")
    assert [p.name for p in away.iterdir()] == ["x"]


def test_restore_that_fails_takes_its_papers_away():
    api, cid = an_api()
    j = a_job(api, cid)["job"]
    drop(api, j["id"], raw=b"first")
    z = save_to(api)
    path = papers.root(api._out()) / rows(api, "job_papers")[-1]["file"]
    path.write_bytes(b"edited")
    was = everything(api)
    real, backup._fill = backup._fill, lambda *a: (_ for _ in ()).throw(sqlite3.OperationalError("disk full"))
    try:
        bad(api.restore(api._keep(api._restores, z)))
    finally:
        backup._fill = real
    assert everything(api) == was
    rename = os.rename
    os.rename = lambda a, b, **k: (_ for _ in ()).throw(PermissionError(13, "in use", str(a))) if "found here" in str(b) else rename(a, b, **k)
    try:
        bad(api.restore(api._keep(api._restores, z)), "in use by another program")
    finally:
        os.rename = rename
    assert everything(api) == was


# ---------------------------------------------------------------- with 1.0 on the same data

V1 = """
import sys, json
from notified import __version__, webapp
from notified.runner import Settings
s = Settings(); s.output_dir = sys.argv[1]; s.save()
api = webapp.Api()
cid, key, event, gone = int(sys.argv[2]), sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
def ok(r):
    assert r["ok"], r
    return r
n = len(ok(api.clients())["clients"])
ok(api.home()); ok(api.client(cid))
ok(api.set_filing(cid, key, {"state": "filed", "ack": "FROM1"}))
ok(api.delete_event(event))
ok(api.delete_client(gone))
api._window = type("W", (), {"create_file_dialog": lambda self, *a, **k: (sys.argv[6],)})()
print(json.dumps([__version__, n, api.restore_pick()]))
"""


def test_1_0_on_the_same_data():
    got = None
    for ref in ("b88d629", "release-1.0", "v1.0.0"):
        got = subprocess.run(["git", "archive", ref, "notified"], cwd=ROOT, capture_output=True)
        if got.returncode == 0:
            break
    if not got or got.returncode:
        print("    (skipped: the 1.0 code is not in this copy of the repository)")
        return
    old = Path(tempfile.mkdtemp())
    with tarfile.open(fileobj=io.BytesIO(got.stdout)) as t:
        t.extractall(old, filter="data")
    api, cid = an_api()
    gone = client(api, "Gone Pvt Ltd")
    a, b, c = a_job(api, cid, ref="A")["job"], a_job(api, cid, ref="B")["job"], a_job(api, gone, ref="C")["job"]
    drop(api, a["id"])
    z = save_to(api, False)
    env = {**os.environ, "LOCALAPPDATA": tempfile.mkdtemp(), "PYTHONPATH": str(old), "PYTHONUTF8": "1"}
    run = subprocess.run([sys.executable, "-c", V1, str(api._out()), str(cid), a["filingKey"], str(b["eventId"]), str(gone), str(z)], cwd=old, env=env, capture_output=True, text=True, timeout=120)
    assert run.returncode == 0, run.stderr
    version, n, restored = json.loads(run.stdout.splitlines()[-1])
    assert version == "1.0.0" and n == 2 and "newer Notified" in restored["error"]
    # what 1.0 did without knowing of jobs shows as it is now
    w = {j["id"]: j for j in ok(api.work())["jobs"]}
    assert set(w) == {a["id"], b["id"]} and (w[a["id"]]["state"], w[a["id"]]["ack"]) == ("replied", "FROM1")
    lost = w[b["id"]]
    assert lost["due"] == "" and lost["next"] == "Enter the reply date." and lost["filingKey"] == ""
    bad(api.job(c["id"]), "no longer")
    ok(api.job_state(a["id"], "open"))
    assert rows(api, "jobs", id=a["id"])[0]["state"] == "open"
    r = ok(api.job_state(b["id"], "replied", {"ack": "N", "sentOn": D(-1)}))
    assert (r["job"]["state"], r["job"]["ack"], r["job"]["sentOn"]) == ("replied", "N", D(-1))
    r = ok(api.set_job_due(b["id"], D(7)))
    assert r["job"]["due"] == D(7) and r["job"]["state"] == "open" and any(f["jobId"] == b["id"] for f in ok(api.client(cid))["filings"])
    ok(api.delete_job(b["id"]))
    shutil.rmtree(old, ignore_errors=True)


# ---------------------------------------------------------------- whose turn, papers asked for, a hearing, a second reader

def test_whose_turn_it_is():
    api, cid = an_api()
    i = a_job(api, cid)["job"]["id"]
    get = lambda: ok(api.job(i))["job"]  # noqa: E731
    step = lambda j, k: next(s for s in j["steps"] if s["key"] == k)  # noqa: E731
    j = ok(api.save_job(i, {"step": "papers"}))["job"]
    assert j["turn"]["who"] == "office" and step(j, "papers")["open"] == j["missingPapers"] == 2 and step(j, "papers")["say"] == "2 missing" and step(j, "check")["open"]
    was = everything(api)
    r = ok(api.papers_asked(i, None, D(3)))
    j = r["job"]
    p = next(x for x in j["papers"] if x["asked"])
    assert p["source"] == "client" and p["asked"] == {"on": D(0), "by": D(3), "first": D(0)} and j["asks"] == {"n": 1, "on": D(0), "last": D(0), "by": D(3), "late": False}
    assert j["turn"]["who"] == "office" and j["turn"]["text"] == "Collect 1 paper."   # one more is awaited from the office
    ok(api.undo(r["undo"]))
    assert everything(api) == was
    ok(api.set_paper(next(x["id"] for x in j["papers"] if x["source"] == "office"), {"state": "na"}))
    ok(api.papers_asked(i))   # by the day in the letter
    assert get()["turn"]["who"] == "client" and get()["asks"]["by"]
    # wanted by yesterday: remind them
    st = api._data()
    d = json.loads(st.rows("jobs", id=i)[0]["data"])
    d["asked_for"][str(p["id"])] = {"on": D(-9), "by": D(-1), "first": D(-9)}
    st.write_rows([("jobs", {"id": i}, {"data": json.dumps(d)})])
    st.close()
    j = get()
    assert j["turn"]["who"] == "office" and j["turn"]["late"] and "Remind" in j["turn"]["text"]
    assert "we asked you" in ok(api.request_text(i))["text"]
    ok(api.papers_asked(i, None, D(2)))
    assert next(x for x in get()["papers"] if x["asked"])["asked"] == {"on": D(0), "by": D(2), "first": D(-9)}
    bad(api.papers_asked(i, []), "awaited")
    # a paper that is in has not been asked for any more
    drop(api, i, p["id"])
    assert get()["asks"] is None and step(get(), "papers")["open"] == 0
    assert step(ok(api.save_job(i, {"points": [{"ask": "a", "answer": "x"}, {"ask": "b"}], "step": "reply"}))["job"], "reply")["open"]
    assert get()["turn"]["text"] == "Answer 1 point."


def test_the_step_follows_the_work():
    api, cid = an_api()
    i = a_job(api, cid)["job"]["id"]
    get = lambda: ok(api.job(i))["job"]  # noqa: E731
    assert get()["step"] == "read"
    r = ok(api.papers_asked(i))
    assert r["job"]["step"] == "papers" and r["job"]["steps"][0]["done"]
    ok(api.undo(r["undo"]))
    assert get()["step"] == "read"
    points = get()["points"]
    j = ok(api.save_job(i, {"points": [{**p, "answer": "x"} for p in points]}))["job"]
    assert j["step"] == "reply" and j["next"] == "Finish the reply."
    assert next(s for s in j["steps"] if s["key"] == "papers")["say"] == "2 missing"   # passed, not forgotten
    assert ok(api.review(i, "ask", {"to": "Mehta"}))["job"]["step"] == "check"
    assert ok(api.save_job(i, {"step": "send"}))["job"]["step"] == "send"


def test_what_is_typed_and_not_sent_off_is_kept():
    api, cid = an_api()
    i = a_job(api, cid)["job"]["id"]
    ok(api.save_job(i, {"drafts": {"to": "Mehta", "note": "The dates", "say": "", "ack": "AA1", "on": D(0), "other": "x"}}))
    assert ok(api.job(i))["job"]["drafts"] == {"to": "Mehta", "note": "The dates", "ack": "AA1", "on": D(0)}
    bad(api.save_job(i, {"drafts": "x"}), "nothing")
    r = ok(api.review(i, "ask", {"to": "Mehta", "note": "The dates"}))
    assert r["job"]["drafts"] == {"ack": "AA1", "on": D(0)}
    ok(api.save_job(i, {"drafts": {"say": "Add the challan", "ack": "AA1"}}))
    j = ok(api.review(i, "back", {"note": "Add the challan"}))["job"]
    assert j["drafts"] == {"ack": "AA1"} and j["review"]["note"] == "Add the challan"
    assert ok(api.job_state(i, "replied", {"ack": "AA1", "sentOn": D(0)}))["job"]["drafts"] == {}


def test_what_explains_an_amount_belongs_to_its_point():
    api, cid = an_api()
    i = a_job(api, cid)["job"]["id"]
    j = ok(api.save_job(i, {"figures": {"explained": [{"label": "Credit notes", "amount": 5, "point": "p1"}, {"label": "Rounding", "amount": 1, "point": None}]}}))["job"]
    assert [x.get("point") for x in j["figures"]["explained"]] == ["p1", None]


def test_papers_asked_for_together_with_one_added_later():
    api, cid = an_api()
    i = a_job(api, cid)["job"]["id"]
    for x in ok(api.job(i))["job"]["papers"]:
        if x["source"] == "office":
            ok(api.set_paper(x["id"], {"state": "na"}))
    ok(api.papers_asked(i, None, D(3)))
    ok(api.save_job(i, {"step": "papers"}))
    assert ok(api.job(i))["job"]["turn"]["who"] == "client"
    ok(api.add_paper(i, {"name": "Bank statement", "source": "client"}))
    j = ok(api.job(i))["job"]
    assert j["asks"]["n"] == 1 and j["missingPapers"] == 2 and j["turn"]["who"] == "office"
    st = api._data()   # asked for some days ago: the letter doesn't say so of the paper that came on the list later
    d = json.loads(st.rows("jobs", id=i)[0]["data"])
    for a in d["asked_for"].values():
        a.update(on=D(-4), first=D(-4))
    st.write_rows([("jobs", {"id": i}, {"data": json.dumps(d)})])
    st.close()
    text = ok(api.request_text(i))["text"]
    assert "we asked you for papers" in text and "Bank statement" in text and "not reached us" not in text


def test_a_hearing_is_in_the_calendar():
    api, cid = an_api()
    was = everything(api)
    s = a_job(api, cid, hearing={"on": D(9), "time": "11:30 AM"})
    i, h = s["job"]["id"], s["job"]["hearing"]
    dates = lambda: [f for f in ok(api.client(cid))["filings"] if f["manual"]]  # noqa: E731
    assert h["on"] == D(9) and h["time"] == "11:30 AM" and [(f["key"], f["due"]) for f in dates()] == [(h["key"], D(9))] and "Personal hearing at 11:30 AM" in dates()[0]["name"]
    ok(api.undo(s["undo"]))
    assert {**everything(api), "clients": 0} == {**was, "clients": 0}
    i = a_job(api, cid)["job"]["id"]
    assert ok(api.job(i))["job"]["hearing"] is None
    a = ok(api.set_hearing(i, D(9), "10:00"))
    b = ok(api.set_hearing(i, D(12), ""))
    assert b["job"]["hearing"]["on"] == D(12) and len(dates()) == 1 and dates()[0]["due"] == D(12)
    ok(api.undo(b["undo"]))
    assert ok(api.job(i))["job"]["hearing"]["on"] == D(9)
    off = ok(api.set_hearing(i, ""))
    assert off["job"]["hearing"] is None and dates() == []
    ok(api.undo(off["undo"]))
    ok(api.delete_manual(cid, ok(api.job(i))["job"]["hearing"]["key"]))   # deleted in the calendar
    assert ok(api.job(i))["job"]["hearing"] is None
    ok(api.set_hearing(i, D(5)))
    gone = ok(api.delete_job(i))
    assert dates() == []
    ok(api.undo(gone["undo"]))
    assert len(dates()) == 1 and a
    bad(api.set_hearing(i, "soon"), "hearing")
    named = ok(api.save_job(i, {"title": "Scrutiny for 2025-26"}))
    assert dates()[0]["name"].endswith(": Scrutiny for 2025-26")          # and it carries the name of its notice
    ok(api.undo(named["undo"]))
    assert not dates()[0]["name"].endswith("Scrutiny for 2025-26")


def test_a_hearing_goes_with_the_date_of_its_notice():
    for kind in ("scrutiny", "other"):
        api, cid = an_api()
        j = a_job(api, cid, kind, hearing={"on": D(9), "time": "11:30 AM"})["job"]
        was = everything(api)
        gone = ok(api.delete_event(j["eventId"]) if j["eventId"] else api.delete_manual(cid, j["filingKey"]))
        assert rows(api, "jobs") == rows(api, "client_manual") == rows(api, "filings_state") == []
        ok(api.undo(gone["undo"]))
        assert everything(api) == was


def test_a_second_reader():
    api, cid = an_api()
    i = a_job(api, cid)["job"]["id"]
    bad(api.review(i, "ask", {}), "who")
    bad(api.review(i, "seen"))
    r = ok(api.review(i, "ask", {"to": "Mehta"}))
    assert (lambda t: (t["who"], t["name"]))(r["job"]["turn"]) == ("reader", "Mehta")
    bad(api.review(i, "back", {"note": " "}), "changed")
    b = ok(api.review(i, "back", {"note": "Add the dates."}))["job"]
    assert b["turn"]["who"] == "office" and b["review"]["note"] == "Add the dates." and "Mehta" in b["turn"]["text"]
    assert ok(api.review(i, "seen"))["job"]["review"] is None
    ok(api.review(i, "ask", {"to": "Mehta"}))
    j = ok(api.review(i, "ok"))["job"]
    assert j["review"]["state"] == "ok" and not j["review"]["changed"] and next(c for c in j["checks"] if c["key"] == "read")["ok"]
    j = ok(api.save_job(i, {"points": [{"ask": "a", "answer": "changed since"}]}))["job"]
    assert j["review"]["changed"] and not next(c for c in j["checks"] if c["key"] == "read")["ok"]


def test_more_time_letter():
    api, cid = an_api()
    i = a_job(api, cid)["job"]["id"]
    m = ok(api.letter(i, "time"))["letter"]
    text = ok(api.request_text(i, "time"))
    assert "more_time" in m["missing"] and "still collecting" in text["text"] and not any(w in text["text"].lower() for w in ("accept", "admit", "liab"))
    ok(api.save_letter(i, "time", {"fields": {"more_time": D(40)}}))
    assert "[More time until]" not in ok(api.request_text(i, "time"))["text"]
    bad(api.time_asked(i, D(1)), "after")
    r = ok(api.time_asked(i, D(40)))
    assert r["job"]["timeAsked"] == {"until": D(40), "on": D(0)} and r["job"]["due"] == D(20)   # asked for, not given
    ok(api.undo(r["undo"]))
    assert ok(api.job(i))["job"]["timeAsked"] is None
    bad(api.letter(i, "nope"))


def test_several_papers_at_once():
    api, cid = an_api()
    i = a_job(api, cid)["job"]["id"]
    was = everything(api)
    r = ok(api.papers_drop(i, [{"name": "GSTR3B May.pdf", "b64": b64(b"%PDF a")}, {"name": "scan0001.pdf", "b64": b64(b"%PDF b")}]))
    by = {a["name"]: a for a in r["added"]}
    want = {p["name"]: p["id"] for p in r["job"]["papers"] if p["state"] == "want"}
    assert by["GSTR3B May"]["guess"] == next(v for k, v in want.items() if k.startswith("GSTR-3B")) and by["scan0001"]["guess"] is None
    before = everything(api)
    put = ok(api.place_papers(i, [{"file": by["GSTR3B May"]["id"], "paper": by["GSTR3B May"]["guess"]}, {"file": by["scan0001"]["id"], "paper": want["Reconciliation"]}]))
    assert put["job"]["missingPapers"] == 0 and len(put["job"]["papers"]) == 2 and all(p["state"] == "in" and p["status"] == "ok" for p in put["job"]["papers"])
    ok(api.undo(put["undo"]))
    assert everything(api) == before
    bad(api.place_papers(i, [{"file": by["scan0001"]["id"], "paper": 999}]), "no longer")
    bad(api.place_papers(i, []))
    ok(api.undo(r["undo"]))
    assert everything(api) == was
    bad(api.papers_drop(i, []))


def test_a_notice_dropped_on_the_papers():
    api, cid = an_api()
    i = a_job(api, cid, ref="ZD1")["job"]["id"]
    real, noticeread.like_a_notice = noticeread.like_a_notice, lambda raw: True
    reading(kind="scrutiny", clientId=cid, ref="ZD9", reply_by=D(9))
    try:
        r = ok(api.paper_peek(i, "n.pdf", b64(b"%PDF-1.4 x")))
        assert r["other"] and r["kindName"] == "GST scrutiny notice" and r["clientName"] == "Alpha Tools Pvt Ltd" and r["token"] in api._notices
        assert ok(api.start_job({**r["guess"], "token": r["token"]}))["job"]["ref"] == "ZD9"
        assert not ok(api.paper_peek(i, "n.pdf", b64(b"%PDF-1.4 x")))["other"]   # that one is in Work already
        assert not ok(api.paper_peek(i, "a.xlsx", b64(b"PK")))["other"] and len(ok(api.job(i))["job"]["papers"]) == 2
        waiting = ok(api.notice_drop("own.pdf", b64(b"%PDF-1.4 own")))["token"]
        reading(kind="scrutiny", clientId=cid, ref="ZD10", reply_by=D(9))
        for n in range(6):   # looking at papers never costs a form its PDF
            assert ok(api.paper_peek(i, f"{n}.pdf", b64(b"%PDF-1.4 x")))["other"]
        assert waiting in api._notices and len(api._notices) == 5
    finally:
        noticeread.read, noticeread.like_a_notice = READ, real


def test_points_from_the_notice():
    api, cid = an_api()
    j = a_job(api, cid, points=[{"ask": "Excess credit", "amount": 245600}, {"ask": " "}, {"ask": "Cancelled supplier"}])["job"]
    assert [(p["ask"], p["amount"]) for p in j["points"]] == [("Excess credit", 245600), ("Cancelled supplier", None)]


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    only = sys.argv[1:]
    for t in tests:
        if not only or t.__name__ in only:
            t()
            print("ok ", t.__name__)
    print(f"{len(tests)} passed")
