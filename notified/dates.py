"""Lenient date parsing for the many formats Indian regulator sites use."""
from __future__ import annotations

import re
from datetime import date, datetime

_FORMATS = [
    "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d", "%d-%b-%Y", "%d %b %Y", "%d %B %Y",
    "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y", "%d %b, %Y", "%d %B, %Y", "%d-%B-%Y", "%d-%b-%y",
    "%d/%m/%y", "%d-%m-%y",
    "%a, %d %b %Y %H:%M:%S %z", "%a, %d %b %Y %H:%M:%S %Z", "%a, %d %b %Y %H:%M:%S",
    "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%d %H:%M:%S",
]

_MON = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
_DATE_RX = re.compile(
    # not part of a longer number: "256/02/2026-GST" holds no date
    r"(?<![\d/])(\d{1,2}[-/.]\d{1,2}[-/.](?:\d{4}|\d{2})(?!\d)"
    r"|\d{4}-\d{2}-\d{2}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?(?:[\s-]+|\s+of\s+){_MON}[a-z]*\.?[\s,-]+\d{{4}}"
    rf"|\d{{1,2}}-{_MON}-\d{{2}}(?!\d)"
    rf"|(?<![a-z]){_MON}[a-z]*\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}})",
    re.I,
)
_NUMBER_BEFORE = re.compile(r"\bNo\.?\s*:?\s*$", re.I)   # "Circular No. 14/02/2026-GST" is a number, not a date


def parse_date(text: str | None) -> date | None:
    if not text:
        return None
    s = " ".join(str(text).split()).strip()
    d = _exact(s)
    return d or find_date(s)


def _exact(s: str) -> date | None:
    s = re.sub(r"(\d)\s*(st|nd|rd|th)\b", r"\1", s, flags=re.I)
    s = re.sub(rf"(\d) of (?={_MON})", r"\1 ", s, flags=re.I)
    s = re.sub(rf"\b({_MON}[a-z]*)\.", r"\1", s, flags=re.I)
    s = re.sub(r"\bSept\b", "Sep", s, flags=re.I)  # "Sept" -> "Sep", but leave "September" alone
    for fmt in _FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            pass
    return None


def find_date(text: str | None) -> date | None:
    """Find the first valid date in free text, skipping document numbers that look like one."""
    text = " ".join(str(text or "").split())
    for m in _DATE_RX.finditer(text):
        if "/" in m.group(1) and _NUMBER_BEFORE.search(text[:m.start()]):
            continue
        d = _exact(m.group(1))
        if d:
            return d
    return None
