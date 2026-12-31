"""Parser tests on trimmed copies of real listing pages (saved 29 Dec 2026). Run: python tests/test_sources.py

The rule they protect: a listing that cannot be read is an error, never "nothing new"."""
from __future__ import annotations

import json
import re
import sys
from contextlib import contextmanager
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from notified import http, palette  # noqa: E402
from notified.sources import all_sources, cci, certin, direct_tax, gst_customs, ibbi, icai_audit, ifsca  # noqa: E402
from notified.sources import irdai, labour, pfrda, pib, rbi, sebi  # noqa: E402

FIXTURES = Path(__file__).resolve().parent / "fixtures"
EMPTY = "<html><body><p>Site under maintenance</p></body></html>"
OLD = date(2000, 1, 1)


class Resp:
    def __init__(self, body: str, status: int = 200, url: str = ""):
        self.content, self.text, self.status_code, self.url = body.encode("utf-8"), body, status, url
        self.ok, self.headers = status < 400, {}

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


@contextmanager
def site(answer):
    """Replace the network. `answer` is a body for every URL, or a function url -> body | (body, status)."""
    asked = []

    def send(url, **kw):
        asked.append(url)
        a = answer(url) if callable(answer) else answer
        return Resp(*a, url=url) if isinstance(a, tuple) else Resp(a, url=url)

    saved = http.get, http.post, http.plain_get
    http.get = http.post = http.plain_get = send
    direct_tax._CACHE.clear()
    pib._cache.clear()
    pib._form_cache.clear()
    try:
        yield asked
    finally:
        http.get, http.post, http.plain_get = saved


@contextmanager
def today_is(mod, day: date):
    class Fixed(date):
        @classmethod
        def today(cls):
            return cls(day.year, day.month, day.day)
    real, mod.date = mod.date, Fixed
    try:
        yield
    finally:
        mod.date = real


def fails(fn, *a) -> str:
    try:
        got = fn(*a)
    except Exception as e:  # noqa: BLE001
        return str(e)
    raise AssertionError(f"expected an error, got {got!r}")


# ---------------------------------------------------------------- registry

def test_registry():
    srcs = all_sources()
    ids = [s.id for s in srcs]
    assert len(ids) == len(set(ids)) == 73, len(ids)
    for s in srcs:
        assert s.homepage.startswith("https://") and s.name and s.group, s.id
        assert s.regulator in palette.FILE_TABS, f"{s.regulator} has no colour"


# ---------------------------------------------------------------- listings

def test_sebi():
    with site(fixture("sebi_master.html")):
        got = sebi.SebiMasterCirculars().fetch(date(2026, 6, 3))
    assert [(i.date, i.title) for i in got] == [
        (date(2026, 9, 28), "Master Circular for Debenture Trustees"),
        (date(2026, 7, 14), "Master Circular for Merchant Bankers"),
        (date(2026, 6, 3), "Master Circular for Alternative Investment Funds (AIFs)")]
    assert got[0].url.startswith("https://www.sebi.gov.in/legal/master-circulars/")
    with site(EMPTY):
        fails(sebi.SebiMasterCirculars().fetch, OLD)


def test_ibbi():
    with site(fixture("ibbi_discussion.html")):
        got = ibbi.IbbiDiscussionPapers().fetch(date(2026, 7, 1))
    assert [i.date for i in got] == [date(2026, 9, 12), date(2026, 7, 2)]
    assert got[0].pdf_url == "https://ibbi.gov.in/uploads/public_comments/DiscussionPaper-120926.pdf"
    assert got[0].title.startswith("Discussion Paper on strengthening safeguards")
    with site(EMPTY):
        fails(ibbi.IbbiCirculars().fetch, OLD)


def test_later_page_failure_keeps_what_was_read():
    """A document that was read is shown; the page that could not be read is reported."""
    ibbi1 = fixture("ibbi_discussion.html") + '<a href="?page=2">2</a>'
    nfra1 = fixture("nfra_circulars.html") + '<a href="https://nfra.gov.in/document-category/circulars/page/2">2</a>'
    news = fixture("icai_announcements.html")
    irda = fixture("irdai_regulations.html")
    ifsc = fixture("ifsca_guidelines.json").replace('"TotalPage": 1', '"TotalPage": 2')
    pf = fixture("pfrda_regulations.html")
    many = json.loads(fixture("cci_regulations.json"))
    many["recordsFiltered"] = 60
    sebi1 = fixture("sebi_master.html").replace("of 11 records", "of 60 records")
    for cls, first in ((ibbi.IbbiCirculars, ibbi1), (icai_audit.NfraCirculars, nfra1), (icai_audit.IcaiAnnouncements, news),
                       (irdai.IrdaiRegulations, irda), (ifsca.IfscaGuidelines, ifsc), (pfrda.PfrdaRegulations, pf),
                       (cci.CciPressReleases, json.dumps(many)), (sebi.SebiMasterCirculars, sebi1),
                       (direct_tax.CbdtNotifications, fixture("cbdt_latest_news.html"))):
        for broken in (("gone", 503), RuntimeError("reset")):
            asked = [0]

            def answer(url, first=first, broken=broken, asked=asked):
                asked[0] += 1
                if asked[0] == 1:
                    return first
                if isinstance(broken, Exception):
                    raise broken
                return broken
            s = cls()
            with site(answer):
                got = s.fetch(OLD)
            assert got and len(s.problems) == 1, (cls.__name__, broken, len(got), s.problems)


def test_empty_later_page_is_reported():
    for cls, first in ((ibbi.IbbiCirculars, fixture("ibbi_discussion.html") + '<a href="?page=2">2</a>'),
                       (icai_audit.NfraCirculars, fixture("nfra_circulars.html") + '<a href="x/page/2">2</a>')):
        s = cls()
        with site(lambda url: EMPTY if "2" in url.rsplit("/", 2)[-1] + url.rsplit("/", 2)[-2] else first):
            assert s.fetch(OLD) and len(s.problems) == 1, cls.__name__


def test_nfra():
    with site(fixture("nfra_circulars.html")):
        got = icai_audit.NfraCirculars().fetch(date(2025, 12, 1))
    assert [i.date for i in got] == [date(2026, 1, 7), date(2025, 12, 16)]
    assert got[0].pdf_url.endswith("20260107299607819.pdf")
    with site(EMPTY):
        fails(icai_audit.NfraCirculars().fetch, OLD)


def test_nfra_inspection_covers_aqr_and_guidelines():
    with site(fixture("nfra_circulars.html")) as asked:
        got = icai_audit.NfraInspection().fetch(OLD)
    assert [u.rstrip("/").rsplit("/", 1)[-1] for u in asked] == [
        "inspection-reports", "audit-quality-review-aqr-report", "financial-reporting-quality-review-frqr-report",
        "inspection-guidelines"]
    assert {i.doc_type for i in got} == {"Inspection Report", "AQR Report", "FRQR Report", "Guidelines"}


def test_nfra_inspection_keeps_reports_when_another_category_fails():
    s = icai_audit.NfraInspection()
    with site(lambda url: ("x", 503) if "aqr-report" in url else fixture("nfra_circulars.html")):
        got = s.fetch(OLD)
    assert {i.doc_type for i in got} == {"Inspection Report", "FRQR Report", "Guidelines"}
    assert len(s.problems) == 1 and s.problems[0].startswith("AQR Reports")
    with site(lambda url: ("x", 503) if "inspection-reports" in url else fixture("nfra_circulars.html")):
        fails(icai_audit.NfraInspection().fetch, OLD)


def test_pfrda():
    with site(fixture("pfrda_regulations.html")):
        got = pfrda.PfrdaRegulations().fetch(OLD)
    assert got[0].date == date(2026, 9, 29) and len(got) == 3
    assert all(i.url.startswith("https://www.pfrda.org.in/") and i.title for i in got)
    with site(EMPTY):
        fails(pfrda.PfrdaRegulations().fetch, OLD)


def test_irdai():
    with site(fixture("irdai_regulations.html")):
        got = irdai.IrdaiRegulations().fetch(OLD)
    assert got[0].date == date(2026, 12, 29) and len(got) == 4
    assert not any(re.search("[\u0900-\u097f]", i.title + i.ref_no) for i in got)   # the English half is kept
    with site(EMPTY):
        fails(irdai.IrdaiRegulations().fetch, OLD)


def test_ifsca():
    with site(fixture("ifsca_guidelines.json")):
        got = ifsca.IfscaGuidelines().fetch(date(2026, 8, 1))
    assert [i.date for i in got] == [date(2026, 10, 15), date(2026, 8, 4)]
    with site('{"data": {"LegalMasterModelList": []}}'):
        fails(ifsca.IfscaGuidelines().fetch, OLD)


def test_cci():
    with site(fixture("cci_regulations.json")):
        got = cci.CciRegulations().fetch(date(2026, 1, 1))
    assert [(i.date, i.title) for i in got] == [
        (date(2026, 8, 19), "The Competition Commission of India (Commitment) Amendment Regulations, 2026")]
    assert got[0].pdf_url.startswith("https://www.cci.gov.in/images/") and got[0].pdf_url.endswith(".pdf")
    keep = cci.CciWhatsNew().keep
    assert keep("Consultation on Draft Amendments to the Commitment Regulations") and not keep("Filling up of Posts in CCI")


def test_cbdt():
    page = fixture("cbdt_latest_news.html")
    with site(lambda url: EMPTY if "page=" in url else page) as asked:
        everything = [i for s in (direct_tax.CbdtNotifications, direct_tax.CbdtCirculars, direct_tax.CbdtUpdates)
                      for i in s().fetch(OLD)]
    assert len(asked) == 2, asked   # three feeds, one fetch of the listing
    assert len({i.url + i.title for i in everything}) == 10
    assert any(i.ref_no.startswith("Notification No.") for i in everything)
    assert direct_tax._classify("As per Circular No.07/2026 dated 28th September", "") == ("Circular", "Circular No. 07/2026")
    with site(EMPTY):
        fails(direct_tax.CbdtCirculars().fetch, OLD)


def test_icai_announcements():
    with site(lambda url: EMPTY if url.endswith("/2") else fixture("icai_announcements.html")):
        got = icai_audit.IcaiAnnouncements().fetch(OLD)
    assert len(got) == 4 and all(i.date and i.url.startswith("http") for i in got)
    assert not any(re.search(r"\(\d\d-\d\d-\d{4}\)$", i.title) for i in got)
    with site(EMPTY):
        fails(icai_audit.IcaiAnnouncements().fetch, OLD)


# ---------------------------------------------------------------- ICAI exposure drafts

DRAFT_POST = """<table><tr><td>05th December, 2025</td></tr><tr><td><p>The Board invites comments on this draft.</p></td></tr></table>
  <table><tr><td>1. Electronically:</td><td>Click on <a href="http://www.icai.org/comments/asb/">http://www.icai.org/comments/asb/</a></td>
  </tr></table>"""   # what ICAI's page for a single draft looks like


def _icai_drafts(indas_page: str, posts: dict | None = None):
    def answer(url):
        if "list-of-exposure-drafts" in url:
            return fixture("icai_ed_directory.html")
        if "accounting-standards-board" in url:
            return fixture("icai_ed_asb.html")
        for k, v in (posts or {}).items():
            if url.endswith(k):
                return v
        return indas_page if url.endswith("/post/7680") else ARCHIVES_ONLY
    s = icai_audit.IcaiOpenExposureDrafts()
    with site(answer) as asked:
        return s.fetch(OLD), asked


ARCHIVES_ONLY = '<table><tr><td><a href="../post.html?post_id=9240">Archives</a></td></tr></table>'


def test_exposure_draft_that_looks_like_a_list():
    """Drafts linked as post.html?post_id=N, or with "documents" in the title, are drafts; so are rows with a deadline."""
    title = "Revised SA 720, Other Information in Documents Containing Audited Financial Statements"
    row = "<table><tr><td><a href='{}'>{}</a></td>{}</tr></table>"
    plain = "Amendments to Ind AS 28, Investments in Associates"
    for href, text, cell, want in (
            ("../post.html?post_id=99999", plain, "<td>January 31, 2099</td>", f"{plain} (comments by January 31, 2099)"),
            ("/post/ed-sa720", title, "<td>January 31, 2099</td>", f"{title} (comments by January 31, 2099)"),
            ("../post.html?post_id=99999", plain, "", plain),
            ("/post/ed-sa720", title, "", title)):
        got, asked = _icai_drafts(row.format(href, text, cell), {"/post/99999": DRAFT_POST, "/post/ed-sa720": DRAFT_POST})
        assert [i.title for i in got] == [want], (href, [i.title for i in got])
    # an index with nothing but its Archives link stays an index, whatever it is called
    got, asked = _icai_drafts(row.format("../post.html?post_id=99999", "Exposure Draft of Guidance Notes", ""))
    assert got == [] and "https://www.icai.org/post/99999" in asked


def test_exposure_draft_link_in_last_cell():
    row = '<table><tr><td>1.</td>{}<td><a href="/post/ed-x">Amendments to Ind AS 28, Investments in Associates</a></td></tr></table>'
    assert [i.title for i in _icai_drafts(row.format(""))[0]] == ["Amendments to Ind AS 28, Investments in Associates"]
    assert [i.title for i in _icai_drafts(row.format("<td>31-01-2099</td>"))[0]] == [
        "Amendments to Ind AS 28, Investments in Associates (comments by 31-01-2099)"]


def test_exposure_draft_behind_a_click_here_link():
    got, _ = _icai_drafts('<table><tr><td><ul><li>Exposure Draft of AS 5: <a href="https://x.icai.org/5.pdf">Click here</a></li></ul></td></tr></table>')
    assert [i.title for i in got] == ["Exposure Draft of AS 5: Click here"]


def test_exposure_draft_lists_nested_too_deep_are_reported():
    def answer(url):
        n = int(url.rsplit("/", 1)[-1]) if url.rsplit("/", 1)[-1].isdigit() else 0
        return (fixture("icai_ed_directory.html") if "list-of" in url else
                f'<table><tr><td><ul><li><a href="/post/{n + 1}">Exposure Drafts of level {n + 1}</a></li></ul></td></tr></table>')
    s = icai_audit.IcaiOpenExposureDrafts()
    with site(answer):
        assert s.fetch(OLD) == []
    assert any("too deep" in p for p in s.problems), s.problems


def test_exposure_drafts_none_open():
    got, asked = _icai_drafts(fixture("icai_ed_indas.html"))   # as saved: every draft commented out by ICAI
    assert got == []
    assert "https://www.icai.org/post/7680" in asked           # the sub-list was really opened


def test_exposure_drafts_open():
    # the same page with ICAI's comment marks taken off, i.e. as it looked while these drafts were open
    got, _ = _icai_drafts(re.sub(r"<!-+|-+>", "", fixture("icai_ed_indas.html")))
    titles = [i.title for i in got]
    assert "Exposure Draft of Ind AS 119, Subsidiaries without Public Accountability: Disclosures" in titles, titles
    assert "Archives" not in titles
    assert all(i.doc_type == "Exposure Draft" and i.ref_no == "Accounting Standards Board" for i in got)


def test_exposure_drafts_deadline():
    page = """<table><tr><td><ul>
      <li><a href="https://resource.cdn.icai.org/1.pdf">Exposure Draft of AS 1 (Comments to be received by March 6, 2017)</a></li>
      <li><a href="https://resource.cdn.icai.org/2.pdf">Exposure Draft of AS 2 (Comments to be submitted by March 6, 2099)</a></li>
      </ul></td></tr></table>
      <table><tr><td>1</td><td><a href="/post/ed-sa-600">Standard on Auditing 600 (Revised)</a></td><td>31-01-2099</td></tr></table>"""
    got, _ = _icai_drafts(page)
    assert [i.title for i in got] == ["Exposure Draft of AS 2 (comments by March 6, 2099)",
                                      "Standard on Auditing 600 (Revised) (comments by 31-01-2099)"]


def test_exposure_drafts_failures_show():
    with site(EMPTY):
        fails(icai_audit.IcaiOpenExposureDrafts().fetch, OLD)

    def down(url):
        return fixture("icai_ed_directory.html") if "list-of" in url else ("x", 503)
    with site(down):
        assert "503" in fails(icai_audit.IcaiOpenExposureDrafts().fetch, OLD)

    def half(url):
        return ("x", 503) if "public-and-government" in url else down(url) if "list-of" in url else ARCHIVES_ONLY
    s = icai_audit.IcaiOpenExposureDrafts()
    with site(half):
        assert s.fetch(OLD) == [] and len(s.problems) == 1 and "503" in s.problems[0]


# ---------------------------------------------------------------- others

CERTIN_2026 = (
    '<table><tr><td><a href="s2cMainServlet?pageid=PUBVLNOTES02&VLCODE=CIAD-2026-0061">CERT-In Advisory CIAD-2026-0061</a>'
    '</td></tr><tr><td>(December 21, 2026)</td></tr><tr><td>Multiple Vulnerabilities in Apple Products</td></tr></table>')


def _certin(day: date, this_year, last_year=CERTIN_2026):
    def answer(url):
        a = last_year if "year=2026" in url else this_year
        if isinstance(a, Exception):
            raise a
        return a
    s = certin.CertInAdvisories()
    with site(answer), today_is(certin, day):
        return [i.title for i in s.fetch(date(2026, 12, 1))], s.problems


def test_certin_new_year():
    """CERT-In answers HTTP 500 for a year that has no advisories yet: fine early in January, a gap at any other time."""
    old = ["Multiple Vulnerabilities in Apple Products"]
    assert _certin(date(2027, 1, 2), ("", 500)) == (old, [])
    for day, answer in ((date(2027, 1, 20), ("", 500)), (date(2027, 2, 2), ("", 500)), (date(2027, 1, 2), TimeoutError("slow")),
                        (date(2027, 1, 2), ("no", 403)), (date(2027, 1, 2), EMPTY)):
        got, problems = _certin(day, answer)
        assert got == old and len(problems) == 1 and problems[0].startswith("2027 advisories"), (day, answer, problems)
    # an advisory of 3 January, missed while the site had a fault that read as "no list yet", still comes on the 12th
    missed = CERTIN_2026.replace("2026", "2027").replace("December", "January").replace("Dec", "Jan")
    s = certin.CertInAdvisories()
    with site(lambda url: CERTIN_2026 if "year=2026" in url else missed), today_is(certin, date(2027, 1, 31)):
        late = [i for i in s.fetch(date(2027, 1, 30)) if i.date.year == 2027]
    assert late and min(i.date for i in late) < date(2027, 1, 30), late
    fails(_certin, date(2027, 1, 2), ("", 500), TimeoutError("slow"))
    fails(_certin, date(2027, 1, 2), ("", 500), EMPTY)


def _pib_page(ministry: str, title: str) -> str:
    return (f'<div class="content-area"><h3>{ministry}</h3><ul><li><a href="x.aspx?PRID=1" title="{title}">x</a>'
            '<span class="publishdatesmall">Posted on: 12 DEC 2026</span></li></ul></div>')


def test_pib_cache_expires():
    """The app stays in the tray for weeks: a month page must not be kept for the life of the process."""
    page = [_pib_page("Ministry of Corporate Affairs", "First")]
    real = pib.time.monotonic
    clock = [1000.0]
    pib.time.monotonic = lambda: clock[0]
    try:
        with site(lambda url: page[0]), today_is(pib, date(2026, 12, 29)):
            assert [i.title for i in pib.PibMca().fetch(date(2026, 12, 1))] == ["First"]
            page[0] = _pib_page("Ministry of Corporate Affairs", "Second")
            assert [i.title for i in pib.PibMca().fetch(date(2026, 12, 1))] == ["First"]
            clock[0] += pib.CACHE_SECONDS + 1
            assert [i.title for i in pib.PibMca().fetch(date(2026, 12, 1))] == ["Second"]
    finally:
        pib.time.monotonic = real


def test_pib_stops_when_its_start_page_fails():
    """Also hours after a fetch that worked, when an expired start page is still in memory."""
    page = [_pib_page("Ministry of Corporate Affairs", "First")]
    real, clock = pib.time.monotonic, [1000.0]
    pib.time.monotonic = lambda: clock[0]
    try:
        with site(lambda url: page[0]) as asked, today_is(pib, date(2026, 12, 29)):
            assert pib.PibMca().fetch(date(2026, 12, 1))
            clock[0] += 3600
            page[0] = ("", 503)
            asked.clear()
            fails(pib.PibMca().fetch, date(2026, 6, 1))
            assert len(asked) == 1, asked
            page[0] = _pib_page("Ministry of Corporate Affairs", "Second")
            assert [i.title for i in pib.PibMca().fetch(date(2026, 12, 1))] == ["Second"]
    finally:
        pib.time.monotonic = real


def test_month_and_year_lists_keep_what_was_read():
    page = _pib_page("Ministry of Corporate Affairs", "First")
    n = [0]

    def second_fails(url):
        n[0] += 1
        return ("x", 503) if n[0] == 3 else page   # 1 = blank form, 2 = December, 3 = November
    s = pib.PibMca()
    with site(second_fails), today_is(pib, date(2026, 12, 29)):
        assert [i.title for i in s.fetch(date(2026, 11, 1))] == ["First"]
    assert len(s.problems) == 1 and s.problems[0].startswith("11/2026")

    recs = json.dumps([{"id": 1, "circularNo": "1/2026", "circularName": "A circular", "circularDt": "2026-12-01T05:30:00+05:30"}])
    s = gst_customs.CbicGstCirculars()
    m = [0]

    def first_year_only(url):
        m[0] += 1
        return recs if m[0] == 1 else ("x", 502)
    with site(first_year_only), today_is(gst_customs, date(2026, 12, 29)):
        assert [i.title for i in s.fetch(date(2025, 12, 1))] == ["A circular"]
    assert len(s.problems) == 1 and s.problems[0].startswith("2025")
    with site(("x", 502)):
        fails(gst_customs.CbicGstCirculars().fetch, date(2026, 12, 1))
        fails(pib.PibMca().fetch, date(2026, 12, 1))
        fails(rbi.RBIPressReleases().fetch, date(2026, 12, 1))


def test_pib_renamed_ministry_shows():
    with site(_pib_page("Ministry of Company Affairs", "First")), today_is(pib, date(2026, 12, 29)):
        assert "renamed" in fails(pib.PibMca().fetch, date(2026, 12, 1))


def test_unreadable_pages_fail():
    for cls in (rbi.RBINotifications, rbi.RBIMaster, rbi.RBIPressReleases, labour.EPFOCirculars, labour.ESICCirculars,
                certin.CertInGuidelines, icai_audit.IcaiCommittees):
        with site(EMPTY):
            fails(cls().fetch, OLD)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
