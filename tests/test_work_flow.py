"""A notice from the day it arrives to the reply, through the page's Api with the real notices.json and a PDF that is read
for real. Run: python tests/test_work_flow.py  (no network, no window)"""
from __future__ import annotations

import base64
import os
import sys
import tempfile
import zipfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

from docx import Document  # noqa: E402
from fpdf import FPDF  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from test_clients import Dialogs  # noqa: E402
from test_filings import bad, ok, shipped_api  # noqa: E402

from notified import noticeread as nr  # noqa: E402

T = date.today()
GSTIN = next("27AAKFM1234C1Z" + c for c in nr._DIGITS if nr.gstin_ok("27AAKFM1234C1Z" + c))
OTHER = next("27AABCK4321D1Z" + c for c in nr._DIGITS if nr.gstin_ok("27AABCK4321D1Z" + c))


def D(n: int) -> str:
    return (T + timedelta(days=n)).isoformat()


def said(n: int) -> str:
    return (T + timedelta(days=n)).strftime("%d/%m/%Y")


def pdf(*lines: str) -> str:
    p = FPDF()
    p.add_page()
    p.set_font("Helvetica", size=11)
    for line in lines:
        p.multi_cell(0, 6, line or " ", new_x="LMARGIN", new_y="NEXT")
    return base64.b64encode(bytes(p.output())).decode()


def asmt10(ref="ZD270000001234A", gstin=GSTIN, name="Meera Textiles LLP") -> str:
    return pdf("FORM GST ASMT-10", "[See rule 99(1)]", f"Reference No.: {ref}          Date: {said(-7)}", "To,", f"GSTIN: {gstin}", f"Name: {name}",
               "Address: Plot 18, Industrial Estate, Bhiwandi 421302", "Tax period: September 2025          F.Y.: 2025-26", "",
               "Notice for intimating discrepancies in the return after scrutiny", "",
               "This is to inform that during scrutiny of the return for the tax period referred to above, the following discrepancies have been noticed:",
               "Tax liability declared in GSTR-1          Rs. 9,96,400.00          Table 4A", "Tax paid as per GSTR-3B          Rs. 8,12,400.00          Table 3.1(a)",
               "Difference          Rs. 1,84,000.00",
               f"You are hereby directed to explain the reasons for the aforesaid discrepancies by {said(23)}. If no explanation is received by the aforesaid date, "
               "it will be presumed that you have nothing to say in the matter.", "", "Signature", "Name: S. Kulkarni", "Designation: Superintendent, Range IV, Bhiwandi Division")


def an_api():
    api = shipped_api()
    api.shown = []
    api._show_file = lambda p: api.shown.append(Path(p))
    cid = ok(api.save_client({"name": "Meera Textiles LLP", "type": "llp", "owner": "Asha", "gstin": [GSTIN], "address": "Plot 18, Industrial Estate\nBhiwandi 421302"}))["client"]["id"]
    return api, cid


def from_pdf(api, b64, name="Notice.pdf", **more) -> dict:
    """What the page does: the finds go into the form, and the form is sent."""
    r = ok(api.notice_drop(name, b64))
    g = {k: v for k, v in r["guess"].items() if k != "type"}
    return ok(api.start_job({**g, "token": r["token"], **more}))


def test_from_the_pdf_to_the_reply():
    api, cid = an_api()
    r = ok(api.notice_drop("asmt.pdf", asmt10()))
    assert r["guess"] == {"clientId": cid, "type": "", "kind": "gst_asmt_10", "ref": "ZD270000001234A", "dated": D(-7), "replyBy": D(23), "period": "September 2025",
                          "to": "Superintendent, Range IV, Bhiwandi Division", "asked": f"You are hereby directed to explain the reasons for the aforesaid discrepancies by {said(23)}.",
                          "amounts": {"shown": 996400, "paid": 812400, "claimed": 184000}, "points": [], "hearing": None, "amountChoices": []}
    job = from_pdf(api, asmt10())["job"]
    i = job["id"]
    assert (job["state"], job["step"], job["due"], job["handler"], job["sums"]["difference"]) == ("open", "read", D(23), "Asha", 184000)
    # it is on Today and on the client's page, as one date that belongs to the job
    home, page = ok(api.home()), ok(api.client(cid))
    assert home["workCount"] == 1 and [j["id"] for j in home["work"]] == [i] and [j["id"] for j in page["work"]] == [i]
    assert [(f["due"], f["period"]) for f in page["filings"] if f["jobId"] == i] == [(D(23), "ZD270000001234A")]

    # papers: one for a line of the list, one of its own; one is to be sent
    first = next(p for p in job["papers"] if p["source"] != "notice")
    job = ok(api.paper_drop(i, first["id"], "return sept.pdf", pdf("GSTR-1")))["job"]
    job = ok(api.paper_drop(i, None, "Credit notes.pdf", pdf("Credit notes")))["job"]
    job = ok(api.set_paper(first["id"], {"enclose": True}))["job"]
    wants = [p["name"] for p in job["papers"] if p["state"] == "want" and p["source"] == "client"]
    text = ok(api.request_text(i))["text"]
    assert wants and all(w in text for w in wants) and first["name"] not in text and GSTIN not in text

    # figures: 87 days at 18% on what is left
    due = date(T.year, T.month, 1) - timedelta(days=60)
    f = {**job["figures"], "explained": [{"label": "Credit notes of October", "amount": 40000}], "due_on": due.isoformat(), "pay_on": (due + timedelta(days=87)).isoformat()}
    job = ok(api.save_job(i, {"figures": f, "step": "figures"}))["job"]
    assert (job["sums"]["left"], job["sums"]["interest"]["days"], job["sums"]["interest"]["amount"]) == (144000, 87, 6178)

    # the reply
    ok(api.save_job(i, {"points": [{**p, "answer": "It comes from credit notes issued in October."} for p in job["points"]], "step": "reply"}))
    ok(api.save_letter(i, "reply", {"fields": {"signatory": "Meera Shah", "position": "Partner"}}))
    assert "This leaves" not in str(ok(api.letter(i, "reply"))["letter"]["blocks"])   # only when the user asks for it
    ok(api.save_letter(i, "reply", {"parts": {"say_left": True}}))
    letter = ok(api.letter(i, "reply"))["letter"]
    assert not letter["missing"], letter["missing"]
    left = next(b["id"] for b in letter["blocks"] if "This leaves" in "".join(s["t"] for s in b["auto"]))
    ok(api.save_letter(i, "reply", {"edits": {left: "This leaves ₹1,44,000, which we accept."}}))
    job = ok(api.save_job(i, {"figures": {**f, "explained": [{"label": "Credit notes of October", "amount": 44000}]}}))["job"]
    open_ = lambda j: [c["key"] for c in j["checks"] if not c["ok"]]  # noqa: E731
    assert open_(job) == ["stale", "papers", "saved", "read"]
    job = ok(api.save_letter(i, "reply", {"edits": {left: None}}))["job"]
    assert open_(job) == ["papers", "saved", "read"]
    job = ok(api.save_letter(i, "reply", {"fields": {"left": "5"}}))["job"]   # an amount typed over
    assert "stale" in open_(job)
    ok(api.save_letter(i, "reply", {"fields": {"left": None}}))
    for p in job["papers"]:
        if p["state"] == "want":
            ok(api.set_paper(p["id"], {"state": "na"}))
    got = ok(api.save_letter_file(i, "reply", "docx"))
    words = "\n".join(p.text for p in Document(got["path"]).paragraphs)
    assert "₹1,40,000" in words and "₹1,44,000" not in words and "[" not in words, words
    job = ok(api.save_job(i, {"checks": {"read": True}, "step": "check"}))["job"]
    assert open_(job) == []

    # out it goes
    pack = ok(api.reply_pack(i))
    names = sorted(p.name for p in Path(pack["path"]).iterdir())
    assert pack["count"] == 1 and names == [f"01 {first['name']}.pdf", "Reply.docx", "Reply.pdf"], names
    assert "1,40,000" in "".join(p.extract_text() for p in PdfReader(Path(pack["path"]) / "Reply.pdf").pages)
    assert "future" in bad(api.job_state(i, "replied", {"sentOn": D(1)}))
    job = ok(api.job_state(i, "replied", {"ack": "AA270000001", "sentOn": D(0)}))["job"]
    assert (job["state"], job["ack"], job["sentOn"], job["step"]) == ("replied", "AA270000001", D(0), "send")
    again = ok(api.job(i))["job"]
    assert again == job, "what was answered is what is stored"
    filing = next(f for f in ok(api.client(cid))["filings"] if f["jobId"] == i)
    assert (filing["state"], filing["ack"], filing["filedOn"]) == ("filed", "AA270000001", D(0)) and ok(api.home())["workCount"] == 0
    assert "Work already" in bad(api.start_job({"clientId": cid, "kind": "gst_asmt_10", "ref": "ZD 270000001234-A", "replyBy": D(9)}))


def test_more_time_reopen_close_delete():
    api, cid = an_api()
    i = from_pdf(api, asmt10())["job"]["id"]
    job = ok(api.set_job_due(i, D(40), "More time was granted"))["job"]
    assert job["due"] == D(40) and job["dueNote"].startswith("Was ") and job["dueNote"].endswith("More time was granted.")
    ok(api.job_state(i, "replied", {"ack": "AA1"}))
    ok(api.job_state(i, "closed"))
    job = ok(api.job_state(i, "open"))["job"]
    assert (job["state"], job["due"], job["ack"]) == ("open", D(40), "")
    before = ok(api.job(i))["job"]
    gone = ok(api.delete_job(i))
    assert Path(gone["kept"]).is_dir() and not ok(api.work())["jobs"] and not ok(api.client(cid))["events"]
    ok(api.undo(gone["undo"]))
    after = ok(api.job(i))["job"]
    assert {**after, "updated": ""} == {**before, "updated": ""}


def test_income_tax_scan_and_new_client():
    api, cid = an_api()
    job = from_pdf(api, pdf("INCOME TAX DEPARTMENT", "OFFICE OF THE ASSISTANT COMMISSIONER OF INCOME TAX, CIRCLE 3(1), PUNE", "To,", "MEERA TEXTILES LLP", f"PAN: {GSTIN[2:12]}",
                            f"Assessment Year: 2025-26          Date: {said(-10)}", "DIN & Notice No.: ITBA/AST/S/143(2)/2026-27/1069876543(1)", "",
                            "Notice under section 143(2) of the Income-tax Act, 1961", "", "The return of income has been selected for scrutiny.",
                            f"In view of the above, we would like to give you an opportunity to produce any evidence which you feel is necessary in support of the return on or before {said(8)}."))["job"]
    assert (job["clientId"], job["kind"], job["due"], job["period"]) == (cid, "it_143_2", D(8), "AY 2025-26") and "opportunity to produce" in job["asked"]
    assert "figures" not in [s["key"] for s in job["steps"]] and not [f for f in ok(api.letter(job["id"], "reply"))["letter"]["fields"] if f["type"] == "money"]

    empty = FPDF()
    empty.add_page()
    empty.rect(20, 20, 100, 100)
    r = ok(api.notice_drop("scan.pdf", base64.b64encode(bytes(empty.output())).decode()))
    assert r["read"]["scanned"] and not r["guess"]["clientId"]
    # amounts for which this kind of notice has no place are not kept where nobody sees them
    job = ok(api.start_job({"token": r["token"], "clientId": cid, "kind": "gst_drc_01", "ref": "S/1", "dated": D(-3), "replyBy": D(20), "amounts": {"shown": 9, "paid": 4, "claimed": "2,50,000"}}))["job"]
    assert job["sums"]["difference"] == 250000 and job["papers"][0]["file"]

    r = ok(api.notice_drop("new.pdf", asmt10("ZD270000005678B", OTHER, "Kaveri Finserv Private Limited")))
    assert r["guess"]["clientId"] is None and r["guess"]["type"] == "private" and r["read"]["found"]["name"] == "Kaveri Finserv Private Limited"
    new = ok(api.save_client({"name": r["read"]["found"]["name"], "type": r["guess"]["type"], "gstin": [r["read"]["found"]["gstin"]]}))["client"]
    job = from_pdf(api, asmt10("ZD270000005678B", OTHER, "Kaveri Finserv Private Limited"))["job"]
    assert job["clientId"] == new["id"] and new["pan"] == OTHER[2:12]


def test_from_an_event_and_the_pdf_later():
    api, cid = an_api()
    f = ok(api.add_event(cid, "gst_notice", D(12), {"ref": "EVT/55"}))["filings"][0]
    job = ok(api.start_job({"clientId": cid, "kind": "gst_asmt_10", "filingKey": f["key"], "replyBy": f["due"], "ref": "EVT/55"}))["job"]
    assert job["filingKey"] == f["key"] and len(ok(api.client(cid))["events"]) == 1
    # its PDF comes later: it is the notice, not one more paper to collect
    got = ok(api.paper_drop(job["id"], "notice", "scan 0012.pdf", pdf("x")))
    mine = [p for p in got["job"]["papers"] if p["source"] == "notice"]
    assert [p["file"] for p in mine] == ["Notice ASMT-10.pdf"] and got["job"]["papersWanted"] == job["papersWanted"]
    better = ok(api.paper_drop(job["id"], "notice", "better scan.pdf", pdf("y")))["job"]
    assert sum(p["source"] == "notice" for p in better["papers"]) == 1
    ok(api.set_filing(cid, f["key"], {"state": "filed", "ack": "ONE", "filedOn": D(0)}))   # from the calendar
    job = ok(api.job(job["id"]))["job"]
    assert (job["state"], job["ack"]) == ("replied", "ONE")


def test_backup_and_restore():
    api, _ = an_api()
    i = from_pdf(api, asmt10())["job"]["id"]
    ok(api.paper_drop(i, None, "Ledger.pdf", pdf("Ledger")))
    before, to = ok(api.job(i))["job"], Path(tempfile.mkdtemp()) / "all.zip"
    api._window = Dialogs(str(to))
    assert ok(api.backup_size())["files"] == 2 and ok(api.backup(True))["papers"] == 2
    with zipfile.ZipFile(to) as z:
        assert sum(n.startswith("Papers/") for n in z.namelist()) == 2
    folder = Path(before["folder"])
    ok(api.delete_job(i))
    for p in folder.iterdir():
        p.unlink()
    ok(api.restore(ok(api.restore_pick())["token"]))
    after = ok(api.job(i))["job"]
    assert after == before and all(p["status"] == "ok" for p in after["papers"] if p["file"]) and len(list(folder.iterdir())) == 2


def test_who_signs_is_typed_once():
    api = shipped_api()
    cid = ok(api.save_client({"name": "Meera Textiles LLP", "type": "llp", "gstin": [GSTIN]}))["client"]
    assert cid["facts"]["gst"] == "yes"      # a GSTIN answers the question
    assert ok(api.save_client({"id": cid["id"], "facts": {"gst": "no"}}))["client"]["facts"]["gst"] == "no"
    one, two = (ok(api.start_job({"clientId": cid["id"], "kind": "gst_asmt_10", "ref": r, "dated": D(-3), "replyBy": D(20)}))["job"]["id"] for r in ("A/1", "A/2"))
    ok(api.save_letter(one, "reply", {"fields": {"signatory": "Meera Shah", "position": "Designated partner"}}))
    got = {f["key"]: f["value"] for f in ok(api.letter(two, "reply"))["letter"]["fields"]}
    assert (got["signatory"], got["position"]) == ("Meera Shah", "Designated partner")
    ok(api.save_letter(two, "reply", {"fields": {"signatory": "Ravi Shah"}}))
    assert {f["key"]: f["value"] for f in ok(api.letter(one, "reply"))["letter"]["fields"]}["signatory"] == "Meera Shah"


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(len(tests), "passed")
