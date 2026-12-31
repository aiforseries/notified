"""Tests for reading a notice PDF. Every name and number in the samples is made up.
Run: python tests/test_noticeread.py  (no network, no window)"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()

from fpdf import FPDF  # noqa: E402

from notified import noticeread as nr  # noqa: E402
from notified.clients import Problem  # noqa: E402

TODAY = date(2026, 12, 30)
REAL = Path(nr.__file__).with_name("notices.json")


def k(id_, area, forms=(), sections=(), words=(), figures="none", interest=False):
    return {"id": id_, "area": area, "forms": list(forms), "sections": list(sections), "words": list(words), "figures": figures, "interest": interest}


KINDS = [
    k("asmt10", "GST", ["ASMT-10"], [], ["discrepancies in the return after scrutiny"], "compare"),
    k("drc01", "GST", ["DRC-01"], [], ["summary of show cause notice"], "demand", True),
    k("drc01a", "GST", ["DRC-01A"], [], [], "demand"),
    k("drc01b", "GST", ["DRC-01B"], [], ["difference in liability reported"], "compare"),
    k("drc01c", "GST", ["DRC-01C"], [], [], "compare"),
    k("scrutiny", "Income tax", [], ["143(2)"]),
    k("info", "Income tax", [], ["142(1)"]),
    k("reopen", "Income tax", [], ["148", "148A"]),
    k("defect", "Income tax", [], ["139(9)"], ["defective return"]),
    k("adjust", "Income tax", [], ["143(1)(a)"]),
    k("penalty", "Income tax", [], ["270A", "271"]),
    k("tds", "TDS", [], ["200A", "201(1)"], ["short deduction"], "demand"),
    k("other", "Other"),
]


def gstin(first14: str) -> str:
    return next(first14 + c for c in nr._DIGITS if nr.gstin_ok(first14 + c))


MEERA = gstin("27AAKFM1234C1Z")
MEERA_KA = gstin("29AAKFM1234C1Z")
OFFICE = gstin("27AAAGO0001A1Z")
SUPPLIER = gstin("24AABCS9876K1Z")
CLIENTS = [
    {"id": 1, "name": "Meera Textiles LLP", "gstin": [MEERA], "pan": "AAKFM1234C"},
    {"id": 2, "name": "Kaveri Finserv Pvt Ltd", "gstin": [], "pan": "AABCK4321D"},
    {"id": 3, "name": "Orchid Tools & Dies Ltd"},
    {"id": 4, "name": "Sample Supplies Pvt Ltd", "gstin": [SUPPLIER], "pan": "AABCS9876K"},
    {"id": 5, "name": "Rao Traders", "pan": "ABCPR1111K"},
    {"id": 6, "name": "Rao Transport", "pan": "ABCPR1111K"},
]


class Page:
    """Writes text at places on a page, in the order given, as portals do."""
    def __init__(self):
        self.pdf = FPDF(format="A4", unit="mm")
        self.pdf.set_auto_page_break(True, 15)
        self.pdf.add_page()
        self.pdf.set_font("helvetica", "", 10)

    def text(self, s: str, align="L"):
        self.pdf.multi_cell(0, 5, s, align=align, new_x="LMARGIN", new_y="NEXT")
        return self

    def gap(self):
        self.pdf.ln(4)
        return self

    def table(self, rows, widths, order=None):
        """order: the cells as they are written into the file, as (row, column)."""
        y, x0 = self.pdf.get_y() + 2, self.pdf.l_margin
        cells = order or [(r, c) for r in range(len(rows)) for c in range(len(rows[r]))]
        for r, c in cells:
            self.pdf.set_xy(x0 + sum(widths[:c]), y + 7 * r)
            self.pdf.cell(widths[c], 7, rows[r][c], border=1, align="L" if c == 0 else "R")
        self.pdf.set_xy(x0, y + 7 * len(rows) + 3)
        return self

    def raw(self) -> bytes:
        return bytes(self.pdf.output())


def asmt10(rows=None, order=None, by="27/01/2027", dated="28/12/2026", ident=None, extra="") -> bytes:
    p = Page().text("FORM GST ASMT-10", "C").text("[See rule 99(1)]", "C").text("Notice for intimating discrepancies in the return after scrutiny", "C").gap()
    p.text(f"Reference No.: ZD271226012345X          Date: {dated}").gap()
    p.text(f"To\nGSTIN: {ident or MEERA}\nName: Meera Textiles LLP\nAddress: Plot 18, Sample Industrial Estate, Bhiwandi 421302").gap()
    p.text("Tax period: Sep 2026          F.Y.: 2026-27").gap()
    p.text("This is to inform that during scrutiny of the return for the tax period referred to above, the following discrepancies have been noticed:")
    p.table(rows or [["Particulars", "Amount (Rs.)"], ["Tax payable as per GSTR-1", "9,96,400.00"], ["Tax paid as per GSTR-3B", "8,12,400.00"],
                     ["Difference", "1,84,000.00"]], [110, 50], order)
    p.text(extra + f"You are hereby directed to explain the reasons for the aforesaid discrepancies by {by}. If no explanation is received by the aforesaid "
           "date, it will be presumed that you have nothing to say in the matter and proceedings in accordance with law may be initiated against you "
           "without making any further reference to you in this regard. The reply is to be furnished in FORM GST ASMT-11.").gap()
    return p.text("Signature\nName: A. Sample\nDesignation: Superintendent\nJurisdiction: Range IV, Sample Division, Bhiwandi").raw()


def read(raw, clients=CLIENTS, kinds=KINDS):
    got = nr.read(raw, clients, kinds, TODAY)
    json.dumps(got)   # it goes to the page
    for s in got["spans"]:
        assert 0 <= s["start"] < s["end"] <= len(got["text"]), s
    return got


def marked(got, field):
    return next((" ".join(got["text"][s["start"]:s["end"]].split()) for s in got["spans"] if s["field"] == field), None)


def test_check_digit():
    assert nr.gstin_ok("27AAPFU0939F1ZV") and not nr.gstin_ok("27AAPFU0939F1ZW")   # the example in the GST documents
    assert not nr.gstin_ok("27AAPFU0939F1Z")


def test_asmt10():
    g = read(asmt10())
    f = g["found"]
    assert (f["kind"], f["clientId"], f["ref"], f["dated"], f["reply_by"], f["period"]) == ("asmt10", 1, "ZD271226012345X", "2026-12-28", "2027-01-27", "September 2026"), f
    assert f["to"] == "Superintendent, Range IV, Sample Division, Bhiwandi", f["to"]
    assert f["amounts"] == {"shown": 996400, "paid": 812400, "claimed": 184000}, f["amounts"]
    assert f["asked"].startswith("You are hereby directed to explain the reasons") and f["asked"].endswith("27/01/2027.")
    assert f["gstin"] == MEERA and f["pan"] == MEERA[2:12]
    assert g["because"] == {"client": "GSTIN matches", "reply_by": "Printed on the notice"}
    assert marked(g, "ref") == "ZD271226012345X" and marked(g, "reply_by") == "27/01/2027" and marked(g, "dated") == "28/12/2026"
    assert marked(g, "kind") == "ASMT-10" and marked(g, "client") == MEERA and marked(g, "shown") == "9,96,400.00", g["spans"]
    assert not g["scanned"] and not g["locked"] and g["pages"] == 1 and g["days"] is None
    assert f["name"] == "" and "A. Sample" != read(asmt10(), clients=[])["found"]["name"] != "", "a client who isn't on the list is named, and never as the officer"


def test_table_in_odd_order():
    rows = [["Particulars", "Amount (Rs.)"], ["Tax payable as per GSTR-1", "9,96,400.00"], ["Tax paid as per GSTR-3B", "8,12,400.00"], ["Difference", "1,84,000.00"]]
    order = [(0, 1), (3, 1), (1, 1), (2, 1), (2, 0), (0, 0), (3, 0), (1, 0)]   # the figures first, not in the order of their rows
    assert read(asmt10(rows, order))["found"]["amounts"] == {"shown": 996400, "paid": 812400, "claimed": 184000}


def test_tax_columns():
    head = ["Description", "IGST", "CGST", "SGST", "Cess", "Total"]
    w = [60, 25, 25, 25, 20, 27]

    def got(rows):
        p = Page().text("FORM GST DRC - 01B", "C").text("PART A (System Generated)", "C").text("Intimation of difference in liability reported in statement of outward supplies and that reported in return", "C")
        p.text(f"Ref No: ZD2712260999001  Date: 05/12/2026\nGSTIN: {MEERA}\nLegal name: Meera Textiles LLP\nTax period: October 2026").table(rows, w)
        return read(p.text("You are requested to pay the differential tax or furnish a reply in Part B within a period of seven days.").raw())
    g = got([head, ["Liability as per GSTR-1/IFF", "10,000", "45,000.50", "45,000.50", "0", "1,00,001"], ["Paid through GSTR-3B", "10,000", "20,000", "20,000", "0", "50,000"],
             ["Difference in liability", "0", "25,000.50", "25,000.50", "0", "50,001"]])
    assert g["found"]["amounts"] == {"shown": 100001, "paid": 50000, "claimed": 50001}, g["found"]["amounts"]
    assert g["found"]["kind"] == "drc01b" and g["found"]["ref"] == "ZD2712260999001" and g["found"]["period"] == "October 2026"
    assert g["found"]["reply_by"] == "" and g["days"] == 7 and "within 7 days" in g["because"]["reply_by"], (g["days"], g["because"])
    # no total column: the tax columns are added up, and the difference has to agree
    rows = [r[:5] for r in [head, ["Liability as per GSTR-1", "10,000", "45,000", "45,000", "0"], ["Paid through GSTR-3B", "10,000", "20,000", "20,000", "0"], ["Difference", "0", "25,000", "25,000", "0"]]]
    assert got(rows)["found"]["amounts"] == {"shown": 100000, "paid": 50000, "claimed": 50000}
    rows[3] = ["Difference", "0", "25,000", "35,000", "0"]
    a = got(rows)["found"]["amounts"]
    assert a["shown"] is None and a["paid"] is None, a


def drc01(due="Due date to file reply: 20-01-2027", hearing="Date of personal hearing: 25-01-2027") -> bytes:
    p = Page().text(f"Office of the Deputy Commissioner of State Tax\nSample Bhavan, Pune\nGSTIN: {OFFICE}").gap()
    p.text("FORM GST DRC-01", "C").text("[See rules 100(2) & 142(1)(a)]", "C").text("Summary of Show Cause Notice", "C").gap()
    p.text(f"Reference No: ZD2712260456789          Date: 20-12-2026\nTo\nGSTIN: {MEERA}\nName: Meera Textiles LLP\nTax Period: APR 2023 - MAR 2024     F.Y.: 2023-24")
    p.text("SCN Reference No.: ZD2712260456788   Date: 20-12-2026\nSection: 73\nAn intimation in FORM GST DRC-01A dated 01-11-2026 was issued to you earlier, "
           "and you were asked to submit your reply by 15-11-2026.").gap()
    p.text(f"Brief facts: input tax credit was taken on invoices of the supplier with GSTIN {SUPPLIER}, who had not paid the tax.")
    p.table([["", "Tax", "Interest", "Penalty", "Total"], ["IGST", "0", "0", "0", "0"], ["CGST", "1,00,000", "18,000", "10,000", "1,28,000"],
             ["SGST", "1,00,000", "18,000", "10,000", "1,28,000"], ["Total", "2,00,000", "36,000", "20,000", "2,56,000"]], [40, 30, 30, 30, 30])
    p.text(due + "\n" + hearing + "\nYou are required to furnish your reply in FORM GST DRC-06.").gap()
    return p.text("Name: B. Sample\nDesignation: Deputy Commissioner of State Tax\nJurisdiction: Pune-Sample-701").raw()


def test_drc01():
    g = read(drc01())
    f = g["found"]
    assert f["kind"] == "drc01", f["kind"]
    assert f["gstin"] == MEERA and f["clientId"] == 1, f   # neither the office's own GSTIN nor the supplier's, who is a client too
    assert f["ref"] == "ZD2712260456789" and f["dated"] == "2026-12-20" and f["reply_by"] == "2027-01-20", f
    assert f["period"] == "April 2023 to March 2024", f["period"]
    assert f["amounts"] == {"shown": None, "paid": None, "claimed": 200000}, f["amounts"]   # the tax: interest is worked out on it
    assert f["to"].startswith("Deputy Commissioner of State Tax"), f["to"]
    g = read(drc01(due=""))   # the date of an earlier letter and of the hearing are no reply dates
    assert g["found"]["reply_by"] == "" and g["days"] is None, g["found"]["reply_by"]


def income(section: str, body: str, *, pan="AABCK4321D", name="KAVERI FINSERV PRIVATE LIMITED", dated="15/12/2026", din="ITBA/AST/S/{}/2026-27/1070000001(1)", title="Notice") -> bytes:
    p = Page().text("GOVERNMENT OF INDIA\nMINISTRY OF FINANCE\nINCOME TAX DEPARTMENT\nNATIONAL FACELESS ASSESSMENT CENTRE\nDELHI").gap()
    p.table([["To,", ""], [name, ""], ["12, Sample Street, Chennai 600001", ""]], [120, 60])
    p.table([["PAN:", "Assessment Year:", "Dated:", "DIN & Notice No :"], [pan, "2025-26", dated, din.format(section)]], [30, 35, 30, 90])
    p.text(f"{title} under section {section} of the Income-tax Act, 1961").gap().text("Sir/ Madam/ M/s,").text(body).gap()
    return p.text("Yours faithfully,\nAssessment Unit\nIncome Tax Department").raw()


def test_143_2():
    g = read(income("143(2)", "This is for your kind information that the return of income for Assessment Year 2025-26 filed on 30/10/2025 has been selected for scrutiny. "
                    "You are hereby given an opportunity to produce any evidence on which you may like to rely in support of the said return on or before 08/01/2027 "
                    "at 11:30 AM. A notice under section 142(1) may follow."))
    f = g["found"]
    assert f["kind"] == "scrutiny" and f["clientId"] == 2 and g["because"]["client"] == "PAN matches", f
    assert f["reply_by"] == "2027-01-08" and f["period"] == "AY 2025-26" and f["pan"] == "AABCK4321D", f
    assert f["ref"] == f["din"] == "ITBA/AST/S/143(2)/2026-27/1070000001(1)", f["ref"]
    assert f["dated"] == "2026-12-15", f["dated"]
    assert "Assessment Unit" in f["to"] and "Income Tax Department" in f["to"], f["to"]


def test_142_1():
    g = read(income("142(1)", "In connection with the assessment for the assessment year 2025-26 and further to the notice issued under section 143(2) dated 01/09/2026, "
                    "you are required to furnish or cause to be furnished on or before 5th January, 2027 the accounts and documents specified in the annexure: "
                    "bank statements for transactions up to 31/03/2025 and copies of returns filed on or before 31/10/2025."))
    f = g["found"]
    assert f["kind"] == "info" and f["reply_by"] == "2027-01-05", f
    assert marked(g, "reply_by") == "5th January, 2027"


def test_139_9():
    raw = income("139(9)", "Your return is considered defective. You are requested to rectify the defect within a period of 15 days from the date of receipt of this notice, failing which the "
                 "return shall be treated as invalid.", title="Communication of defective return")
    g = read(raw)
    assert g["found"]["kind"] == "defect" and g["found"]["reply_by"] == "" and g["days"] == 15
    assert g["because"]["reply_by"] == "The notice says within 15 days from the date of receipt of the notice.", g["because"]


def test_penalty_and_sections():
    g = read(income("274 read with section 270A", "Whereas in the course of proceedings before me for the assessment completed under section 143(3), you are requested to show cause why an "
                    "order imposing a penalty should not be made, by submitting your reply on or before 11.01.2027."))
    assert g["found"]["kind"] == "penalty" and g["found"]["reply_by"] == "2027-01-11", g["found"]
    assert read(income("143(1)", "Your return has been processed. No reply is needed for this."))["found"]["kind"] == ""   # not 143(1)(a)
    assert read(income("143(1)(a)", "An adjustment is proposed."))["found"]["kind"] == "adjust"


def test_tds_default():
    p = Page().text("Income Tax Department\nCentralized Processing Cell (TDS)").gap()
    p.text("To\nKAVERI FINSERV PVT. LTD.\n12, Sample Street, Chennai").text("TAN: CHEK01234B    PAN: AABCK4321D\nDate: 10-Dec-2026   Communication Reference Number: TDS/2627/26Q/D/100012345678")
    p.text("Subject: Intimation u/s 200A of the Income-tax Act, 1961 for Form 26Q, Q2 of FY 2026-27").gap()
    p.table([["S. No.", "Type of default", "Default amount (Rs.)"], ["1", "Short deduction", "12,500.00"], ["2", "Interest on late payment", "1,540.00"], ["", "Net payable", "14,040.00"]], [20, 90, 50])
    g = read(p.text("You are advised to pay the above demand within 30 days of receipt of this intimation.").raw())
    f = g["found"]
    assert (f["kind"], f["clientId"], f["tan"], f["period"], f["dated"]) == ("tds", 2, "CHEK01234B", "Q2 FY 2026-27", "2026-12-10"), f
    assert f["amounts"]["claimed"] == 14040 and f["reply_by"] == "" and g["days"] is None, (f, g["days"])   # 30 days to pay, not to reply
    assert f["ref"] == "TDS/2627/26Q/D/100012345678", f["ref"]


def test_unknown_letter():
    p = Page().text("SAMPLE MUNICIPAL CORPORATION\nProperty Department\nThane, 21st December 2026").gap()
    p.text("To\nM/s. Orchid Tools and Dies Limited\nThane").gap().text("Subject: Records of the property at Plot 7").gap()
    g = read(p.text("Sir,\nKindly submit your reply with the records of the property not later than the 14th day of January, 2027. The rent for the period of the lease is Rs. 45,000.\nClerk").raw())
    f = g["found"]
    assert f["kind"] == "" and f["clientId"] == 3 and g["because"]["client"] == "Name matches", f
    assert f["dated"] == "2026-12-21" and f["reply_by"] == "2027-01-14" and f["ref"] == "" and f["period"] == "", f
    assert f["amounts"]["claimed"] is None and f["to"] == ""


def test_wrong_dates_stay_blank():
    assert read(asmt10(dated="28/12/2062"))["found"]["dated"] == ""
    assert read(asmt10(dated="12/28/2026"))["found"]["dated"] == ""   # month first is no date, not one to turn round
    assert read(asmt10(by="31/02/2027"))["found"]["reply_by"] == ""
    assert read(asmt10(by="27/01/2026"))["found"]["reply_by"] == ""   # before the notice
    assert read(asmt10(by="27/01/2072"))["found"]["reply_by"] == ""
    two = read(asmt10(extra="You are requested to submit your reply on or before 15/01/2027. "))
    assert two["found"]["reply_by"] == "" and two["because"]["reply_by"] == "", two["found"]["reply_by"]   # two dates: nobody knows


def test_date_forms():
    for s, want in {"28/12/2026": 1, "28-12-26": 1, "28.12.2026": 1, "28 / 12 / 2026": 1, "2026-12-28": 1, "28 Dec 2026": 1, "28-DEC-2026": 1, "28th December, 2026": 1,
                    "28th day of December, 2026": 1, "December 28, 2026": 1, "28 Dec '26": 1, "12/28/2026": 0, "31/11/2026": 0}.items():
        assert (nr.to_day(s) == date(2026, 12, 28)) == bool(want), s
        import re
        m = re.search(nr.DATE, f"by {s} at", re.I)
        assert m and m[0] == s, (s, m)
    assert nr.to_day("5 May 2026") == date(2026, 5, 5)


def test_clients():
    other_state = read(asmt10(ident=MEERA_KA))
    assert other_state["found"]["clientId"] == 1 and other_state["because"]["client"] == "PAN matches"
    bad = MEERA[:-1] + ("A" if MEERA[-1] != "A" else "B")   # misread: the name still helps, the number isn't offered
    g = read(asmt10(ident=bad), [{"id": 9, "name": "Meera Textiles LLP"}])
    assert g["found"]["gstin"] == "" and g["found"]["clientId"] == 9 and g["because"]["client"] == "Name matches"
    # a client of the same name with another number is another one, and "Meera Textiles" is not "Meera Textiles LLP"
    assert read(asmt10(), [{"id": 9, "name": "Meera Textiles LLP", "gstin": [SUPPLIER]}])["found"]["clientId"] is None
    assert read(asmt10(), [{"id": 9, "name": "Meera Textiles"}])["found"]["clientId"] is None
    assert read(asmt10(), [CLIENTS[3]])["found"]["clientId"] is None
    # two trades of one person on one PAN: the name decides, or nobody
    body = "You are requested to furnish your reply on or before 08/01/2027."
    assert read(income("142(1)", body, pan="ABCPR1111K", name="RAO TRANSPORT"))["found"]["clientId"] == 6
    g = read(income("142(1)", body, pan="ABCPR1111K", name="RAO K. SAMPLE"))
    assert g["found"]["clientId"] is None and g["because"]["client"] == "" and g["found"]["pan"] == "ABCPR1111K"


def gst(form: str, body: str, *, head="", to=f"GSTIN: {MEERA}\nName: Meera Textiles LLP", table=None, widths=None, after="") -> dict:
    p = Page().text(form, "C").text(f"{head}Reference No.: ZD271226060606X          Date: 20/12/2026\nTo\n{to}").text(body)
    if table:
        p.table(table, widths)
    return read(p.text(after or "You are directed to explain by 20/01/2027.").raw(), kinds=REAL_KINDS)


REAL_KINDS = json.loads(REAL.read_text(encoding="utf-8"))["kinds"]
SCRUTINY = "FORM GST ASMT-10\n[See rule 99(1)]\nNotice for intimating discrepancies in the return after scrutiny"


def test_whose_notice_it_is():
    """A client that the notice only speaks of is not the one it was sent to."""
    office = "OFFICE OF THE SUPERINTENDENT OF CENTRAL TAX, RANGE II, SURAT\nF.No. GEXCOM/AE/445/2026        Date: 18.12.2026\nTo,\n"
    ask = "You are requested to submit copies of the invoices on or before 05.01.2027."

    def who(text):
        g = read(Page().text(text).raw())
        return g["found"]["clientId"], g["found"]["gstin"], g["found"]["name"], g["because"]["client"]
    zenith = "M/s Zenith Electricals,\nSurat\nSubject: GST - Letter calling for information - reg.\n"
    assert who(f"{office}{zenith}M/s Sample Supplies Pvt Ltd (GSTIN {SUPPLIER}) have shown outward supplies to you. {ask}") == (None, "", "Zenith Electricals", "")
    assert who(f"{office}{zenith}It is learnt that you had dealings with M/s Orchid Tools & Dies Ltd. {ask}") == (None, "", "Zenith Electricals", "")
    # both are clients: the one it is written to
    for wrap in (" ", "\n"):
        assert who(f"{office}M/s Meera Textiles LLP,\nPlot 18, Bhiwandi\nInquiry in connection with{wrap}M/s Sample Supplies Pvt Ltd (GSTIN {SUPPLIER}). You are to appear on 05/01/2027.") == (1, "", "", "Name matches")
    # written to one client, but with the number of another: nobody
    assert who(f"{office}M/s Meera Textiles LLP\nGSTIN: {SUPPLIER}\nSubject: GST return\nSir,\n{ask}")[0] is None
    # the PAN of the party the information is about
    g = read(income("133(6)", "In connection with proceedings in the case of M/s Orchid Tools & Dies Ltd, PAN: AABCO1212A for A.Y. 2024-25, you are requested to furnish your ledger on or before 06/01/2027."))
    assert (g["found"]["clientId"], g["found"]["pan"]) == (2, "AABCK4321D"), g["found"]
    g = read(income("133(6)", "In connection with the proceedings in the case of M/s Orchid Tools & Dies Ltd you are requested to furnish your ledger.", name="ZENITH ELECTRICALS", pan="AAEFZ4455Q"))
    assert (g["found"]["clientId"], g["found"]["pan"]) == (None, "AAEFZ4455Q"), g["found"]


def test_orders_and_other_sections():
    """The kind chooses the letter and the time limit, so an order must not pass for a notice."""
    def kind(section, body, title="Notice"):
        return read(income(section, body, title=title), kinds=REAL_KINDS)["found"]["kind"]
    assert kind("270A", "Penalty of Rs. 2,40,000 is levied. An appeal lies within 30 days.", "Order") == ""
    assert kind("143(3)", "Your return was selected for scrutiny and notice under section 143(2) was issued on 20/06/2026.", "Assessment Order") == ""
    assert kind("156", "A sum of Rs. 5,67,890 is payable. Penalty proceedings u/s 270A initiated separately.", "Notice of demand") == ""
    assert kind("144B", "Why the variation should not be made. Penalty proceedings u/s 270A shall also be initiated.", "Show Cause Notice") == ""
    assert kind("201(1)", "TDS was not deducted on rent. Penalty proceedings u/s 271C may follow.", "Show cause notice") == ""
    assert kind("142(1)", "Submit by 08/01/2027.", "Subject: Scrutiny proceedings - Notice under section 143(2) dated 01/08/2026 - Notice") == "it_142_1"
    assert kind("270A", "Show cause why an order imposing a penalty should not be made.", "Notice for penalty") == "it_penalty"
    for form in ("FORM GST DRC-07\nSummary of the order", "Form GST REG-19\nOrder for Cancellation of Registration", "FORM GST ASMT-13\nAssessment order under section 62"):
        assert gst(form, "Order under section 73. Show cause notice: DRC-01 dated 20/09/2026 and Show Cause Notice for Cancellation of Registration.")["found"]["kind"] == "", form
    p = Page().text("OFFICE OF THE ASSISTANT COMMISSIONER (ST)", "C").text(f"GSTIN: {MEERA}/2023-24      Dated: 21.12.2026\nTvl. Meera Textiles LLP\nSub: TNGST Act 2017 - Show cause notice under section 73(1) - issued - regarding\n"
        "Ref: 1) Notice in Form ASMT 10 dated 11.08.2026\n     2) DRC 01A dated 14.10.2026\nOn scrutiny, excess ITC of Rs.3,20,000/- was noticed. File your objections within 30 days from the date of receipt of this notice.")
    g = read(p.raw(), kinds=REAL_KINDS)
    assert (g["found"]["kind"], g["found"]["clientId"], g["days"]) == ("gst_drc_01", 1, 30), g["found"]
    p = Page().text("PROFESSION TAX OFFICE", "C").text("Notice No: PT/2026/8812  Date: 01/12/2026\nTo Orchid Tools & Dies Ltd\nShort payment of profession tax of Rs. 12,500. Reply within ten days with GST and TDS records.")
    assert read(p.raw(), kinds=REAL_KINDS)["found"]["kind"] == ""


def test_the_right_amount():
    amounts = lambda *a, **k: tuple(gst(*a, **k)["found"]["amounts"].values())  # noqa: E731
    w = [30, 50, 35, 30, 30]
    # the value of the supplies is not added to the tax
    rows = [["Tax period", "Particulars", "Taxable value", "CGST", "SGST"], ["2022-23", "As per GSTR-1", "50,00,000", "4,50,000", "4,50,000"],
            ["2022-23", "As per GSTR-3B", "40,00,000", "3,60,000", "3,60,000"], ["2022-23", "Difference", "10,00,000", "90,000", "90,000"]]
    assert amounts(SCRUTINY, "The following is noticed:", table=rows, widths=w) == (900000, 720000, 180000)
    rows = [["Particulars", "Taxable turnover (Rs.)"], ["As per GSTR-1", "50,00,000"], ["As per GSTR-3B", "40,00,000"], ["Difference in taxable turnover", "10,00,000"]]
    assert amounts(SCRUTINY, "The following is noticed:", table=rows, widths=[90, 50]) == (None, None, None)
    # within one state IGST is 0, and 0 + CGST = SGST is no total
    for zero in ("0", "0.00"):
        rows = [["Particulars", "Taxable value", "IGST", "CGST", "SGST"], ["As per GSTR-1", "50,00,000", zero, "4,50,000", "4,50,000"],
                ["As per GSTR-3B", "40,00,000", zero, "3,60,000", "3,60,000"], ["Difference", "10,00,000", zero, "90,000", "90,000"]]
        assert amounts(SCRUTINY, "The following is noticed:", table=rows, widths=[40, 38, 30, 34, 34]) == (900000, 720000, 180000), zero
        rows = [[r[0], *r[2:]] for r in rows]
        assert amounts(SCRUTINY, "The following is noticed:", table=rows, widths=[50, 40, 40, 40]) == (900000, 720000, 180000), zero
    # one item of several is not the whole
    rows = [["Sl", "Discrepancy", "Tax involved (Rs.)"], ["1", "Difference between GSTR-1 and GSTR-3B", "1,10,000"], ["2", "ITC on supplies from cancelled dealers", "3,25,000"]]
    assert amounts(SCRUTINY, "The following is noticed:", table=rows, widths=[12, 110, 40]) == (None, None, None)
    assert amounts(SCRUTINY, "1. Short payment of tax as per GSTR-3B against GSTR-1: 1,10,000\n2. Reverse charge tax on freight not paid: 42,000") == (None, None, None)
    assert amounts(SCRUTINY, "The turnover in GSTR-9 is in excess of that in GSTR-3B by a taxable value of 25,00,000\nand the tax on it is Rs. 4,50,000.")[2] != 2500000
    # tax, interest and penalty, side by side and one under the other: interest is worked out on the tax
    rows = [["Tax", "2,00,000"], ["Interest", "1,08,000"], ["Penalty", "20,000"], ["Total", "3,28,000"]]
    assert amounts("FORM GST DRC-01", "Details of the demand:", table=rows, widths=[60, 40]) == (None, None, 200000)
    # a list of defaults: what stands under it
    p = Page().text("TDS CPC\nIncome Tax Department").text("TAN: CHEK01234B   PAN: AABCK4321D\nSubject: Intimation u/s 200A for Form No. 24Q, Quarter Q1, Financial Year 2026-27")
    p.table([["Sr. No.", "Type of Default", "Default Amount (Rs.)"], ["1", "Short Payment", "12,000.00"], ["2", "Short Deduction", "8,500.00"], ["", "Total", "20,500.00"]], [20, 90, 50])
    assert read(p.raw(), kinds=REAL_KINDS)["found"]["amounts"]["claimed"] == 20500


def test_dates_that_are_not_the_reply_date():
    def reply(body):
        g = gst("FORM GST DRC-01", body, after="-")
        return g["found"]["reply_by"], g["days"]
    assert reply("Please deposit the amount and submit the challan on or before 02/01/2027 to get the lower penalty. Your defence reply may be filed within 30 days.") == ("", 30)
    assert reply("On receipt of your reply the officer shall pass the order within thirty days from the date of reply.") == ("", None)
    assert reply("Please submit your reply within 30 days of receipt of this notice, on or before 19/01/2027.") == ("2027-01-19", None)
    g = gst("FORM GST DRC-01", "Please submit your reply on or before 28/12/2026.\nYour reply has to be submitted within 30 days of this notice.", after="-")
    assert g["found"]["reply_by"] == "" and g["days"] == 30 and "28 December 2026" in g["because"]["reply_by"] and "30 days" in g["because"]["reply_by"], g["because"]
    # a reminder: its own number and date, or none
    p = lambda own: Page().text("OFFICE OF THE SUPERINTENDENT OF CENTRAL TAX", "C").text(f"To\nM/s Meera Textiles LLP, GSTIN: {MEERA}\nSubject: Reminder - Notice No. GST/R4/112 dated: 10/09/2026\n{own}Sir,\nKindly submit the reply by 04/01/2027.").raw()  # noqa: E731
    f = read(p("F.No. GST/R4/REM/77/2026   Dated: 20/12/2026\n"))["found"]
    assert (f["ref"], f["dated"]) == ("GST/R4/REM/77/2026", "2026-12-20"), f
    f = read(p(""))["found"]
    assert (f["ref"], f["dated"], f["reply_by"]) == ("", "", "2027-01-04"), f
    # an old demand's year is not that of the refund
    p = Page().text("PAN: AABCK4321D\nSubject: Intimation u/s 245 of the Income Tax Act, 1961\nYour refund for A.Y. 2026-27 is proposed to be adjusted against the demand below.")
    p.table([["A.Y.", "Section", "Demand"], ["2017-18", "1431a", "28,340"], ["2019-20", "1431a", "12,000"]], [30, 30, 40])
    assert read(p.text("You are requested to submit your response within 21 days.").raw(), kinds=REAL_KINDS)["found"]["period"] == ""


def test_plain_letter():
    """A GST office's own letter, without a form number: "short payment" doesn't make it a TDS notice."""
    p = Page().text("OFFICE OF THE ASSISTANT COMMISSIONER OF CENTRAL TAX\nDIVISION-III, SAMPLE COMMISSIONERATE", "C")
    p.text("C. No. V/15-22/Scrutiny/2026-27/443                                   Date: 18.12.2026\nDIN: 20261256XX0000123456").gap()
    p.text("To,\nM/s Kaveri Finserv Private Limited,\n12, Sample Street").text("Sub: Discrepancy noticed in GST returns for F.Y. 2024-25")
    p.text("It is noticed that there is a short payment of Rs.3,45,678/- in your returns.\nYou are therefore requested to submit your explanation along with documents "
           "within 7 (seven) days from the date of receipt of this letter.\nYours faithfully,\n(K. Sample)\nAssistant Commissioner\nDivision-III")
    g = read(p.raw(), kinds=[*KINDS, k("t2", "TDS", words=["short payment"])])
    f = g["found"]
    assert (f["kind"], f["clientId"], f["ref"], f["din"], f["dated"], f["period"]) == ("", 2, "V/15-22/Scrutiny/2026-27/443", "20261256XX0000123456", "2026-12-18", "FY 2024-25"), f
    assert f["amounts"]["claimed"] == 345678 and g["days"] == 7 and f["to"] == "Assistant Commissioner, Division-III", f


def test_amount_words():
    p = Page().text("FORM GST DRC-01A", "C").text(f"Ref. No.: DGST/2026/771   Dated: 02.12.2026\nTo\nGSTIN: {MEERA}\nMeera Textiles LLP").gap()
    g = read(p.text("Part A. The tax payable by you as ascertained is Rs. 1.84 lakh for the financial year 2024-25. You are hereby advised to pay the amount, or to file your "
                    "submissions in Part B by 09.01.2027.").raw())
    f = g["found"]
    assert f["kind"] == "drc01a" and f["amounts"]["claimed"] == 184000 and f["reply_by"] == "2027-01-09" and f["period"] == "FY 2024-25", f
    p = Page().text("FORM GST ASMT-10\nNotice after scrutiny. (Rs. in lakh)")
    assert read(p.table([["Tax as per GSTR-1", "184.00"], ["Tax as per GSTR-3B", "100.00"]], [80, 40]).text("You are asked to explain the tax of the period and the difference.").raw())["found"]["amounts"] == {"shown": None, "paid": None, "claimed": None}


def test_scan_locked_and_broken():
    from PIL import Image
    pdf = FPDF()
    pdf.add_page()
    pdf.image(Image.new("RGB", (600, 800), "white"), 0, 0, 210)
    g = read(bytes(pdf.output()))
    assert g["scanned"] and g["text"] == "" and not g["locked"] and g["pages"] == 1 and g["found"]["clientId"] is None
    p = Page()
    p.text("Digitally signed by A SAMPLE\nDate: 2026.12.28 11:02:03 IST")
    assert read(p.raw())["scanned"]
    for user, locked in (("secret", True), ("", False)):   # one that is only locked against changes opens
        p = Page()
        p.pdf.set_encryption(owner_password="owner", user_password=user)
        p.text("FORM GST ASMT-10\nNotice for intimating discrepancies in the return of the tax period to the taxpayer.\nDate: 28/12/2026")
        g = read(p.raw())
        assert g["locked"] is locked and not g["scanned"] and (g["found"]["dated"] == "") is locked
    whole = asmt10()
    for raw in (whole[:len(whole) // 2], whole[:200], b"%PDF-1.7\nnothing", whole.replace(b"/Pages", b"/Pagez")):
        assert set(read(raw)) == set(g)
    for bad in (b"", b"PK\x03\x04 a zip", Path(tempfile.gettempdir()) / "not there.pdf"):
        try:
            nr.read(bad, [], [], TODAY)
            raise AssertionError("no Problem")
        except Problem as e:
            assert str(e).endswith(".")
    with tempfile.TemporaryDirectory() as d:
        f = Path(d) / "n.pdf"
        f.write_bytes(whole)
        assert nr.read(f, CLIENTS, KINDS, TODAY)["found"]["clientId"] == 1


def test_long_order():
    """The reply date and the officer of a long notice stand on its last page."""
    p = Page().text("FORM GST DRC-01", "C").text(f"Reference No: ZD2712260456789   Date: 20-12-2026\nTo\nGSTIN: {MEERA}").gap()
    for _ in range(45):
        p.text("The facts of the case and the law on the point are set out in this paragraph of the notice. " * 25)
    p.text("You are required to show cause and submit your written reply on or before 20/01/2027.").gap()
    g = read(p.text("Assistant Commissioner of Central Tax\nDivision II, Sample Commissionerate").raw())
    assert g["pages"] > 15 and len(g["text"]) <= 20000
    assert g["found"]["reply_by"] == "2027-01-20" and g["found"]["to"] == "Assistant Commissioner of Central Tax, Division II, Sample Commissionerate", g["found"]


def test_real_kinds():
    """The kinds that ship with the app tell the samples apart."""
    kinds = REAL_KINDS
    by_form = lambda f: next(x["id"] for x in kinds if f in x["forms"])  # noqa: E731
    by_section = lambda s: next(x["id"] for x in kinds if s in x["sections"])  # noqa: E731
    assert read(asmt10(), kinds=kinds)["found"]["kind"] == by_form("ASMT-10")
    assert read(drc01(), kinds=kinds)["found"]["kind"] == by_form("DRC-01")
    for s in ("143(2)", "142(1)", "139(9)", "148A(b)", "143(1)(a)", "133(6)"):
        assert read(income(s, "You are requested to furnish your reply on or before 08/01/2027."), kinds=kinds)["found"]["kind"] == by_section(s.replace("(b)", "")), s


def test_points_one_by_one():
    p = Page().text("FORM GST DRC-01", "C").text("Summary of Show Cause Notice", "C").text("Reference No.: ZD271226099999X          Date: 26/12/2026")
    p.text("The grounds are as follows: (a) Excess credit of Rs. 2,45,600 over GSTR-2B for the year; (b) Credit of Rs. 90,000 on invoices of a supplier whose registration "
           "stands cancelled; and (c) Credit on motor vehicle insurance.")
    p.text("You are to reply on or before 25/01/2027. A personal hearing is fixed on 01/02/2027 at 11:30 AM.")
    p.text("Tax 3,71,600.00 Interest 1,33,776.00 Penalty 37,160.00 Total 5,42,536.00")
    r = nr.read(bytes(p.pdf.output()), CLIENTS, KINDS, TODAY)
    f = r["found"]
    assert [(x["ask"][:14], x["amount"]) for x in f["points"]] == [("Excess credit ", 245600), ("Credit of Rs. ", 90000), ("Credit on moto", None)], f["points"]
    assert f["points"][1]["ask"].endswith("cancelled") and f["hearing"] == {"on": "2027-02-01", "time": "11:30 AM"}, (f["points"], f["hearing"])
    assert f["amounts"]["claimed"] == 371600 and {"label": "Total", "amount": 542536} in f["amountChoices"]
    for s in r["spans"]:
        assert 0 <= s["start"] < s["end"] <= len(r["text"])
    assert r["text"][next(s for s in r["spans"] if s["field"] == "point:2")["start"]:].startswith("Credit of Rs.")


def test_amounts_in_a_row():
    def found(body):
        p = Page().text("FORM GST DRC-01", "C").text("Summary of Show Cause Notice", "C").text("Reference No.: ZD271226099999X          Date: 26/12/2026")
        f = nr.read(bytes(p.text("You are to reply on or before 25/01/2027.").text(body).pdf.output()), CLIENTS, KINDS, TODAY)["found"]
        return f["amounts"]["claimed"], [(x["label"], x["amount"]) for x in f["amountChoices"]]
    all_four = [("Tax", 371600), ("Interest", 133776), ("Penalty", 37160), ("Total", 542536)]
    assert found("Tax 3,71,600.00\nInterest 1,33,776.00\nPenalty 37,160.00\nTotal 5,42,536.00") == (371600, all_four)
    two = found("Tax 1,00,000 Interest 10,000\nTax 2,00,000 Interest 20,000")
    assert two[0] is None and len(two[1]) == 4      # one row a year: neither is what the whole notice asks for
    n, gap = nr._Notice.__new__(nr._Notice), " " * 8       # wide gaps between the columns, and words after them: no row, and quickly so
    n.text = gap.join(["Tax", "3,71,600", "Interest", "1,33,776", "Penalty", "37,160", "Fee", "10,000", "Total", "5,52,536", "(in words)"])
    out, t = {"found": {"kind": "drc01", "points": [], "amounts": {"claimed": 371600}}}, time.perf_counter()
    n.settle(out, CLIENTS, KINDS)
    assert out["found"]["amountChoices"] == [] and out["found"]["amounts"]["claimed"] == 371600 and time.perf_counter() - t < 1


def test_no_points_when_it_is_not_plain():
    p = Page().text("NOTICE under section 143(2). Dated 26/12/2026.").text("The following issue has been found: 1. Large cash deposits.")
    p.text("Please see rule 2 and the reasons stated in para (a) of the earlier letter. No hearing was granted on 01/01/2026.")
    f = nr.read(bytes(p.pdf.output()), CLIENTS, KINDS, TODAY)["found"]
    assert f["points"] == [] and f["hearing"] is None and f["amountChoices"] == []


def test_a_page_as_a_picture():
    import io

    from PIL import Image
    pdf = FPDF(format="A4")
    pdf.add_page()
    pdf.image(Image.new("RGB", (1200, 1700), "white"), 0, 0, 210)
    raw = bytes(pdf.output())
    jpeg, pages = nr.page_picture(raw, 1)
    assert pages == 1 and Image.open(io.BytesIO(jpeg)).size == (1200, 1700)
    for bad_one in (b"%PDF-1.4 nothing", bytes(Page().text("words only").pdf.output())):
        try:
            nr.page_picture(bad_one, 1)
            raise AssertionError("no picture there")
        except Problem as e:
            assert "Open the PDF" in str(e)
    assert nr.like_a_notice(bytes(Page().text(f"Show cause notice to {MEERA}").pdf.output())) and not nr.like_a_notice(raw) and not nr.like_a_notice(b"x")


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
