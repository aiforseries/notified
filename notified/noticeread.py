"""Reads a notice PDF on this PC: which client, what kind, the reference, the dates and the amounts.

It never guesses. A field that could be read two ways stays blank, because a blank is seen and typed in, and a wrong reply
date is not noticed until it is late. The user confirms everything before it is used."""
from __future__ import annotations

import io
import logging
import re
import time
import unicodedata
from datetime import date
from decimal import Decimal
from pathlib import Path

from .clients import Problem, same_name, squash

log = logging.getLogger("notified")

MAX_TEXT = 20000
MAX_PAGES = 15       # an order can run to hundreds; the first pages say what it is, the last who signed it and by when
TAIL_PAGES = 3
MAX_SECONDS = 20

# ---------------------------------------------------------------- numbers of the law

GSTIN = re.compile(r"(?<![0-9A-Za-z])\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z][A-Z][0-9A-Z](?![0-9A-Za-z])")
PAN = re.compile(r"(?<![0-9A-Za-z])[A-Z]{3}[ABCFGHJLPT][A-Z]\d{4}[A-Z](?![0-9A-Za-z])")
_DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def gstin_ok(s: str) -> bool:
    """Whether the last character is the right check digit for the other fourteen."""
    if not GSTIN.fullmatch(s):
        return False
    total = 0
    for i, ch in enumerate(s[:14]):
        n = _DIGITS.index(ch) * (i % 2 + 1)
        total += n // 36 + n % 36
    return s[14] == _DIGITS[-total % 36]


# ---------------------------------------------------------------- dates and amounts

_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")
_FULL = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
_MON = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
# day first, always: 12/28/2026 is not turned round, it is no date
DATE = (r"(?<![\d/.\-])(?:\d{1,2}\s?[-/.]\s?\d{1,2}\s?[-/.]\s?(?:\d{4}|\d{2})(?![\d/]|[-.]\d)"
        r"|\d{4}-\d{2}-\d{2}(?!\d)"
        rf"|\d{{1,2}}\s?(?:st|nd|rd|th)?[\s\-.,/]*(?:day\s+of\s+|of\s+)?{_MON}\b[\s\-.,/']*(?:\d{{4}}|\d{{2}})(?!\d))"
        rf"|\b{_MON}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}(?!\d)")


def to_day(s: str) -> date | None:
    s = " ".join(s.split())
    try:
        if m := re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)", s):
            return date(int(m[1]), int(m[2]), int(m[3]))
        if m := re.fullmatch(r"(\d{1,2})\s?[-/.]\s?(\d{1,2})\s?[-/.]\s?(\d{2,4})", s):
            d, mon, y = int(m[1]), int(m[2]), int(m[3])
        elif m := re.fullmatch(rf"({_MON})\s+(\d{{1,2}})\D*(\d{{4}})", s, re.I):
            d, mon, y = int(m[2]), _MONTHS.index(m[1][:3].lower()) + 1, int(m[3])
        elif m := re.fullmatch(rf"(\d{{1,2}}).*?({_MON})\D*(\d{{2,4}})", s, re.I):
            d, mon, y = int(m[1]), _MONTHS.index(m[2][:3].lower()) + 1, int(m[3])
        else:
            return None
        return date(y + 2000 if y < 100 else y, mon, d)
    except ValueError:
        return None


_CUR = r"(?:Rs\.?|₹|INR|`|Rupees)"
_NUM = r"\d{1,3}(?:,\d{2,3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?"
_SUM = rf"{_CUR}\s*:?\s*({_NUM})(?![\d,]*\d)\s*(?:/-|/=)?\s*(lakhs?|lacs?|crores?|cr\b)?"
_NIL = {"-", "--", "nil", "nil."}


def _amount(num: str, unit: str = "") -> Decimal:
    k = {"l": 100_000, "c": 10_000_000}.get((unit or "")[:1].lower(), 1)
    return Decimal(num.replace(",", "")) * k


def _out(d: Decimal | None):
    return None if d is None else int(d) if d == d.to_integral_value() else float(round(d, 2))


# ---------------------------------------------------------------- the PDF

def _tidy(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).replace("\r\n", "\n").replace("\r", "\n").replace("\u200b", "").replace("\t", "  ")
    # the page counts a character beyond U+FFFF as two, which would shift the highlights
    s = re.sub("[\U00010000-\U0010ffff\ud800-\udfff]", "?", re.sub("[\x00-\x09\x0b-\x1f\x7f]", "", s))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in s.split("\n"))).strip()


def _extract(raw: bytes) -> dict:
    """{pages, locked, texts: [plain], rows: [as laid out], tail: index of the first page read from the end}."""
    from pypdf import PdfReader
    from pypdf.errors import DependencyError
    out = {"pages": 0, "locked": False, "texts": [], "rows": [], "tail": 0}
    noise = logging.getLogger("pypdf")
    level = noise.level
    noise.setLevel(logging.CRITICAL)
    try:
        try:
            r = PdfReader(io.BytesIO(raw), strict=False)
            if r.is_encrypted and not r.decrypt(""):   # many are only locked against changes, and open without a password
                return {**out, "locked": True}
            out["pages"] = len(r.pages)
        except DependencyError:   # AES, which pypdf only opens with the cryptography package
            return {**out, "locked": True}
        n, stop = out["pages"], time.monotonic() + MAX_SECONDS
        size, first = 0, []
        for i in range(min(n, MAX_PAGES)):
            if size > MAX_TEXT or time.monotonic() > stop:
                break
            first.append(i)
            size += _page(r, i, out, stop)
        out["tail"] = len(first)
        for i in range(max(len(first), n - TAIL_PAGES), n):
            if time.monotonic() > stop:
                break
            _page(r, i, out, stop)
    except Exception as e:  # noqa: BLE001 - a damaged PDF: whatever was read so far still helps
        log.info("notice: the PDF could not be read to the end (%s)", type(e).__name__)
    finally:
        noise.setLevel(level)
    return out


def _page(r, i: int, out: dict, stop: float) -> int:
    texts = []
    for mode in ("plain", "layout"):
        try:
            # by the layout, a table's label and its figure are on one line whatever order the file has them in
            t = r.pages[i].extract_text() if mode == "plain" else r.pages[i].extract_text(extraction_mode="layout", layout_mode_space_vertically=False)
        except Exception:  # noqa: BLE001 - one bad page, or a font the layout mode can't measure
            t = ""
        texts.append(_tidy(t or ""))
        if time.monotonic() > stop:
            break
    out["texts"].append(texts[0])
    out["rows"].append(texts[1] if len(texts) > 1 else "")
    return len(texts[0])


def _readable(s: str) -> bool:
    """False for a scan, also one that carries only a signature stamp, and for a font whose letters come out as nonsense."""
    s = re.sub(r"(?i)digitally signed.*|signature (?:not )?(?:verified|valid).*|^\W*(?:date|reason|location)\s*:.*", "", s, flags=re.M)
    words = re.findall(r"[A-Za-z]{2,}", s)
    known = sum(w.lower() in ("the", "of", "to", "and", "date", "no", "under", "section", "for", "in", "is", "you", "notice", "tax") for w in words)
    return len(re.findall(r"\w", s)) >= 60 and known >= 3


def like_a_notice(raw: bytes) -> bool:
    """A quick look at the first page: whether reading all of it is worth the wait."""
    from pypdf import PdfReader
    try:
        r = PdfReader(io.BytesIO(raw), strict=False)
        if r.is_encrypted and not r.decrypt(""):
            return False
        text = r.pages[0].extract_text() or ""
    except Exception:  # noqa: BLE001 - whatever it is, it is no notice we can read
        return False
    return bool(re.search(r"\b(?:notice|show\s+cause|intimation)\b", text, re.I) and (GSTIN.search(text) or PAN.search(text) or re.search(r"\bDIN\b|\bARN\b|\bForm\s+GST\b", text, re.I)))


def page_picture(raw: bytes, n: int, width: int = 1600) -> tuple[bytes, int]:
    """(JPEG of page n of a scan, number of pages). A scanned page is one large picture; Problem if there is none."""
    from PIL import Image, ImageOps
    from pypdf import PdfReader
    try:
        r = PdfReader(io.BytesIO(raw), strict=False)
        if r.is_encrypted and not r.decrypt(""):
            raise Problem("This PDF has a password.")
        pages = len(r.pages)
        page = r.pages[min(max(int(n), 1), pages) - 1]
        big = None
        for i, x in enumerate(page.images):
            if i > 20:
                break
            img = x.image
            if img and (big is None or img.width * img.height > big.width * big.height):
                big = img
        if big is None or min(big.size) < 300:
            raise Problem("The page can't be shown here. Open the PDF beside this window.")
        big = ImageOps.exif_transpose(big).convert("RGB").rotate(-int(page.get("/Rotate") or 0) % 360, expand=True)
        big.thumbnail((width, width * 2), Image.LANCZOS)
        out = io.BytesIO()
        big.save(out, "JPEG", quality=80)
        return out.getvalue(), pages
    except Problem:
        raise
    except Exception as e:  # noqa: BLE001 - a picture format nobody here can open
        log.info("notice: no picture of the page (%s)", type(e).__name__)
        raise Problem("The page can't be shown here. Open the PDF beside this window.") from None


def read(path_or_bytes, clients: list[dict], kinds: list[dict], today: date) -> dict:
    """What the notice says, for the user to confirm. A damaged, locked or scanned PDF gives an answer without finds."""
    if isinstance(path_or_bytes, (bytes, bytearray, memoryview)):
        raw = bytes(path_or_bytes)
    else:
        try:
            raw = Path(path_or_bytes).read_bytes()
        except OSError:
            raise Problem("That file could not be opened. Check that it is still there.") from None
    if b"%PDF-" not in raw[:1024]:
        raise Problem("That file isn't a PDF.")
    pdf = _extract(raw)
    head, tail = pdf["texts"][:pdf["tail"]], pdf["texts"][pdf["tail"]:]
    text = "\n\n".join(head)[:MAX_TEXT].rstrip()
    out = {"text": text, "pages": pdf["pages"], "scanned": False, "locked": pdf["locked"], "days": None,
           "found": {"kind": "", "clientId": None, "ref": "", "dated": "", "reply_by": "", "period": "", "to": "", "asked": "",
                     "amounts": {"shown": None, "paid": None, "claimed": None}, "gstin": "", "pan": "", "tan": "", "din": "", "name": "", "points": [], "hearing": None, "amountChoices": []},
           "spans": [], "because": {"client": "", "reply_by": ""}}
    if pdf["locked"] or not _readable("\n".join(pdf["texts"])):
        out.update(text="", scanned=not pdf["locked"])
        return out
    n = _Notice(text, "\n\n".join(tail), "\n".join(pdf["rows"]), today)
    for step in (n.kind, n.client, n.reference, n.dates, n.period, n.officer, n.asked, n.points, n.amounts, n.settle, n.hearing):
        try:
            step(out, clients, kinds)
        except Exception as e:  # noqa: BLE001 - one field that trips over an odd notice must not cost the others
            log.warning("notice: %s failed (%s)", step.__name__, type(e).__name__)
    out["spans"] = sorted(n.spans, key=lambda s: s["start"])
    return out


# ---------------------------------------------------------------- what it says

# words that make a GSTIN or a PAN somebody else's
_OTHERS = re.compile(r"supplier|vendor|counter\s?part|customer|buyer|seller|consign|deductor|payee|transporter|e-?commerce|office of|department|commissionerate"
                     r"|third part|received from|purchase[sd]?|sold to|invoice|copy to|^\W*cc\b", re.I)
_MS = r"(?:M/s\.?|Messrs\.?|Tvl\.?)"
# where the letter itself starts: until there, a name or a number is that of the person written to
_SUBJECT = re.compile(r"^[ \t]*Sub(?:ject)?\b", re.I | re.M)
_BODY = re.compile(r"^[ \t]*(?:\(?\d+[.)]?[ \t]+)?(?:(?:sir|dear|respected|madam|whereas|please|kindly|in connection|in exercise|with reference|on (?:verification|scrutiny|comparison|examination)"
                   r"|you (?:are|have)|(?:this|it) (?:is|has))\b)", re.I | re.M)
_PROSE = re.compile(r"^(?:[^\n]*?(?<!\w)[a-z]{2,}(?!\w)){6}", re.M)
# lines that quote other papers: "Ref: 1. ASMT-10 dated ... 2. Your reply ..."
_REFS = re.compile(r"^[ \t]*Ref(?:erences?)?[ \t]*[:.\-][^\n]*(?:\n[ \t]*\(?\d{1,2}[.)][^\n]*)*", re.I | re.M)
# the paper is an order or a demand, not a notice to reply to: the remedy is an appeal, with a time limit of its own
_ORDER = re.compile(r"^\W*(?:(?i:sub(?:ject)?)\W+)?(?:(?!Notice|NOTICE|Show|SHOW|Intimation|INTIMATION|Draft|DRAFT)[A-Z][\w/()\-]*[ \t]+|(?:of|the|and|for)[ \t]+){0,6}(?:Order|ORDER)\b(?![ \t]*(?i:no|number|date|ref))"
                    r"|^\W*(?:(?i:sub(?:ject)?)\W+)?(?=[A-Z])(?i:notice[ \t]+of[ \t]+demand|demand[ \t]+notice)\b", re.M)
_FORM = re.compile(r"^\W*form[\s\-]*(?:gst[\s\-]*)?([a-z]{3,4}[\s\-–]*\d{1,2}(?:[\s\-]?[a-c]\b)?)", re.I | re.M)
_TITLE = re.compile(r"^[ \t(]*(?:sub(?:ject)?\b|(?:show[\s\-]+cause[ \t]+)?notice\b|intimation\b|communication\b|(?<=\()issued under\b)[^\n]*", re.I | re.M)
_LATER = r"[^.\n]{0,60}\b(?:initiated|separately|may follow|will follow)\b"   # "Penalty proceedings u/s 270A are initiated separately"
_ASKS = r"(?:repl(?:y|ies)|respon[ds]e?|explain|explanation|submi(?:t|ssions?)|furnish|compl(?:y|iance)|produce|show\s+cause|clarif\w+|represent\w*|attend|rectify|objections?)"
_PAST = re.compile(r"\b(?:failed to|did not|had|(?:was|were) (?:\w+ )?(?:asked|required|requested|given|directed|issued|granted)|earlier|previous(?:ly)?|already|reminder|vide)\b", re.I)
_OFFICER = (r"(?:(?:Principal|Chief|Additional|Addl\.?|Joint|Jt\.?|Deputy|Dy\.?|Assistant|Asstt?\.?)\s+)*"
            r"(?:Commissioner|Director)(?:\s+of\s+(?:Income[\s-]*Tax|Central\s+Tax|State\s+Tax|(?:Central\s+)?GST|CGST|Commercial\s+Taxes))?"
            r"|(?:Inspecting\s+)?(?:Superintendent|Appraiser)(?:\s+of\s+(?:Central\s+Tax|(?:Central\s+)?GST|CGST))?"
            r"|(?:Assistant\s+|Deputy\s+)?(?:State\s+Tax|Commercial\s+Tax|Sales\s+Tax|GST|Goods\s+and\s+Services\s+Tax)\s+Officer"
            r"|Income[\s-]*Tax\s+Officer|Assessing\s+Officer|Proper\s+Officer|Assessment\s+Unit|National\s+Faceless\s+(?:Assessment|Penalty|Appeal)\s+Centre"
            r"|ITO|ACIT|DCIT|JCIT")
_PLACE = re.compile(r"\b(?:Range|Division|Ward|Circle|Zone|Commissionerate|Charge|Unit|Audit|Sector|Section|Centre|Nodal|Office|Floor|Road|Building|Bhavan|Bhawan|Income[\s-]*Tax"
                    r"|Department|Central\s+Tax|State\s+Tax|CGST|GST)\b", re.I)

_ABOUT = {"GST": r"GST|(?i:goods and services tax)", "Income tax": r"(?i)income[\s-]*tax|assessment year", "TDS": r"\bTDS\b|\bTCS\b|\bTAN\b|TRACES|(?i:deducted at source)"}


class _Notice:
    def __init__(self, text: str, tail: str, rows: str, today: date):
        self.text, self.today = text, today
        self.all = text + ("\n\n" + tail if tail else "")
        self.rows = rows
        self.wrap = min(70, max(map(len, self.all.split("\n")), default=0) * 0.6)
        self.spans: list[dict] = []
        self.dated: date | None = None
        self.area = ""
        self.to = re.search(r"^[ \t]*To\b[\s,:.]*", text, re.M)
        start = self.to.end() if self.to else 0
        self.body = min((m.start() for rx in (_SUBJECT, _BODY, *([_PROSE] if self.to else [])) if (m := rx.search(text, start))), default=len(text))
        self.refs = [m.span() for m in _REFS.finditer(text)]

    # ---------- helpers ----------
    def mark(self, field: str, start: int, end: int):
        if 0 <= start < end <= len(self.text) and not any(s["field"] == field and s["start"] == start for s in self.spans):
            self.spans.append({"field": field, "start": start, "end": end})

    def mark_words(self, field: str, words: str):
        """For something found by its place in a table: where the same words are in the page's text."""
        parts = [re.escape(w) for w in words.split()]
        m = re.search(r"(?<!\w)" + r"\s+".join(parts) + r"(?!\w)", self.text) if parts else None
        if m:
            self.mark(field, *m.span())

    def before(self, at: int, n: int) -> str:
        return self.all[max(0, at - n):at]

    def below(self, label: str, value: str) -> set[str]:
        """In a table with its headings on top: what stands under a heading, row after row, by the layout."""
        lines, got = [x for x in self.rows.split("\n") if x.strip()], set()
        for i, a in enumerate(lines):
            for m in re.finditer(rf"(?i)(?:^|(?<=\s\s))\s*({label})[\s:.\-]*(?=\s\s|$)", a):
                lo, hi = m.span(1)
                for b in lines[i + 1:]:
                    hit = [v[0] for v in re.finditer(r"\S+(?: \S+)*", b) if v.start() < hi and v.end() > lo and re.fullmatch(value, v[0], re.I)]
                    if not hit:
                        break
                    got.update(hit)
        return got

    def quoted(self, at: int) -> bool:
        """Whether this place is in the list of papers that the notice refers to."""
        return any(a <= at < b for a, b in self.refs)

    def sentence(self, at: int, end: int, reach: int = 350) -> tuple[int, int]:
        """Where the sentence around a find starts and stops. "No. 5" and "Rs. 5" don't end one."""
        lo, hi = max(0, at - reach), min(len(self.all), end + reach)
        stop = re.compile(r"(?<!\bNo)(?<!\bRs)(?<!\bSl)(?<!\bM/s)(?<!\bu/s)(?<!\bSr)(?<!\bRef)(?<!\bDt)(?<!\bvs)[.;?!]\)?\s+(?=[A-Z(\"'\d])|\n\s*\n|\n(?=\s*(?:\(?[a-z0-9]{1,3}[.)]\s))")
        for m in stop.finditer(self.all, lo, at + 1):   # one more, to see the capital the next sentence starts with
            lo = min(m.end(), at)
        m = stop.search(self.all, end, hi)
        hi = m.start() + (self.all[m.start()] in ".;?!") if m else hi
        # a line that stops well before the margin is a heading, a label or a table, not a sentence that runs on
        ends = [m.start() for m in re.finditer(r"\n", self.all[:hi]) if m.start() >= lo and m.start() - self.all.rfind("\n", 0, m.start()) <= self.wrap]
        lo = max((e + 1 for e in ends if e < at), default=lo)
        hi = min((e for e in ends if e >= end), default=hi)
        return lo, hi

    # ---------- which notice ----------
    def kind(self, out, clients, kinds):
        """By the form's number in the heading, then the section in the heading, then the words. Two kinds that fit
        equally well: blank."""
        top = re.compile(r"^[^\n]*$", re.M)
        best: list[tuple[int, int, int, str, tuple[int, int]]] = []   # rank, position, -length, id, span
        early = len(self.text[:1800])
        named = next((m[1] for m in _FORM.finditer(self.text[:600])), "")
        if named and not any(re.fullmatch(_form_rx(f), re.sub(r"\s+", " ", named), re.I) for k in kinds for f in k.get("forms") or []):
            return   # DRC-07, REG-19, ASMT-13: the app has no reply for these
        own = self._title(early)
        for k in kinds:
            for f in k.get("forms") or []:
                rx = re.compile(_form_rx(f), re.I)
                for m in rx.finditer(self.text):
                    if self.quoted(m.start()):
                        continue
                    line = next(top.finditer(self.text, self.text.rfind("\n", 0, m.start()) + 1))[0]
                    alone = len(re.sub(r"(?i)form|gst|notice|\W", "", line.replace(m[0], ""))) <= 12
                    said = re.search(r"(?i)\b(?:reply|response|furnish|file|submit\w*|using|refer\w*|earlier|issued|intimation|vide|in)\b[^.\n]{0,60}$", self.text[:m.start()])
                    rank = 0 if alone and m.start() < early else 1 if m.start() < 500 and not said else 9
                    if rank < 9:
                        best.append((rank, m.start(), -len(f), k["id"], m.span()))
                        break
            about = _ABOUT.get(k.get("area") or "")   # section 73 of another Act, or "short payment" of another tax, says nothing
            if about and not re.search(about, self.text):
                continue
            for s in k.get("sections") or []:
                for m in _section_rx(s).finditer(self.text[:early]):
                    if self.quoted(m.start()) or re.match(_LATER, self.text[m.end():], re.I) or own and not any(a <= m.start() < b for a, b in own):
                        continue
                    lead = self.text[max(0, m.start() - 110):m.start()]
                    if not own and re.search(r"(?i)(?:\bissued|\bdated|\bearlier|\bpassed|\bcompleted|\bfiled|\bin response to|\breturn(?:ed)? (?:of income )?)[^.\n]{0,40}$", lead):
                        continue
                    # "Notice under section 143(2)": the heading or the subject, not a mention on the way
                    titled = own or re.search(r"(?i)(?:notice|order|intimation|summons|penalty|proceedings?|letter|communication|information|adjustment)\b[^.]{0,90}$", lead)
                    if titled:
                        best.append((2, m.start(), -len(s), k["id"], m.span()))
                        break
            for w in k.get("words") or [] if not own else []:   # a heading that names a section says it better
                parts = re.findall(r"\w+", w)
                if not parts:
                    continue
                m = re.search(r"(?<!\w)" + r"\W+".join(map(re.escape, parts)) + rf"(?!\w)(?!{_LATER})", self.text[:early], re.I)
                if m:
                    best.append((3, 0, 0, k["id"], m.span()))
        if not best:
            return
        # two forms in one heading ("FORM GST DRC-01" over "[See rule 100(2)]"): the first is the title. The same for sections.
        rank = min(b[0] for b in best)
        if rank and (_ORDER.search(self.text[:early]) or re.search(r"(?i)\b(?:profession(?:al)? tax|provident fund|state insurance)\b", self.text[:600])):
            return
        same = sorted(b for b in best if b[0] == rank)
        if rank == 3 and len({b[3] for b in same}) > 1:   # words are weaker: the kind most of its words fit, if there is one
            votes = {i: sum(b[3] == i for b in same) for i in {b[3] for b in same}}
            most = [i for i, v in votes.items() if v == max(votes.values())]
            if len(most) > 1:
                return
            same = [b for b in same if b[3] == most[0]]
        first = same[0]
        if any(b[:3] == first[:3] and b[3] != first[3] for b in same):
            return
        out["found"]["kind"] = first[3]
        self.area = next((k.get("area") or "" for k in kinds if k["id"] == first[3]), "")
        self.mark("kind", *first[4])

    def _title(self, early: int) -> list[tuple[int, int]]:
        """Where the heading and the subject name the sections the notice is under. One with a date is an earlier notice's."""
        got = []
        for t in _TITLE.finditer(self.text[:early]):
            end = t.end()
            if len(t[0]) > self.wrap:   # it runs on in the next line
                end = max(self.text.find("\n", end + 1), end)
            for m in re.finditer(r"(?i)(?<!\w)(?:sections?|sec\.?|u/s\.?)\s*\d+\w*(?:\s*\(\w+\))*(?:\s*(?:r\.?\s?w\.?\s?s?\.?|read with|and|&|/|,)\s*(?:sections?\s*)?\d+\w*(?:\s*\(\w+\))*)*", self.text[t.start():end]):
                got.append((bool(re.match(r"(?i)[^.\n\-–]{0,40}\bdated\b", self.text[t.start() + m.end():])), t.start() + m.start(), t.start() + m.end()))
        fresh = [g[1:] for g in got if not g[0]]
        return fresh or [g[1:] for g in got]

    # ---------- whose it is ----------
    def _own(self, rx: re.Pattern, label: str, valid=lambda s: True) -> tuple[str, list[str]]:
        """The one number that the notice gives as that of the person it is for, or "", and every number in it."""
        to = self.to
        seen: dict[str, int] = {}
        for m in rx.finditer(self.text):
            if not valid(m[0]):
                continue
            line = self.text[self.text.rfind("\n", 0, m.start()) + 1:m.start()]
            lead = self.before(m.start(), 70)
            labelled = re.search(rf"(?i){label}[^\n\w]*(?:\n\s*)?(?:(?:no|number|of the (?:taxpayer|assessee|registered person)|/\s?\w+(?:\s\w+)?|\(\w+\))[\W]*)*$", lead)
            # "GSTIN of the supplier" may be on the line before
            others = _OTHERS.search(line) or labelled and not line.strip() and _OTHERS.search(re.sub(r"\s+", " ", lead[-45:]))
            points = 0
            if others or self._of_another(m.start()):
                points = -5
            elif m.start() < self.body:
                points = 5 if labelled and to and 0 <= m.start() - to.end() < 450 else 3 if labelled else 1 if to and m.start() >= to.end() else 0
            elif labelled and not re.search(r"\w.*?\S(?<!\s\s)$", re.sub(rf"(?i){label}.*$", "", line[-200:])):
                points = 3   # a line of its own further down, not a mention on the way
            seen[m[0]] = max(seen.get(m[0], -9), points)
        good = [k for k, v in seen.items() if v > 0]
        top = [k for k in good if seen[k] == max(seen.values())]
        return (top[0] if len(top) == 1 else ""), list(seen)

    def _of_another(self, at: int) -> bool:
        """"M/s Balaji Steels (GSTIN 33...)" on the way in a sentence: the number is that of whoever is named there."""
        lead = self.before(at, 170)
        m = None
        for m in re.finditer(rf"(?<!\w){_MS}\s+(?=[A-Z])", lead):
            pass
        if not m or re.search(r"[.;]\s+(?=[A-Z])(?<!\bLtd\.\s)(?<!\bPvt\.\s)|\n[ \t]*(?=GSTIN|PAN\b|Sub)|\n\s*\n", lead[m.end():]):
            return False
        return at - len(lead) + m.start() >= self.body or self._second(at - len(lead) + m.start()) or bool(re.sub(r"^\s*To\b[\s,:.]*", "", lead[lead.rfind("\n", 0, m.start()) + 1:m.start()]).strip())

    def _second(self, at: int) -> bool:
        """Somebody was already named after "To", so the next "M/s" is another, also where a sentence wraps before it."""
        return bool(self.to and re.search(rf"(?<!\w){_MS}\s+[A-Z]", self.text[self.to.end():at]))

    def client(self, out, clients, kinds):
        found = out["found"]
        gstin, gstins = self._own(GSTIN, r"GSTIN(?:\s*/\s*(?:UIN|ID|Temporary ID))*", gstin_ok)
        pan, pans = self._own(PAN, r"\bPAN\b")
        named = self._named(clients)
        if not gstin:   # nothing says whose they are: only with the name to go by
            sure = [g for g in gstins if any(g in _gstins(c) for c in named)]
            gstin = sure[0] if len(sure) == 1 else ""
        if not pan and gstin:
            pan = gstin[2:12]
        whose = [c for c in clients if gstin in _gstins(c) or pan in _pans(c)]
        if whose and named and not any(c in named for c in whose):   # written to one client, with the number of another
            gstin = pan = ""
            named = []
        found["gstin"], found["pan"] = gstin, pan
        tans = {m[0] for m in re.finditer(r"(?<![0-9A-Za-z])[A-Z]{4}\d{5}[A-Z](?![0-9A-Za-z])", self.text)}
        found["tan"] = tans.pop() if len(tans) == 1 else ""

        def pick(got: list[dict], because: str) -> bool:
            if len(got) > 1:   # two clients on one PAN, say two trades of one person: the name decides, or nobody
                got = [c for c in got if c in named]
            if len(got) != 1:
                return False
            found["clientId"], out["because"]["client"] = got[0]["id"], because
            return True
        by_gstin = [c for c in clients if gstin and gstin in _gstins(c)]
        by_pan = [c for c in clients if pan and pan in _pans(c)]
        if by_gstin:
            ok = pick(by_gstin, "GSTIN matches")
        elif by_pan:
            ok = pick(by_pan, "PAN matches")
        else:
            # a client whose own numbers are known and differ is another one with the same name
            ok = pick([c for c in named if not (pan and _pans(c)) and not (gstin and _gstins(c))], "Name matches")
        if not ok:
            found["name"] = self._addressed()
        for field, v in (("gstin", gstin), ("pan", pan)):
            if v:
                at = self.text.find(v)
                self.mark(field, at, at + len(v))
        if ok:
            why = out["because"]["client"]
            if why == "Name matches":
                self.mark("client", *self._name_at[found["clientId"]])
            else:
                v = gstin if why == "GSTIN matches" or pan not in self.text.replace(gstin or " ", "") else pan
                at = self.text.find(v)
                self.mark("client", at, at + len(v))

    def _addressed(self) -> str:
        """Whom the notice is for, as it prints the name: for a client who isn't on the list yet."""
        top, got = self.text[:3000], set()
        for m in re.finditer(r"(?im)^[ \t]*(?:(?:Legal|Trade)[ \t]+)?Name(?:[ \t]+of[ \t]+(?:the[ \t]+)?(?:taxpayer|assessee|registered person|deductor|applicant))?[ \t]*[:\-–][ \t]*(\S[^\n]*)$", top):
            if not re.search(r"(?i)\bsignature\b[^\n]*\s*$", top[:m.start()]) and not re.match(r"\s*(?:Designation|Jurisdiction)", top[m.end():]):   # the officer's
                got.add(m[1])
        if not got and (m := re.search(r"(?im)^[ \t]*To\b[ \t,:.]*\n?[ \t]*(?:The[ \t]+)?([^\n]+)$", top)):
            got.add(m[1])
        name = re.sub(r"(?i)^M/s\.?\s*", "", squash(re.split(r"\s{3,}|\t", got.pop().strip())[0])).strip(" ,.;") if len(got) == 1 else ""
        return name if 3 <= len(name) <= 120 and not re.search(rf"[:@]|\d{{3}}|(?i:\b(?:GSTIN|PAN|sir|madam|taxpayer|assessee|principal officer|{_OFFICER})\b)", name) else ""

    def _named(self, clients: list[dict]) -> list[dict]:
        """The clients whose full name stands where the notice says whom it is for, not in what it tells of others."""
        self._name_at: dict[int, tuple[int, int]] = {}
        got = []
        for c in clients:
            words = same_name(c.get("name") or "").split()
            if len(words) < 2:   # "Astra" alone is in too many names
                continue
            spelt = {"pvt": r"(?:pvt|private|\(?p\)?)", "ltd": r"(?:ltd|limited)", "and": r"(?:and|&)"}
            rx = r"(?<!\w)" + r"[\W_]+".join(spelt.get(w, re.escape(w)) for w in words) + r"(?!\w)"
            for m in re.finditer(rx, self.text[:3000], re.I):
                line = self.text[self.text.rfind("\n", 0, m.start()) + 1:m.start()]
                rest = self.text[m.end():m.end() + 25]
                # "Meera Textiles" is not "Meera Textiles LLP"
                if _OTHERS.search(line) or re.match(r"[\s.,]*(?:&|and\b|\(?p\)|pvt|private|ltd|limited|llp|opc)", rest, re.I):
                    continue
                lead = self.before(m.start(), 60)
                first = re.fullmatch(rf"(?i)\s*(?:To\b[\s,.:]*)?(?:The\s+)?({_MS}\s*)?", line)
                if first and m.start() < self.body and not self._second(m.start() - len(first[1] or "")) and (self.to and m.start() >= self.to.end() or first[1]) \
                        or re.search(r"(?im)(?:^|\s{2,}|\d\.\s*)(?:(?:legal|trade)\s+)?(?:name|assessee|taxpayer|deductor)\b[^\n]{0,30}\s*$|^\W*(?:GSTIN|PAN)\b[^\n]*\n\s*$", lead) \
                        and not re.search(r"(?i)\bsignature\b[^\n]*\s*(?:name\W*)?$", lead):
                    got.append(c)
                    self._name_at[c["id"]] = m.span()
                    break
        return got

    # ---------- reference ----------
    def reference(self, out, clients, kinds):
        value = r"([A-Za-z0-9][A-Za-z0-9/()\-_.&:]{3,70}(?:(?<=[/\-])\n\s*[A-Za-z0-9/()\-_.]+)?)"
        gap = r"[ \t]*(?:\([^)\n]{0,20}\)[ \t]*)?[:\-.–]*[ \t]*(?:\n[ \t]*)?[:\-]?[ \t]*"
        labels = {"din": r"\bDIN\b(?:[ \t]*(?:&|and|/)[ \t]*(?:Notice|Letter|Order|Document)[ \t]*(?:No|Number))?(?:[ \t]*(?:No|Number))?",
                  "ref": r"\b(?:(?:Notice|SCN|Show Cause Notice|Letter|Communication|Intimation)[ \t]*(?:Reference[ \t]*|Ref\.?[ \t]*)?(?:No|Number|ID)"
                         r"|(?:Reference|Ref)\.?[ \t]*(?:No|Number|ID)|Ref|F\.?[ \t]*No|File[ \t]*No|C\.?[ \t]*No|Document[ \t]*(?:No|Number|Identification Number)|(?<=\n)No(?=\.?[ \t]*:))\b"}
        got: dict[str, tuple[str, int, int]] = {}
        for key, label in labels.items():
            hits = []
            for m in re.finditer(rf"{label}{gap}{value}", self.text[:6000], re.I):
                v = re.sub(r"\s+", "", m[1]).rstrip(".,:-(&")
                lead = self.text[self.text.rfind("\n", 0, m.start()) + 1:m.start()]
                if v.endswith(")") and v.count(")") > v.count("("):
                    v = v[:-1]
                if v.count("(") > v.count(")") and re.match(r"\s*\)", self.text[m.end():]):   # cut off by the edge of its cell
                    v += ")"
                digits = sum(ch.isdigit() for ch in v)
                if digits < 2 or to_day(v) or GSTIN.fullmatch(v) or PAN.fullmatch(v) or re.fullmatch(r"\d{4}-\d{2,4}", v):
                    continue
                if re.search(r"(?i)\b(?:your|previous|earlier|return|reply|challan|application|refund|invoice|bill|appeal|against|with|in|acknowledge?ment|vide|this|quote|of)\b[^\n]*$", lead):
                    continue
                if re.search(r"(?i)\bphone|mobile|\btel", lead):
                    continue
                line = lead + self.text[m.start():].split("\n")[0]
                if re.search(r"(?i)\breminder\b", line) or self.quoted(m.start()) and lead.strip():
                    continue   # what this one reminds of, or refers to
                hits.append((bool(_SUBJECT.match(lead)), v, m.start(1), m.end(1)))
            if hits:
                got[key] = min(hits, key=lambda h: h[0])[1:]   # the notice's own is in its heading; the ones further down are of other papers
        for key, label in labels.items():   # headings on top, values under them
            under = self.below(label, r"(?=(?:\D*\d){4})[A-Z0-9][A-Z0-9/()\-_.]{5,70}") if key not in got else ()
            if len(under) == 1 and not (to_day(v := next(iter(under))) or GSTIN.fullmatch(v) or PAN.fullmatch(v)):
                at = self.text.find(v)
                got[key] = (v, at, at + len(v))
        if "din" in got:
            out["found"]["din"] = got["din"][0]
            self.mark("din", got["din"][1], got["din"][2])
        ref = got.get("ref") or got.get("din")
        if ref:
            out["found"]["ref"] = ref[0]
            self.mark("ref", ref[1], ref[2])
            self._ref_end = ref[2]

    # ---------- dates ----------
    def dates(self, out, clients, kinds):
        self._dated(out)
        self._reply_by(out)

    def _dated(self, out):
        got = []
        for m in re.finditer(rf"({DATE})", self.text[:6000], re.I):
            lead = self.text[self.text.rfind("\n", 0, m.start()) + 1:m.start()]
            before = self.before(m.start(), 60)
            d = to_day(m[1])
            if re.search(r"(?i)(?:^|\s{2,}|[|])[\s(]*(?:notice\s+|issue\s+)?date[d]?(?:\s+of\s+(?:the\s+)?(?:notice|issue|order|letter|intimation|communication))?\s*[:\-–.]*\s*$", lead) \
                    or re.search(r"(?im)^\s*(?:notice\s+|issue\s+)?dated?(?:\s+of\s+(?:notice|issue))?\s*[:\-–]*\s*\n\s*$", before):
                rank = 0
            elif getattr(self, "_ref_end", None) is not None and 0 <= m.start() - self._ref_end < 40 \
                    and re.fullmatch(r"(?i)[\s,|]*(?:(?:notice\s+)?dat(?:ed?|e of (?:issue|notice))\b|dt\b)[\s:.\-–]*", self.text[self._ref_end:m.start()]):
                rank = 0
            elif m.start() < 900 and re.fullmatch(r"\s*(?:[A-Z][a-z]+(?: [A-Z][a-z]+)?\s*,\s*)?(?:the\s+)?", lead) and re.match(r"[ \t]*(?:\n|$)", self.text[m.end():]):
                rank = 1   # "Mumbai, 28 December 2026" on a line of its own
            else:
                continue
            got.append((rank, m.start(), d, m.span(1)))
        under = self.below(r"(?:Notice\s+)?Dated?(?:\s+of\s+(?:notice|issue))?", DATE) if not any(g[0] == 0 for g in got) else ()
        if len(under) == 1:
            v = next(iter(under))
            at = self.text.find(v)
            got.append((0, at, to_day(v), (at, at + len(v))))
        if not got:
            return
        got.sort(key=lambda g: g[:2])
        rank, _, d, span = got[0]
        if rank == 1 and len({g[2] for g in got}) > 1:
            return
        # after today, or years back: a slip on the notice or in the reading
        if d is None or not date(self.today.year - 8, 1, 1) <= d <= self.today:
            return
        self.dated = d
        out["found"]["dated"] = d.isoformat()
        self.mark("dated", *span)

    def _reply_by(self, out):
        found: dict[int, dict[date | None, tuple[int, int]]] = {0: {}, 1: {}}
        label = (r"(?:(?:due|last|final|target)\s+date\s+(?:for|to|of|by which)\s+(?:the\s+|file\s+|filing\s+|submi\w+\s+|furnish\w*\s+|of\s+)*(?:reply|response|submission|compliance|explanation|submitting|responding|has to be)[^\n:]{0,40}"
                 r"|(?:reply|response|compliance|submission)\s+(?:due\s+)?(?:date|by|due(?:\s+on)?|before)|date\s+(?:and\s+time\s+)?(?:of|for)\s+compliance"
                 r"|date\s+by\s+which\s+(?:the\s+)?(?:reply|response|explanation)[^\n:]{0,40}|due\s+date)")
        for src in (self.all, self.rows):   # in a table the date may only sit beside its label by the layout
            for m in re.finditer(rf"(?<!\w)({label})[ \t]*[:\-–]*[ \t]*(?:\n[ \t]*)?({DATE})", src, re.I):
                lead = src[src.rfind("\n", 0, m.start()) + 1:m.start()]
                near = lead + " " + m[1]
                bare = re.fullmatch(r"(?i)due\s+date", m[1])
                if re.match(r"(?i)repl|resp|subm|compl", m[1]) and not re.search(r"[:\-–\n]|\s\s", src[m.end(1):m.start(2)]):
                    continue   # "your reply by 15-11-2026" in a sentence, which is looked at below
                if re.search(r"(?i)payment|return|hearing|original|earlier|previous|demand|challan|filing of|instal", near) or bare and squash(lead):
                    continue
                d = to_day(m[2])
                span = m.span(2) if src is self.all else (-1, -1)
                if found[0].get(d, (-1, -1)) == (-1, -1):
                    found[0][d] = span
        for m in re.finditer(rf"\b(on\s+or\s+before|latest\s+by|(?:not|no)\s+later\s+than|before|by|till|up\s?to|until)\s+(?:the\s+|\d{{1,2}}[:.]\d\d\s*(?:[AP]\.?M\.?|hrs|hours)?\s*(?:on|of)?\s+)?({DATE})", self.all, re.I):
            lo, hi = self.sentence(*m.span())
            lead, rest = self.all[lo:m.start()], self.all[m.end():hi]
            asks = list(re.finditer(rf"(?i)\b{_ASKS}\b", lead)) or re.match(rf"(?i)[\s,)]*(?:[^.;]{{0,60}}\b)?(?:to\s+)?(?:show\s+cause|explain|submit|furnish|file)\b", rest)
            if not asks or _PAST.search(lead):
                continue
            # "furnish the returns filed on or before", "transactions up to"
            if re.search(r"(?i)\b(?:filed|paid|deposited|issued|made|incurred|received|availed|entered|ending|ended|due|period|transactions?|passed|completed|held|raised|purchased|outstanding|pay|payment|dated)\s*(?:thereof|on)?\s*$", lead):
                continue
            weak = not re.match(r"(?i)on|latest|not?\b", m[1])
            if weak and (re.match(r"(?i)till|up|until", m[1]) and not re.search(r"(?i)extended|time", lead) or isinstance(asks, list) and m.start() - lo - asks[-1].end() > 90):
                continue
            if isinstance(asks, list) and re.search(r"(?i)challan|proof|deposit|payment|DRC[\s-]*0?3\b", what := lead[asks[-1].start():]) \
                    and not re.search(r"(?i)repl(?:y|ies)|respon|expla|objection|submissions|documents|show\s+cause", what):
                continue   # by when to pay, say for a lower penalty
            if re.search(r"(?i)\bhearing\b", lead) and not re.search(r"(?i)\b(?:reply|explanation|response)\b", lead) \
                    or re.search(r"(?i)\bpay(?:ment)?\b[^,;]*$", lead) and not re.search(rf"(?i)\bpay(?:ment)?\b[^,;]*\b{_ASKS}\b[^,;]*$", lead):
                continue
            found[1].setdefault(to_day(m[2]), m.span(2))
        for rank in (0, 1):
            if not found[rank]:
                continue
            if len(found[rank]) > 1 or rank == 0 and found[1] and set(found[1]) != set(found[0]):
                return   # the notice gives two dates, or the reading does: the user has to look
            (d, span), = found[rank].items()
            floor = self.dated or date(self.today.year - 2, self.today.month, 1)
            if d is None or d < floor or (d - floor).days > (366 if self.dated else 1100):
                return
            self._days(out)
            n, out["because"]["reply_by"] = out["days"], ""
            if self.dated and n and not n - 1 <= (d - self.dated).days <= n * 1.5 + 15:   # room for working days and the post
                out["because"]["reply_by"] = f"The notice gives {d.day} {_FULL[d.month - 1]} {d.year} and also says within {n} days. Check which is for the reply."
                return
            self.spans = [s for s in self.spans if s["field"] != "reply_by"]
            out["days"] = None
            out["found"]["reply_by"], out["because"]["reply_by"] = d.isoformat(), "Printed on the notice"
            if span[0] >= 0:
                self.mark("reply_by", *span)
            else:
                rx = re.compile(rf"({DATE})", re.I)
                same = [m.span(1) for m in rx.finditer(self.text) if to_day(m[1]) == d]
                if same:
                    self.mark("reply_by", *same[0])
            return
        self._days(out)

    def _days(self, out):
        words = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen".split())}
        words.update({"twenty": 20, "twenty one": 21, "thirty": 30, "forty five": 45, "sixty": 60, "ninety": 90})
        spelt = "|".join(re.escape(w).replace("\\ ", r"[\s-]") for w in sorted(words, key=len, reverse=True))
        got = {}
        for m in re.finditer(rf"\bwithin\s+(?:a\s+(?:period|time)\s+of\s+|a\s+maximum\s+of\s+)?(\d{{1,3}}|{spelt})\s*(?:\([^)]{{1,25}}\)\s*)?(working\s+)?days?\b"
                             rf"((?:\s+(?:of|from|after)\s+(?:the\s+)?(?:date\s+of\s+)?(?:the\s+)?(?:receipt|service|issue|communication|date)(?:\s+of\s+(?:the|this)\s+\w+)?)?)", self.all, re.I):
            lo, hi = self.sentence(*m.span())
            s = self.all[lo:hi]
            lead = self.all[lo:m.start()]
            if re.search(r"(?i)\bofficer\s+(?:shall|will|may|has\s+to)\b|\bpass\w*\s+(?:the|an|such)\s+(?:\w+\s+)?order\b|\border\s+(?:shall|will)\s+be\b", lead) \
                    or re.match(r"(?i)\s*(?:of|from|after)\s+(?:the\s+)?(?:date\s+of\s+)?(?:receipt\s+of\s+)?(?:the\s+|your\s+|such\s+)?reply\b", self.all[m.start(3):]):
                continue   # the officer's own time limit
            if not re.search(rf"(?i)\b{_ASKS}\b", s) or _PAST.search(lead) or re.search(r"(?i)\bappeal\b", lead) \
                    or re.search(r"(?i)\bpay(?:ment)?\b[^,;]*$", lead) and not re.search(rf"(?i)\bpay(?:ment)?\b[^,;]*\b{_ASKS}\b[^,;]*$", lead):
                continue
            n = int(m[1]) if m[1].isdigit() else words[" ".join(re.split(r"[\s-]+", m[1].lower()))]
            got.setdefault((n, bool(m[2])), (squash(m[3]), m.span()))
        if len(got) != 1:
            return
        ((n, working), (since, span)), = got.items()
        out["days"] = n
        since = re.sub(r"(?i)\bthis\b", "the", since) or "of the notice"
        out["because"]["reply_by"] = f"The notice says within {n} {'working ' if working else ''}day{'s' if n != 1 else ''} {since[0].lower() + since[1:]}."
        self.mark("reply_by", *span)

    # ---------- period ----------
    def period(self, out, clients, kinds):
        month = rf"(?:({_MON})[\s,\-'.]*(20\d\d|\d\d)|(0[1-9]|1[0-2])\s?[/\-]\s?(20\d\d))(?!\d)"
        year = r"(20\d\d)\s*[-–/]\s*(20\d\d|\d\d)(?!\d)"

        def name(g) -> str:
            if g[0]:
                y = int(g[1])
                return f"{_FULL[_MONTHS.index(g[0][:3].lower())]} {y + 2000 if y < 100 else y}"
            return f"{_FULL[int(g[2]) - 1]} {g[3]}"

        def years(rx: str, prefix: str) -> list:
            got = []
            for m in re.finditer(rf"(?:{rx})\)?[\s:\-–.]*(?:\([^)\n]{{1,15}}\)[\s:\-]*)?{year}", self.text, re.I):
                if int(m[2]) % 100 != (int(m[1]) + 1) % 100:
                    continue
                v, end = f"{prefix} {m[1]}-{int(m[2]) % 100:02d}", m.end()
                more = re.match(rf"\s*(to|,|and|&|/)\s*(?:{rx})?\s*{year}", self.text[end:], re.I)
                if more:   # "2022-23 to 2023-24" is one period; "2022-23, 2023-24" is two
                    second = f"{more[2]}-{int(more[3]) % 100:02d}"
                    if more[1].lower() == "to":
                        v += f" to {second}"
                    else:
                        got.append((f"{prefix} {second}", m.start(1), m.start(1)))
                    end += more.end()
                got.append((v, m.start(1), end))
            under = []
            for v in self.below(rf"(?:{rx})", year):
                y, at = re.match(year, v), max(self.text.find(v), 0)
                under.append((f"{prefix} {y[1]}-{int(y[2]) % 100:02d}", at, at + len(v)))
            # in the heading it is the year of the notice itself; further down, one of those it speaks of
            return under if len(under) == 1 and under[0][1] < self.body else got + under

        def one(got: list, top: int = 1500):
            """The only one, or the only one in the heading and the subject."""
            for part in (got, [g for g in got if g[1] < top]):
                if part and len({g[0] for g in part}) == 1:
                    return part[0]
            return None
        fy, ay = years(r"Financial\s+Year|\bF\.?\s?Y\.?", "FY"), years(r"Assessment\s+Year|\bA\.?\s?Y\.?", "AY")
        ty = years(r"Tax\s+Year|\bT\.?\s?Y\.?", "Tax year")
        months = []
        label = r"(?:Tax\s+Period|Return\s+Period|Period\s+of\s+Return|for\s+the\s+(?:tax\s+)?(?:period|month|months|quarter)(?:\s+of)?|\bPeriod|\bMonth)"
        for m in re.finditer(rf"{label}\)?(?:\s*(?:\(s\)|from|involved|of))?[\s:\-–.]*{month}(?:\s*(?:to|till|-|–)\s*{month})?", self.text, re.I):
            g = m.groups()
            a = name(g[:4])
            b = name(g[4:]) if g[4] or g[6] else ""
            start = next(m.start(i) for i in (1, 3) if m[i])
            months.append((f"{a} to {b}" if b and b != a else a, start, m.end()))
        quarter = []
        for m in re.finditer(rf"\b(?:Quarter\s*[:\-]?\s*)?Q\s?-?([1-4])\b(?:[\s,:\-/()]*(?:of\s+)?(?:the\s+)?(?:F\.?\s?Y\.?|Financial\s+Year|Tax\s+Year)?[\s:\-]*{year})?", self.text, re.I):
            y = f"{m[2]}-{int(m[3]) % 100:02d}" if m[2] and int(m[3]) % 100 == (int(m[2]) + 1) % 100 else ""
            quarter.append((f"Q{m[1]}" + (f" FY {y}" if y else ""), m.start(), m.end()))
        income = self.area == "Income tax" or not self.area and ay
        order = [ay, ty, fy] if income else [quarter, fy, ty, ay] if self.area == "TDS" else [months, fy, ty]
        for got in order:
            if not got:
                continue
            hit = one(got)
            if not hit:
                return   # several periods: the user says which, or types them all
            v = hit[0]
            if got is quarter and " " not in v and (y := one(fy) or one(ty)):
                v += f" {y[0]}"
            out["found"]["period"] = v
            self.mark("period", hit[1], hit[2])
            return

    # ---------- the officer ----------
    def officer(self, out, clients, kinds):
        """The office the reply goes to: the one that signed, else the one in the heading."""
        got = []
        for m in re.finditer(rf"^[ \t]*(?:(?:Designation|Issued\s+by|From)[ \t]*[:\-]?[ \t]*)?(?:(?:Office\s+of\s+)?the\s+)?((?:{_OFFICER})\b[^\n]{{0,110}})$", self.all, re.I | re.M):
            line = m[1]
            if not m[1][0].isupper() or re.search(r"(?i)\b(?:has|have|is|was|may|shall|will|the undersigned|hereby|under|within|before|that|to)\b", line) or line.rstrip().endswith((".", ";")) and len(line) > 60:
                continue
            end, parts = m.end(1), [squash(line).strip(" ,.")]
            for n, nxt in enumerate(re.finditer(r"\n([^\n]*)", self.all[m.end():m.end() + 400])):
                raw = nxt[1]
                said = re.sub(r"(?i)^\s*(?:Jurisdiction|Office|Address|Place)\s*[:\-]\s*", "", raw)
                if n >= 3 or not said.strip() or len(said) > 100 or not (_PLACE.search(said) or said is not raw and said != raw) \
                        or re.search(r"(?i)\b(?:to|date|gstin|pan|din|ref|subject|sub|notice|form|name|sir|madam|m/s|section \d+)\b", said) or re.search(r"[.;]\s*$", said) and len(said) > 60:
                    break
                parts.append(squash(said).strip(" ,."))
                end = m.end() + nxt.end()
            got.append((", ".join(dict.fromkeys(parts)), m.start(1), end))
        if not got:
            return
        # the heading and the signature often name one office in more and fewer words
        last = got[-1]
        same = [g for g in got if _core(g[0]) == _core(last[0])]
        if len(same) != len(got) and last[1] < len(self.all) * 0.4:
            return   # two offices, neither of them signing
        hit = max(same, key=lambda g: len(g[0]))
        out["found"]["to"] = hit[0][:250]
        self.mark("to", hit[1], hit[2])

    # ---------- what they ask ----------
    def asked(self, out, clients, kinds):
        rx = (r"\byou\s+are\s+(?:therefore\s+|also\s+|hereby\s+|requested\s+and\s+)*(?:directed|required|requested|asked|called\s+upon|advised|given\s+an\s+opportunity)\s+(?:to|\w+\s+to)\b|\bgive\s+you\s+an\s+opportunity\s+(?:to|of)\b"
              r"|\b(?:please|kindly)\s+(?:explain|furnish|submit|show\s+cause|clarify|provide)\b|\bshow\s+cause\s+(?:as\s+to\s+)?why\b")
        got = []
        for m in re.finditer(rx, self.text, re.I):
            lo, hi = self.sentence(*m.span())
            if len(re.findall(r"\d,\d{3}\b", self.all[lo:m.start()])) > 1:   # the last row of a table above it
                lo = m.start()
            s = squash(re.sub(r"^\s*\(?[a-z0-9]{1,3}[.)]\s+", "", self.all[lo:hi]))
            if 25 <= len(s) <= 320 and hi <= len(self.text) and not re.search(r"(?i)\b(?:appear|log ?in|visit|quote|ignore|website|help ?desk)\b", s):
                part = self.all[lo:hi]
                got.append((not re.search(rf"(?i)\bwithin\b|{DATE}", s), lo + len(part) - len(part.lstrip()), lo + len(part.rstrip()), s))
        if got:   # the sentence with the time limit is the one that asks
            _, start, end, out["found"]["asked"] = min(got)
            self.mark("asked", start, end)

    # ---------- the points one by one ----------
    def points(self, out, clients, kinds):
        """"Grounds: (a) ... (b) ...", or the lines numbered 1, 2, 3 under "the following issues": each in the notice's own
        words, with its amount if it has just one. Nothing for a single one, or where the numbers don't follow on."""
        best: list[tuple[int, int]] = []
        rx = r"\b(?:grounds?|issue\(?s?\)?|discrepanc(?:y|ies)|defects?|points|observations|queries|questions|reasons|additions)(?!\w)[^.:;]{0,90}:[ \t]*(?=\s*(\(?)([a-z]|[ivx]{1,4}|\d{1,2})([.)])\s)"
        for m in re.finditer(rx, self.text, re.I):
            (a, first, z), styles = m.groups(), []
            for run in ([str(n) for n in range(1, 31)], ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii"], list("abcdefghijklmnopqrst")):
                if first.lower() == run[0]:
                    styles.append(run)
            for run in styles[:1]:
                at, marks = m.end(), []
                for n in run:
                    # within a line only "(b)" is a number for sure; "2." has to stand at the start of one
                    lead = r"(?<=\s)" if a else r"(?m:^)[ \t]*" if marks else r"\s*"
                    hit = re.compile(lead + re.escape(a) + n + re.escape(z) + r"\s+", re.I).search(self.text, at)
                    if not hit or hit.start() - at > 1500 or not marks and self.text[at:hit.start()].strip():
                        break
                    marks.append((hit.start(), hit.end()))
                    at = hit.end()
                items = [(e, marks[i + 1][0] if i + 1 < len(marks) else self._last(e)) for i, (_, e) in enumerate(marks)]
                if len(items) > max(1, len(best)):
                    best = items
        for start, end in best[:20]:
            raw = self.text[start:end]
            end = start + len(raw.rstrip(" \t\n;,"))
            words = re.sub(r"(?i)[;,]?\s+and$", "", squash(self.text[start:end]))
            sums = {_amount(x[1], x[2]) for x in re.finditer(_SUM, raw, re.I)}
            if len(words) < 6:
                continue
            out["found"]["points"].append({"ask": words[:600], "amount": _out(next(iter(sums))) if len(sums) == 1 else None})
            self.mark(f"point:{len(out['found']['points'])}", start, end)
        if len(out["found"]["points"]) < 2:
            out["found"]["points"] = []
            self.spans = [s for s in self.spans if not s["field"].startswith("point:")]

    def _last(self, start: int) -> int:
        """Where the last item stops: with its sentence, before a blank line, or before the next numbered paragraph."""
        return min(self.sentence(start, start + 1, 600)[1], len(self.text))

    # ---------- a hearing ----------
    def hearing(self, out, clients, kinds):
        """The day a personal hearing is set for, when it stands in the same sentence."""
        for m in re.finditer(rf"(?i)\b(?:personal\s+hearing|hearing\s+(?:is\s+)?(?:fixed|scheduled)|opportunity\s+of\s+(?:being\s+heard|hearing))\b[^;]{{0,120}}?({DATE})(?:[^.;\d]{{0,20}}(\d{{1,2}}[:.]\d{{2}}\s*(?:[ap]\.?\s?m\b\.?|hrs|hours)?))?", self.text):
            on, between = to_day(m[1]), self.text[m.start():m.start(1)]
            if not on or self.dated and on < self.dated or re.search(r"[.]\s+[A-Z]|(?i:\b(?:held|attended|granted|earlier|failed)\b)", between):
                continue
            out["found"]["hearing"] = {"on": on.isoformat(), "time": squash(m[2] or "").upper().replace(".M", "M").rstrip(".")}
            self.mark("hearing", m.start(1), m.end(2) if m[2] else m.end(1))
            return

    # ---------- several amounts ----------
    def settle(self, out, clients, kinds):
        """One line can hold it all: "Tax 3,71,600  Interest 1,33,776  Total 5,42,536". And the amount of one point is not
        what the whole notice asks for. The choices are for the user where nothing is sure."""
        found, kind = out["found"], next((k for k in kinds if k["id"] == out["found"]["kind"]), {})
        if kind.get("figures") != "demand":
            return
        rows, pair = [[]], re.compile(rf"(?i)(tax|interest|penalty|late fee|fee|total) ?:? ?(?:{_CUR} ?)?({_NUM}) ?(?:/-)?")
        for line in map(squash, self.text.split("\n")):   # with single blanks: a wide table is as quick to read
            if pair.sub("", line).strip():   # other words end the row
                rows.append([])
                continue
            for x in pair.finditer(line):   # it may stand on several lines, and the next one starts with the same word again
                if any(k == x[1].capitalize() for k, *_ in rows[-1]):
                    rows.append([])
                rows[-1].append((x[1].capitalize(), _amount(x[2]), x[2]))
        rows = [r for r in rows if len(r) > 1]
        parts = [p["amount"] for p in found["points"] if p["amount"]]
        now = found["amounts"]["claimed"]
        if len(rows) == 1 and (one := {k: (v, s) for k, v, s in rows[0]}):
            pick = one.get("Tax") if kind.get("interest") else one.get("Total")
            if pick:
                found["amounts"]["claimed"], now = _out(pick[0]), _out(pick[0])
                self.spans = [s for s in self.spans if s["field"] != "claimed"]
                self.mark_words("claimed", pick[1])
        elif len(parts) > 1 and now in parts and now != sum(parts):
            found["amounts"]["claimed"] = None
            self.spans = [s for s in self.spans if s["field"] != "claimed"]
        seen, choices = set(), [(k, _out(v)) for r in rows for k, v, _ in r]
        if len(parts) > 1:
            choices.append(("All points", _out(sum(Decimal(str(p)) for p in parts))))
            choices += [(f"Point {n}", p["amount"]) for n, p in enumerate(found["points"], 1) if p["amount"]]
        found["amountChoices"] = [{"label": k, "amount": v} for k, v in choices if v and not (v in seen or seen.add(v))][:8]

    # ---------- amounts ----------
    def amounts(self, out, clients, kinds):
        """From the rows of the tables and from "Rs." in the text. Shown and paid are only given when they are sure: one
        figure in the row, or several that add up, and a difference that agrees."""
        if re.search(r"(?i)(?:₹|Rs\.?|INR|amounts?|figures)\s*\)?\s*in\s+(?:lakh|lac|crore|thousand|million)", self.all):
            return
        kind = next((k for k in kinds if k["id"] == out["found"]["kind"]), {})
        rows, taxed = self.rows or self.all, bool(kind.get("interest"))   # taxed: interest comes on top, so only the tax counts
        taxes = max((_taxes(re.split(r"\s{2,}", x)) for x in _heads(rows)), default=0)
        totalled = any(re.search(r"(?i)\btotal\s*(?:\([^)]*\))?\s*$", x) and _taxes([x]) >= 2 for x in _heads(rows))
        got: dict[str, set[Decimal]] = {}
        raw: dict[Decimal, str] = {}
        head: list[str] = []
        table: list[tuple[str, bool]] = []   # what the rows of this table are, and whether one is an item of its own
        others = False                       # the difference is one item of several
        for line in rows.split("\n"):
            if not line.strip():
                continue
            label, cells = _cells(line)
            if not cells:
                names = re.split(r"\s{2,}", line.strip())
                if len(names) > 1 and not re.search(r"\d{3}|:", line) and re.search(rf"(?i){_TAXES}|{_NOT_TAX}|amount|total|difference", line):
                    head, table = names, []
                elif len(names) == 1 and len(line.split()) > 6:
                    head, table = [], []
                continue
            what = "" if re.search(r"\d,\d{3}(?!\d)[^%]*[A-Za-z]{3}|(?i:\b(?:is|are|was|were|has|have|it)\b)", label) else _row_kind(label)   # a sentence that ends in an amount is no row
            table.append((what, not what and bool(re.search(r"[^\W\d_]{4}", label)) and any(re.search(r"[,.]\d", c[1]) for c in cells)
                          and not re.search(rf"(?i)^\W*\d*\W*(?:{_TAXES}|interest|penalty|late fee|total)\b|{_NOT_TAX}", label)))
            others = others or any(k == "diff" for k, _ in table) and any(own for _, own in table)
            if not what:
                continue
            v = _row_sum(cells, head, taxes, totalled, taxed)
            if v == "value":
                continue   # what was sold, not the tax on it
            if v is None:
                got.setdefault(what, set()).update({Decimal(-1), Decimal(-2)})   # there, but not clear
                continue
            got.setdefault(what, set()).add(v)
            if hit := next((c[1] for c in cells if c[0] == v), ""):
                raw[v] = hit
        if taxed and "part" in got:   # tax, interest and penalty one under the other
            got["total"], got["payable"] = got.get("tax") or {Decimal(-1), Decimal(-2)}, set()
        one = {k: next(iter(v)) for k, v in got.items() if len(v) == 1}
        unsure = {k for k, v in got.items() if len(v) > 1}
        shown, paid = (one.get("3b"), one.get("2b")) if "2b" in got else (one.get("1"), one.get("3b"))
        if others:   # one item of several is not what the notice comes to
            unsure.add("diff")
            one.pop("diff", None)
        diff = one.get("diff")
        said, lump = set(), set()
        for m in re.finditer(_SUM, self.all, re.I):
            lo, _ = self.sentence(m.start(), m.end(), 160)
            lead = self.all[max(lo, m.start() - 130):m.start()]
            if re.search(r"(?i)(?:difference|discrepancy|short\s*(?:fall|payment|paid|deduction)|excess|demand|payable|liability|tax\s+due|default|outstanding)\b[^.;]{0,60}$", lead) \
                    and not re.search(r"(?i)\b(?:penalty|fee|threshold|exceed\w*|turnover|not\s+less|limit|per\s+day)\b[^.;]{0,40}$", lead):
                v = _amount(m[1], m[2])
                said.add(v)
                if re.search(r"(?i)\b(?:interest|penalty)\b[^.;]{0,60}$", lead):
                    lump.add(v)
                raw.setdefault(v, m[0].strip())
        if shown is not None and paid is not None:
            if "diff" in unsure or diff is not None and shown - paid != diff or diff is None and said and shown - paid not in said:
                shown = paid = None
            elif diff is None:
                diff = shown - paid if shown - paid in said else None
        if shown is None or paid is None or kind.get("figures") == "demand":
            shown = paid = None
        total = one.get("payable", one.get("total"))
        # "short payment" is one row of a list of defaults: a demand is what stands under them
        claimed = total if total is not None and (diff is None or kind.get("figures") == "demand") else diff
        if claimed is None and not unsure & {"diff", "total", "payable"} and len(said) == 1 and not (taxed and said & lump):
            claimed, = said
        for key, v in (("shown", shown), ("paid", paid), ("claimed", claimed)):
            if v is not None and v >= 0:
                out["found"]["amounts"][key] = _out(v)
                if raw.get(v):
                    self.mark_words(key, raw[v])


def _core(office: str) -> str:
    return re.sub(r"\W+", "", office.split(",")[0]).lower()


def _gstins(c: dict) -> list[str]:
    g = c.get("gstin") or []
    return [str(x).strip().upper() for x in ([g] if isinstance(g, str) else g) if x]


def _pans(c: dict) -> set[str]:
    return {str(c.get("pan") or "").strip().upper(), *(g[2:12] for g in _gstins(c))} - {""}


def _form_rx(code: str) -> str:
    """"ASMT-10" also as "ASMT - 10" and "ASMT 10", but "DRC-01" never in "DRC-01A"."""
    parts = re.findall(r"[A-Za-z]+|\d+", code)
    joined = r"[\s\-–]*".join(map(re.escape, parts))
    after = r"(?![A-Za-z]|\s?\d|[\-–]\d|\s[A-C]\b)" if parts and parts[-1].isdigit() else r"(?![A-Za-z0-9])"
    return r"(?<![A-Za-z0-9])" + joined + after


def _section_rx(s: str) -> re.Pattern:
    """"143(2)" as the notices write it: "section 143(2)", "u/s 143 (2)", "sub-section (2) of section 143"."""
    num, *subs = re.findall(r"^\w+|\(\w+\)", s) or [s]
    tail = r"\s*".join(map(re.escape, subs))
    whole = r"(?:sections?|sec\.?|u/s\.?|s\.)\s*" + re.escape(num) + (r"\s*" + tail if subs else r"(?![A-Za-z0-9])")
    if len(subs) == 1:
        whole += rf"|sub-?\s?section\s*{tail}\s*of\s*section\s*{re.escape(num)}(?![A-Za-z0-9])"
    return re.compile(rf"(?<!\w)(?:{whole})", re.I)


def _heads(rows: str) -> list[str]:
    """The lines that could be the heading of a table: words in columns, no amounts."""
    return [x for x in rows.split("\n") if len(re.split(r"\s{2,}", x.strip())) > 2 and not re.search(r"\d,\d|\d\.\d\d\b", x)]


def _cells(line: str) -> tuple[str, list[tuple[Decimal, str]]]:
    """A row as its label and the amounts at its end, each with the way it is printed."""
    # "9,96,400.00  Table 4A": where the figure comes from, beside it
    parts, cells = re.sub(r"(?i)(?<=\d)\s+\(?table[\s\-]*(?:no\.?\s*)?\d+(?:\.\d+)*\s?[A-Z]?(?:\s?\([a-z]+\))*\)?$", "", line.strip()).split(), []
    while parts:
        w = parts[-1]
        bare = re.sub(rf"(?i)^{_CUR}|(?:/-|/=)$", "", w)
        if w.lower() in _NIL:
            cells.append((Decimal(0), ""))
        elif bare and re.fullmatch(_NUM, bare) and (re.search(r"[,.]\d", bare) or len(bare) > 3 or bare != w or bare == "0" or len(parts) > 1 and re.fullmatch(_CUR, parts[-2], re.I)):
            cells.append((_amount(bare), bare))
        elif re.fullmatch(_CUR, w, re.I):
            pass
        else:
            break
        parts.pop()
    # a year or a table number at the end of the label is no amount: "Difference for 2026", "Table 3.1"
    if len(cells) == 1 and re.fullmatch(r"20\d\d|\d\.\d", cells[0][1] or ""):
        return line, []
    return " ".join(parts), cells[::-1] if any(c[1] for c in cells) else []


_TAXES = r"IGST|CGST|SGST(?:/UTGST)?|UTGST|Cess|Integrated tax|Central tax|State tax|Tax(?!\s*(?:rate|period|invoice|year))"
_NOT_TAX = r"\b(?:taxable|value|turnover|rate|period|quantity|invoice)\b"
_EXTRA = r"\b(?:interest|penalty|fees?|others?)\b"


def _taxes(names: list[str]) -> int:
    """How many of these headings are columns of money that can be added up."""
    return sum(len(re.findall(rf"(?i)\b(?:{_TAXES})(?!\w)|{_EXTRA}", n)) for n in names if not re.search(rf"(?i){_NOT_TAX}", n))


def _row_kind(label: str) -> str:
    s = label.lower()
    if re.search(r"turnover|taxable|\bvalue\b", s):
        return ""
    if re.match(r"\W*(?:\d{1,2}\W+)?(?:interest|penalty)\b", s):
        return "part"
    if re.fullmatch(r"\W*(?:\d{1,2}\W+)?(?:total\s+)?tax\W*(?:rs)?\W*", s):
        return "tax"
    if re.search(r"difference|discrepancy|short\s?(?:fall|payment|paid)|excess", s):
        return "diff"
    forms = {k for k, rx in (("1", r"gstr[\s\-–]*1(?![\d])"), ("3b", r"gstr[\s\-–]*3\s?b"), ("2b", r"gstr[\s\-–]*2\s?[ab]\b")) if re.search(rx, s)}
    if len(forms) == 1:
        return forms.pop()
    if forms:
        return ""
    if re.search(r"(?:total|net|aggregate)\s+(?:demand|payable|default|amount\s+payable|sum\s+payable)|demand\s+payable", s):
        return "payable"
    return "total" if re.search(r"^\W*(?:\d{1,2}\W+)?(?:grand\s+)?total\b(?!.*\b(?:income|supplies|paid)\b)", s) else ""


def _row_sum(cells: list[tuple[Decimal, str]], head: list[str], taxes: int, totalled: bool, taxed: bool) -> Decimal | str | None:
    """What a row comes to: its only figure, its total, or the sum of its tax columns. None when it could be either, "value"
    when it is not about tax. taxed: without the interest and the penalty."""
    v = [c[0] for c in cells]
    if len(head) >= len(v):
        names = head[-len(v):]
        kept = [(n, x) for n, x in zip(names, v) if not re.search(rf"(?i){_NOT_TAX}", n)]
        if not kept:
            return "value"
        if taxed and any(re.search(rf"(?i){_EXTRA}", n) for n, _ in kept):
            tax = [x for n, x in kept if re.match(rf"(?i)\W*(?:{_TAXES})(?!\w)", n) and not re.search(rf"(?i){_EXTRA}", n)]
            return sum(tax) if tax else None
        if len(kept) < len(v):
            v, taxes = [x for _, x in kept], _taxes([n for n, _ in kept])
    elif len(v) > 1 and re.search(rf"(?i){_NOT_TAX}" + (rf"|{_EXTRA}" if taxed else ""), " ".join(head)):
        return None
    if len(v) == 1:
        return v[0]
    if not totalled and taxes == len(v):   # tax in every column. Before the next check: 0 + CGST = SGST is no total
        return sum(v)
    if len(v) > 2 and sum(v[:-1]) == v[-1] and (sum(x != 0 for x in v[:-1]) > 1 or re.search(r"(?i)\btotal\b", " ".join(head))):
        return v[-1]
    if len(v) == 2 and totalled and v[0] == v[1]:
        return v[1]
    return None
