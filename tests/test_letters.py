"""Tests for the reply and the request for papers: the model, Word, PDF and plain text. Every name and number is made up.
Run: python tests/test_letters.py  (no network, no window)"""
from __future__ import annotations

import base64
import copy
import io
import json
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

from docx import Document  # noqa: E402
from PIL import Image  # noqa: E402
from pypdf import PdfReader  # noqa: E402

from notified import letters as L  # noqa: E402
from notified.clients import Problem  # noqa: E402

TODAY = date(2026, 12, 30)
GSTIN = "27AAKFM1234C1ZO"
KIND = {"id": "asmt10", "name": "GST scrutiny notice", "area": "GST", "event": "gst_notice", "figures": "compare",
        "opening": "We refer to the notice {ref} dated {dated}. We have checked our books and submit the following.", "closing": []}


def logo() -> str:
    b = io.BytesIO()
    Image.new("RGB", (300, 100), (44, 67, 144)).save(b, "PNG")
    return "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()


def ctx(**more) -> dict:
    job = {"title": "Reply to GST notice, September 2026", "ref": "ZD271226012345X", "dated": "2026-12-28", "period": "September 2026",
           "to": "The Superintendent, Range IV,\nSample Division, Bhiwandi", "handler": "Asha Rao", "due": "2027-01-27",
           "points": [{"id": "a", "ask": "Why does the tax in GSTR-1 differ from GSTR-3B?", "amount": 184000,
                       "answer": "Credit notes raised in October were reported a month later.\n\nA statement is enclosed."},
                      {"id": "b", "ask": "Two invoices left out", "amount": None, "answer": ""}],
           "figures": {"shown": 996400, "paid": 812400, "claimed": None, "explained": [{"id": "x", "label": "October credit notes", "amount": 64000}],
                       "due_on": "2026-10-20", "pay_on": "2027-01-15", "rate": None, "use_interest": True}}
    out = {"job": job, "kind": KIND, "today": TODAY,
           "client": {"id": 1, "name": "Meera Textiles LLP", "type": "llp", "gstin": [GSTIN], "pan": "AAKFM1234C", "address": "Plot 18, Sample Industrial Estate\nBhiwandi 421302"},
           "firm": {"name": "Rao & Menon, Chartered Accountants", "address": "4 Sample Road, Mumbai 400001", "logo": logo()},
           "sums": {"difference": 184000, "explained": 64000, "left": 120000, "interest": {"amount": 5148, "days": 87}, "total": 125148},
           "papers": [{"id": 1, "name": "Notice", "source": "notice", "state": "in", "enclose": 0},
                      {"id": 2, "name": "Credit note statement", "source": "client", "state": "in", "enclose": 1},
                      {"id": 3, "name": "Sales register", "source": "client", "state": "want", "enclose": 1},
                      {"id": 4, "name": "GSTR-1 for September 2026", "source": "office", "state": "want", "enclose": 0},
                      {"id": 5, "name": "GSTR-3B for September 2026", "source": "office", "state": "in", "enclose": 1}]}
    out = copy.deepcopy(out)
    for k, v in more.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


def block(m, id_):
    return next((b for b in m["blocks"] if b["id"] == id_), None)


def said(m, id_):
    return L.text_of(block(m, id_))


def field(m, key):
    return next(f for f in m["fields"] if f["key"] == key)


def docx_text(path) -> str:
    return "\n".join(p.text for p in Document(str(path)).paragraphs)


def pdf_text(path) -> tuple[int, str]:
    with open(path, "rb") as f:
        r = PdfReader(f)
        return len(r.pages), "\n".join(p.extract_text() for p in r.pages)


def test_money_and_dates():
    for v, want in ((184000, "₹1,84,000"), (999, "₹999"), (1000, "₹1,000"), (12345678.5, "₹1,23,45,678.50"), ("1,84,000.00", "₹1,84,000"), (-5000, "-₹5,000"),
                    (0, "₹0"), ("about ten", "about ten"), (None, "")):
        assert L.money(v) == want, (v, L.money(v))
    assert L._show("date", "2026-12-28") == "28 December 2026" and L._show("date", "") == "" and L._show("date", "soon") == "soon"


def test_reply_model():
    m = L.build("reply", ctx(), {})
    json.dumps(m)
    ids = [b["id"] for b in m["blocks"]]
    assert ids == ["date", "to", "subject", "ids", "salute", "opening", "ask:a", "answer:a", "ask:b", "answer:b", "figures", "difference", "explained",
                   "part:x", "hear", "closing", "sign", "enclosed", "enc:2", "enc:5"], ids
    assert said(m, "subject") == "Subject: Reply to notice ZD271226012345X dated 28 December 2026 for September 2026"
    assert said(m, "ids") == f"GSTIN: {GSTIN}"
    assert said(m, "ask:a") == "1. Why does the tax in GSTR-1 differ from GSTR-3B? (₹1,84,000)"
    assert said(m, "difference") == "The notice points out a difference of ₹1,84,000, between ₹9,96,400 and ₹8,12,400."
    assert said(m, "part:x") == "October credit notes: ₹64,000" and not block(m, "left")
    # what is left can be read as agreeing to it: only when the user asks for it
    assert next(p for p in m["parts"] if p["key"] == "say_left")["on"] is False and said(L.build("reply", ctx(), LEFT), "left") == "This leaves ₹1,20,000."
    assert said(m, "answer:b") == "[Answer to point 2]"
    assert "[]" not in L.as_text(m)   # no closing text of its own
    assert m["missing"] == ["answer:b", "signatory", "position"], m["missing"]
    assert [b["n"] for b in m["blocks"] if b["id"].startswith("enc:")] == [1, 2] and said(m, "enc:2") == "Credit note statement"   # the one still awaited isn't promised
    assert m["head"] == {"name": "Meera Textiles LLP", "address": "Plot 18, Sample Industrial Estate\nBhiwandi 421302", "logo": False}
    for b in m["blocks"]:
        assert set(b) - {"n"} == {"id", "type", "auto", "text", "stale", "removed", "optional"}
        for s in b["auto"]:
            assert s["t"] and (not s.get("missing") or s["f"])
    assert {f["type"] for f in m["fields"]} <= {"text", "date", "money", "long"}


PAY, LEFT = {"parts": {"pay": True}}, {"parts": {"say_left": True}}


def test_never_admits_by_itself():
    m = L.build("reply", ctx(), {})   # a payment date is there, but only the interest was worked out with it
    assert not block(m, "pay") and "accept" not in L.as_text(m) and next(p for p in m["parts"] if p["key"] == "pay")["on"] is False
    assert said(L.build("reply", ctx(), PAY), "pay") == "We accept ₹1,20,000. It will be paid on 15 January 2027, with interest of ₹5,148."
    m = L.build("reply", ctx(job={"figures": {"shown": 996400, "paid": 812400, "pay_on": ""}}), {})
    assert not block(m, "pay") and "accept" not in L.as_text(m) and "admit" not in L.as_text(m).lower()
    on = L.build("reply", ctx(job={"figures": {"shown": 996400, "paid": 812400, "pay_on": ""}}), PAY)
    assert "pay_on" in on["missing"] and "[Payment date]" in said(on, "pay") and field(on, "pay_on")["missing"]
    past = L.build("reply", ctx(job={"figures": {"shown": 996400, "paid": 812400, "pay_on": "2026-12-20", "use_interest": False}}), PAY)
    assert said(past, "pay") == "We accept ₹1,20,000. It was paid on 20 December 2026."


def test_demand_none_and_all_explained():
    m = L.build("reply", ctx(kind={"figures": "demand"}, job={"figures": {"claimed": 256000}}, sums={"difference": 256000, "left": 256000, "interest": None}), {})
    assert said(m, "difference") == "The amount in the notice is ₹2,56,000." and not block(m, "left")
    m = L.build("reply", ctx(kind={"figures": "none"}), {})
    assert not block(m, "figures") and "shown" not in [f["key"] for f in m["fields"]]
    m = L.build("reply", ctx(sums={"difference": None, "left": None, "interest": None}, job={"figures": {}}), {})
    assert not block(m, "figures")
    m = L.build("reply", ctx(sums={"difference": 64000, "left": 0, "interest": None}), LEFT)
    assert said(m, "left") == "Nothing is left after this." and not block(m, "pay")
    m = L.build("reply", ctx(sums={"difference": 50000, "left": -14000, "interest": None}), PAY)   # more explained than was asked
    assert block(m, "explained") and not block(m, "left") and not block(m, "pay")
    for diff in (0, -312400):   # nothing to pay, or the two amounts are swapped: no odd sentence for the officer
        m = L.build("reply", ctx(sums={"difference": diff, "left": diff, "interest": None}), {})
        assert not block(m, "figures") and not block(m, "difference")


def test_identity():
    assert "gstin" in L.build("reply", ctx(client={"gstin": [GSTIN, "29AAKFM1234C1ZK"]}), {})["missing"]   # two states: nobody guesses which
    assert said(L.build("reply", ctx(client={"gstin": [GSTIN, "29AAKFM1234C1ZK"]}, gstin="29AAKFM1234C1ZK"), {}), "ids") == "GSTIN: 29AAKFM1234C1ZK"
    assert said(L.build("reply", ctx(kind={"area": "Income tax"}), {}), "ids") == "PAN: AAKFM1234C"
    assert said(L.build("reply", ctx(kind={"area": "TDS"}), {"fields": {"tan": "MUMM01234B"}}), "ids") == "TAN: MUMM01234B\nPAN: AAKFM1234C"
    m = L.build("reply", ctx(kind={"area": "Other"}, client={"gstin": [], "pan": ""}), {})
    assert not block(m, "ids") and "pan" not in m["missing"]


def test_fields_and_parts():
    m = L.build("reply", ctx(), {"fields": {"signatory": "Meera Shah", "position": "Designated Partner", "ref": "", "period": "", "difference": "200000"},
                                 "parts": {"hear": False, "time": True, "letterhead": False}})
    assert said(m, "sign") == "Yours faithfully,\nFor Meera Textiles LLP\n\n\nMeera Shah\nDesignated Partner"
    assert said(m, "subject") == "Subject: Reply to notice [Notice reference] dated 28 December 2026"   # emptied: blank, not the automatic one
    assert field(m, "ref")["missing"] and field(m, "ref")["auto"] == "ZD271226012345X" and not field(m, "period")["missing"]
    assert field(m, "difference")["differs"] and not field(m, "left")["differs"] and "₹2,00,000" in said(m, "difference")
    assert not block(m, "hear") and "more_time" in m["missing"] and m["head"]["name"] == "" and "address" not in [f["key"] for f in m["fields"]]
    assert "[More time until]" in said(m, "time")
    again = L.build("reply", ctx(), {"fields": {"ref": None}})
    assert field(again, "ref")["value"] == "ZD271226012345X" and "ref" not in again["missing"]


def test_edits():
    base = L._plain(block(L.build("reply", ctx(), PAY), "pay")["auto"])
    state = {**PAY, "edits": {"pay": {"text": "We have paid it under protest.", "base": base}, "closing": {"text": " ", "base": "x"}, "nothing": {"text": "a", "base": "b"}}}
    m = L.build("reply", ctx(), state)
    assert said(m, "pay") == "We have paid it under protest." and not block(m, "pay")["stale"]
    assert block(m, "closing")["removed"] and not block(m, "closing")["stale"] and "take this reply" not in L.as_text(m)
    changed = L.build("reply", ctx(sums={"left": 90000}), state)
    assert block(changed, "pay")["stale"] and said(changed, "pay") == "We have paid it under protest."
    # the date goes on by itself
    m = L.build("reply", ctx(), {"edits": {"date": {"text": "Mumbai, 30 December 2026", "base": "29 December 2026"}}})
    assert not block(m, "date")["stale"]
    # a blank that was left in an edited paragraph is still a blank; one written over is not
    m = L.build("reply", ctx(), {"edits": {"answer:b": {"text": "See [Answer to point 2]", "base": "[Answer to point 2]"}}})
    assert "answer:b" in m["missing"]
    m = L.build("reply", ctx(), {"edits": {"answer:b": {"text": "They are paid now.", "base": "[Answer to point 2]"}}})
    assert "answer:b" not in m["missing"]


def test_request():
    m = L.build("request", ctx(), {})
    assert [said(m, b["id"]) for b in m["blocks"] if b["type"] == "li"] == ["Sales register"]   # not what the office itself has to find
    assert field(m, "by")["value"] == "2027-01-06" and m["missing"] == [] and m["head"]["logo"] is True
    assert m["subject"] == "Papers needed: Reply to GST notice, September 2026"
    t = L.as_text(m)
    assert t.startswith("Dear Sir or Madam,\n\nWe are preparing the reply to notice ZD271226012345X dated 28 December 2026 for September 2026.")
    assert "1. Sales register" in t and t.endswith("Regards,\nAsha Rao\nRao & Menon, Chartered Accountants\n"), t
    assert field(L.build("request", ctx(job={"due": "2027-01-04"}), {}), "by")["value"] == "2027-01-01"
    assert field(L.build("request", ctx(job={"due": "2026-12-01"}), {}), "by")["value"] == "2026-12-31"   # never a day gone by
    assert "The reply is due" not in L.as_text(L.build("request", ctx(job={"due": "2026-12-01"}), {})) and "The reply was due on 1 December 2026" in L.as_text(L.build("request", ctx(job={"due": "2026-12-01"}), {}))
    assert "The reply was due on 1 December 2026" in L.as_text(L.build("time", ctx(job={"due": "2026-12-01"}), {})) and "was due" not in L.as_text(L.build("time", ctx(), {}))
    none = L.build("request", ctx(papers=[]), {})
    assert "papers" in none["missing"]
    try:
        L.build("poem", ctx(), {})
        raise AssertionError("no Problem")
    except Problem:
        pass
    for kind in ("reply", "request"):   # nothing known at all still makes a letter
        m = L.build(kind, {}, None)
        assert m["missing"] and "[Notice reference]" in L.as_text(m)


ODD = {"client": {"name": "मीरा वस्त्र उद्योग & " + "Extraordinarilylongname" * 6 + " Pvt Ltd", "address": "प्लॉट १८, भिवंडी\x07 \U0001F600"}, "job": {"ref": "A" * 140, "to": "अधीक्षक\x00\ud800"}}


def test_files():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        for n, (kind, c, state) in enumerate([("reply", ctx(), {}), ("request", ctx(), {}), ("reply", ctx(**ODD), {}), ("request", ctx(**ODD), {}), ("reply", {}, None),
                                              ("reply", ctx(), {"parts": {"letterhead": False}}), ("request", ctx(firm={"logo": "data:image/png;base64,AAAA"}), {})]):
            m = L.build(kind, c, state)
            w, p = L.write_docx(m, d / f"{n}.docx", firm=c.get("firm")), L.write_pdf(m, d / f"{n}.pdf", firm=c.get("firm"))
            words, (pages, printed) = docx_text(w), pdf_text(p)
            assert pages >= 1 and f"Page {pages} of {pages}" in printed
            for b in m["blocks"]:
                assert L.text_of(b).split("\n\n")[0].strip() in words, (n, b["id"])
            if n == 0:
                doc = Document(str(w))
                assert words.startswith("Meera Textiles LLP\nPlot 18") and "₹9,96,400" in words and doc.core_properties.author == "Meera Textiles LLP"
                assert "python-docx" not in doc.core_properties.comments and "PAGE" in doc.sections[0].footer._element.xml
                assert [r.text for q in doc.paragraphs for r in q.runs if r.font.highlight_color] == ["[Answer to point 2]", "[Signed by]", "[Position]"]
                assert "9,96,400" in printed and "[Answer to point 2]" in printed and GSTIN in printed
            if n == 1:
                assert len(Document(str(w)).inline_shapes) == 1 and "Rao & Menon" in words
                assert L.write_pdf(m, p).stat().st_size > 500   # also without the firm, and over an older one


def test_long_reply():
    c = ctx(job={"points": [{"id": str(i), "ask": f"Point about table {i} of the notice", "amount": 1000 * i, "answer": "\n\n".join(["The books were checked again for this. " * 12] * 3)} for i in range(1, 16)]})
    with tempfile.TemporaryDirectory() as d:
        m = L.build("reply", c, {})
        pages, printed = pdf_text(L.write_pdf(m, Path(d) / "r.pdf"))
        assert pages > 4 and all(f"Page {n} of {pages}" in printed for n in range(1, pages + 1))
        for i in range(1, 16):
            assert f"{i}. Point about table {i}" in printed
        sheets = printed.split("Page ")
        assert not any(s.strip().splitlines()[-1:] and ". Point about" in s.strip().splitlines()[-1] for s in sheets[:-1])   # no heading alone at the foot


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
