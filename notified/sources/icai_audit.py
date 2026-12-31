"""ICAI announcements & open exposure drafts; NFRA circulars, orders, consultation papers, press briefs."""
from __future__ import annotations

import re
from datetime import date

from .. import http
from ..dates import find_date, parse_date
from .base import Source

ICAI = "https://www.icai.org"
NFRA = "https://nfra.gov.in"  # note: the www. host resets connections; bare domain works


def _clean(s: str) -> str:
    return " ".join((s or "").replace("\xa0", " ").split())


class IcaiAnnouncements(Source):
    id = "icai_announcements"
    regulator = "ICAI"
    name = "ICAI - Announcements"
    group = "ICAI & Audit"
    homepage = f"{ICAI}/category/announcements"
    max_pages = 15

    def fetch(self, since: date):
        items, seen = [], set()
        for page in range(1, self.max_pages + 1):
            url = self.homepage if page == 1 else f"{self.homepage}/{page}"
            try:
                b, _ = http.soup(url)
                lis = b.select("ul.list-group li.list-group-item")
                if not lis:   # the archive goes back years, so this is never simply the end
                    raise RuntimeError(f"ICAI listing has no entries: {url}")
            except Exception as e:  # noqa: BLE001
                if page == 1:
                    raise
                self.problem(f"page {page}", e)
                break
            oldest = None
            for li in lis:
                a = li.find("a", href=True)
                if not a:
                    continue
                text = _clean(a.get_text(" "))
                m = re.search(r"\s*-\s*\((\d{1,2}-\d{1,2}-\d{4})\)\s*$", text)
                d = parse_date(m.group(1)) if m else find_date(text)
                title = text[: m.start()] if m else text
                link = http.absolute(ICAI + "/", a["href"])
                if link in seen:
                    continue
                seen.add(link)
                if d:
                    oldest = d if oldest is None else min(oldest, d)
                if d and d < since:
                    continue
                low = title.lower()
                doc_type = ("Exposure Draft" if "exposure draft" in low else
                            "Announcement")
                items.append(self.item(title=title.rstrip(" ."), date=d, url=link, doc_type=doc_type,
                                       pdf_url=link if link.lower().endswith(".pdf") else ""))
            if oldest and oldest < since:
                break
        else:
            self.problem(f"more than {self.max_pages} pages; the oldest were not read")
        return items

    def resolve_pdf(self, item):
        if "icai.org/post/" not in item.url:
            return ""
        b, _ = http.soup(item.url)
        a = b.find("a", href=re.compile(r"\.pdf($|\?)", re.I))
        return http.absolute(item.url, a["href"]) if a else ""


class IcaiOpenExposureDrafts(Source):
    """Exposure drafts currently open for comment (undated; the title carries the deadline where ICAI gives one).

    The directory page links to one page per board. A board page lists its drafts either in a table (title | last
    date) or as plain links, sometimes one page further down ("Exposure Drafts of Indian Accounting Standards").
    ICAI comments out drafts whose period is over, so with nothing open these pages are properly empty."""
    id = "icai_exposure_drafts"
    regulator = "ICAI"
    name = "ICAI - Exposure Drafts open for comment"
    group = "ICAI & Audit"
    homepage = f"{ICAI}/category/list-of-exposure-drafts"
    max_depth = 4

    _DEADLINE_RX = re.compile(r"\(?\s*(?:comments?\s+(?:to be \w+\s+)?by|last date (?:for|of) comments?\s*:?)\s*([^)]+)\)?\s*$",
                              re.I)
    # Links that may lead to a further list rather than to a draft; only reading the page tells them apart...
    _MAYBE_LIST_RX = re.compile(r"exposure\s+drafts\b|documents\b|/post/\d+$", re.I)
    # ...except these, which are never the title of one draft.
    _LIST_RX = re.compile(r"^exposure\s+drafts\b|\bdocuments\s+issued\s+for\s+comments?\b", re.I)
    _COMMENT_FORM_RX = re.compile(r"^(?:#|mailto:|javascript:)|/comments/|forms\.gle|docs\.google\.com/forms", re.I)
    _GENERIC_RX = re.compile(r"^(?:click|here|download|view|read|pdf|link)\b", re.I)

    @staticmethod
    def _url(base: str, href: str) -> str:
        # post.html?post_id=N only redirects to /post/N, over plain http
        return re.sub(r"/post\.html\?post_id=(\d+)", r"/post/\1", http.absolute(base, href))

    def _read(self, b, url: str) -> tuple[list, list, bool]:
        """(drafts, links to look behind, is this page a list?) of one page. Both are (title, deadline text, link)."""
        drafts, further, is_list = [], [], False
        for a in b.select("table a[href]"):
            if self._COMMENT_FORM_RX.search(a["href"]):   # every draft's own page links to these
                continue
            title, link = _clean(a.get_text(" ")), self._url(url, a["href"])
            if re.match(r"archives?\b", title, re.I):
                is_list = True
                continue
            cell, tr = a.find_parent("td"), a.find_parent("tr")
            others = [td for td in (tr.find_all("td", recursive=False) if tr else []) if td is not cell]
            if not title or self._GENERIC_RX.match(title):   # "Click here": the words around it name the draft
                title = _clean((a.find_parent("li") or tr or a).get_text(" ")) or link
            texts = [_clean(td.get_text(" ")) for td in others]
            deadline = next((t for t in reversed(texts) if parse_date(t)), "")
            m = None if deadline else self._DEADLINE_RX.search(title)
            if m:
                title, deadline = title[: m.start()].rstrip(" ,-"), _clean(m.group(1))
            is_list = is_list or bool(deadline or a.find_parent("li"))
            entry = (title, deadline, link)
            page = link.startswith(f"{ICAI}/post/") or link.startswith(f"{ICAI}/category/")
            if page and not others and (self._MAYBE_LIST_RX.search(title) or self._MAYBE_LIST_RX.search(link)):
                further.append(entry)
            else:
                drafts.append(entry)
        return drafts, further, is_list

    def fetch(self, since: date):
        b, _ = http.soup(self.homepage)
        level = {}
        for a in b.find_all("a", href=re.compile(r"/post/.*(exposure|exp-draft|-ed-)", re.I)):
            level[self._url(ICAI + "/", a["href"])] = (_clean(a.get_text(" ")), "", "")
        if not level and "exposure draft" not in _clean(b.get_text(" ")).lower():
            raise RuntimeError("ICAI exposure draft directory not found (layout changed?)")
        items, seen, visited, last = [], set(), set(), None

        def add(title, deadline_txt, link, board):
            deadline = parse_date(deadline_txt)
            if link in seen or (deadline and deadline < date.today()):
                return
            seen.add(link)
            items.append(self.item(
                title=f"{title} (comments by {deadline_txt})" if deadline_txt else title,
                date=None, url=link, doc_type="Exposure Draft", ref_no=board,
                pdf_url=link if link.lower().endswith(".pdf") else ""))

        asked = read = 0
        for _ in range(self.max_depth):
            queue, level = level, {}
            for url, (title, deadline, board) in queue.items():
                if url in visited:
                    continue
                visited.add(url)
                name = re.sub(r"^Exposure Drafts?\s+(of .*?\s+)?issued by\s+(the\s+)?", "", title, flags=re.I)
                asked += 1
                try:
                    pb, _ = http.soup(url)
                except Exception as e:  # noqa: BLE001 - one bad page shouldn't drop the rest
                    self.problem(name, e)
                    last = e
                    continue
                read += 1
                drafts, further, is_list = self._read(pb, url)
                if not is_list and not self._LIST_RX.search(title):
                    add(title, deadline, url, board)   # not a list after all: the page is the draft
                for d in drafts:
                    add(*d, board or name)
                for t, d, link in further:
                    level.setdefault(link, (t, d, board or name))
        for url, (title, _, _) in level.items():
            if url not in visited:
                self.problem(f"{title}: listed too deep to be read")
        if asked and not read:
            raise last or RuntimeError("no ICAI exposure draft page could be read")
        return items


class _NfraCategory(Source):
    regulator = "NFRA"
    group = "ICAI & Audit"
    slug = ""
    also: tuple[tuple[str, str], ...] = ()   # (slug, doc_type) of further categories read into the same source
    doc_type = ""
    max_pages = 5

    @property
    def homepage(self) -> str:  # type: ignore[override]
        return f"{NFRA}/document-category/{self.slug}/"

    def fetch(self, since: date):
        items = self._listing(self.homepage, since, self.doc_type)
        for slug, doc_type in self.also:
            try:
                items += self._listing(f"{NFRA}/document-category/{slug}/", since, doc_type)
            except Exception as e:  # noqa: BLE001 - keep what the other categories gave
                self.problem(f"{doc_type}s", e)
        return items

    def _listing(self, base: str, since: date, doc_type: str) -> list:
        items, seen = [], set()
        for page in range(1, self.max_pages + 1):
            url = base if page == 1 else f"{base}page/{page}/"   # page N is only asked for when page N-1 links to it
            try:
                b, _ = http.soup(url)
                rows = [tr for tr in b.find_all("tr") if tr.find("td")]
                if not rows:
                    raise RuntimeError(f"NFRA listing has no table rows: {url}")
            except Exception as e:  # noqa: BLE001
                if page == 1:
                    raise
                self.problem(f"{doc_type}s page {page}", e)
                break
            oldest = None
            for tr in rows:
                tds = tr.find_all("td")
                title = _clean(tds[0].get_text(" "))
                d = None
                for td in tds[1:]:
                    d = parse_date(_clean(td.get_text(" ")))
                    if d:
                        break
                pdf = next((a["href"] for a in tr.find_all("a", href=True) if ".pdf" in a["href"].lower()), "")
                link = http.absolute(url, pdf or next((a["href"] for a in tr.find_all("a", href=True)), url))
                key = (title, link)
                if not title or key in seen:
                    continue
                seen.add(key)
                if d:
                    oldest = d if oldest is None else min(oldest, d)
                if d and d < since:
                    continue
                items.append(self.item(title=title, date=d, url=link, doc_type=doc_type,
                                       pdf_url=link if pdf else ""))
            if (oldest and oldest < since) or not b.find("a", href=re.compile(rf"/page/{page + 1}/?$")):
                break
        else:
            self.problem(f"more than {self.max_pages} pages of {doc_type}s; the oldest were not read")
        return items


class NfraCirculars(_NfraCategory):
    id, name, slug, doc_type = "nfra_circulars", "NFRA - Circulars", "circulars", "Circular"


class NfraOrders(_NfraCategory):
    id, name, slug, doc_type = "nfra_orders", "NFRA - Orders", "orders", "Order"


class NfraConsultation(_NfraCategory):
    id, name, slug, doc_type = "nfra_consultation", "NFRA - Consultation Papers", "consultation-papers", "Consultation Paper"


class NfraInspection(_NfraCategory):
    id, name, slug, doc_type = "nfra_inspection", "NFRA - Inspection / AQR Reports", "inspection-reports", "Inspection Report"
    also = (("audit-quality-review-aqr-report", "AQR Report"),
            ("financial-reporting-quality-review-frqr-report", "FRQR Report"),
            ("inspection-guidelines", "Guidelines"))


class NfraPress(_NfraCategory):
    id, name, slug, doc_type = "nfra_press", "NFRA - Press Briefs", "press-release", "Press Release"


class IcaiNotifications(IcaiAnnouncements):
    """ICAI's own notifications (regulations, new branches, course/assessment notifications)."""
    id = "icai_notifications"
    name = "ICAI - Notifications"
    homepage = f"{ICAI}/category/notifications"
    max_pages = 3


# Student / staff facing pages that never carry professional updates.
_SKIP_COMMITTEES = {"board-of-studies", "board-of-studies-operations", "career-counselling-committee",
                    "editorial-board", "public-relations-committee", "examination-committee", "sports-committee"}
_DATED_SUFFIX = re.compile(r"\s*-?\s*\((\d{1,2}[-./]\d{1,2}[-./]\d{4})\)\s*$")


class IcaiCommittees(Source):
    """Every ICAI board and committee page (AASB, ASB, Direct Taxes, GST & Indirect Taxes, Ethical Standards,
    Peer Review, Sustainability Reporting, ...). Much of it is events and courses; the tagger marks those
    'Events & CPE' so they can be hidden."""
    id = "icai_committees"
    regulator = "ICAI"
    name = "ICAI - Boards & committees"
    group = "ICAI & Audit"
    homepage = f"{ICAI}/category/standing"
    undated_baseline = True

    def _committees(self) -> dict[str, str]:
        out: dict[str, str] = {}
        for listing in ("standing", "non-standing"):
            try:
                b, _ = http.soup(f"{ICAI}/category/{listing}")
            except Exception as e:  # noqa: BLE001
                self.problem(f"{listing} committees", e)
                continue
            for a in b.find_all("a", href=re.compile(r"/category/[a-z0-9-]+(committee|board|group)[a-z0-9-]*/?$")):
                slug = a["href"].rstrip("/").rsplit("/", 1)[-1]
                if slug not in _SKIP_COMMITTEES:
                    out.setdefault(slug, _clean(a.get_text(" ")))
        if not out:
            raise RuntimeError("ICAI committee directory not found (layout changed?)")
        return out

    def fetch(self, since: date):
        items, seen, boxes, last = [], set(), 0, None
        for slug, committee in self._committees().items():
            try:
                b, _ = http.soup(f"{ICAI}/category/{slug}")
            except Exception as e:  # noqa: BLE001 - one committee page down shouldn't drop the rest
                self.problem(committee, e)
                last = e
                continue
            box = b.select_one("ul.announcement_member")  # the committee's "What's New" list
            if not box:
                continue
            boxes += 1
            for a in box.find_all("a", href=True):
                text = _clean(a.get_text(" "))
                if len(text) < 15:
                    continue
                # posts carry no posting date; use a "(dd-mm-yyyy)" suffix if present, else a date in the text
                # (usually the event date). Undated items in "What's New" are current by definition.
                m = _DATED_SUFFIX.search(text)
                d = parse_date(m.group(1)) if m else find_date(text)
                if d and d < since:
                    continue
                if d and d > date.today() and (d - date.today()).days > 120:
                    d = None  # far-future date in text (e.g. a deadline) isn't a posting date
                link = http.absolute(ICAI + "/", a["href"])
                title = (text[: m.start()] if m else text).rstrip(" .-")
                key = (title.lower(), d)
                if key in seen:  # the same post often appears on several committee pages
                    continue
                seen.add(key)
                items.append(self.item(title=title, date=d, url=link, doc_type="Announcement", ref_no=committee,
                                       pdf_url=link if link.lower().endswith(".pdf") else ""))
        if not boxes:
            raise last or RuntimeError("no What's New list on any ICAI committee page (layout changed?)")
        return items

    def resolve_pdf(self, item):
        return IcaiAnnouncements.resolve_pdf(self, item)


SOURCES = (IcaiAnnouncements, IcaiNotifications, IcaiCommittees, IcaiOpenExposureDrafts,
           NfraCirculars, NfraOrders, NfraConsultation, NfraInspection, NfraPress)
