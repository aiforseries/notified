"""Reads a deadline out of a title ("... extended to 31st January 2027", "comments by 15 Feb 2027").

Deliberately conservative: a wrong date in a compliance calendar is worse than none. A date counts only when the
words leading straight into it say it is a deadline. A bare date, a period end ("for the quarter ended ..."), the
document's own date ("dated ...") and a start date ("with effect from ...") are never suggested; nor is anything
when two different deadlines, or a negation ("not extended"), appear."""
from __future__ import annotations

import re
from datetime import date

MAX_AHEAD_DAYS = 3 * 366  # further than this after publication is a typo or a transition date, not a deadline

_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_MON = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?"
        r"|nov(?:ember)?|dec(?:ember)?)\b\.?")
# The year must be written out in full: "by 31st January" or "31.01.27" leaves too much to guess.
_DATE = re.compile(
    rf"(?<![\w/.-])(?:the\s+)?(?:(\d{{1,2}})\s*(?:st|nd|rd|th)?[\s-]*(?:day\s+of\s+)?{_MON}[\s,-]*(\d{{4}})"
    rf"|{_MON}\s*(\d{{1,2}})(?:st|nd|rd|th)?\s*,?\s+(\d{{4}})"
    r"|(\d{1,2})([./-])(\d{1,2})\8(\d{4})"
    r"|(\d{4})-(\d{2})-(\d{2}))(?![\w/]|[.-]\d)", re.I)

_BY = r"by|on\s+or\s+before|latest\s+by|not\s+later\s+than|no\s+later\s+than"
_UNTIL = r"till|until|up\s*to|upto"
_LEAD = re.compile(rf"(?:^|[\s,;:(–—-])({_BY}|{_UNTIL}|to|is|as|falls\s+on)\s*:?\s*$", re.I)
_COLON = re.compile(r"\s*[:–—-]?\s*$")

_DUE = r"(?:last|due|closing)\s+dates?|deadlines?|time[\s-]*lines?|time[\s-]+limits?"
_DUE_ANY = re.compile(rf"\b(?:{_DUE})\b", re.I)
_EXTENDED = re.compile(r"\b(?:extend(?:s|ed|ing)?|extension)\b", re.I)
# What an extension must be about when the title doesn't say "due date" / "last date" / "timeline".
_FILING = re.compile(r"\b(?:filing|submission|furnishing|filing\s+of|time\s+(?:for|to|period)|date\s+(?:for|of)\s+"
                     r"(?:filing|submission|furnishing|payment|receipt|compliance)|comments|registration)\b", re.I)
# ... and things that get "extended" without anybody having to act by that date.
_STATE = re.compile(r"\b(?:validity|exempt\w*|dut(?:y|ies)|levy|tenure|terms?\s+of|moratorium|ban|prohibition|restrictions?|"
                    r"scheme|concession\w*|subvention|benefits?|waiver|applicability|appointment|"
                    r"facilit(?:y|ies)|suspension|conditions?|policy|contracts?|licen[cs]es?)\b", re.I)
_ASKED = re.compile(r"\b(?:comments?|suggestions?|feedback|objections?|representations?|responses?|inputs|views|"
                    r"nominations?|applications?|proposals?|bids?|quotations?|expressions?\s+of\s+interest|eoi|"
                    r"submi(?:t|ssion)|furnish(?:ing)?|fil(?:e|ing)|appl(?:y|ying)|regist(?:er|ration)|comply|compliance|"
                    r"pay(?:ment)?|to\s+be\s+(?:filed|submitted|furnished|paid|complied\s+with|made|sent))\b", re.I)
_INVITED = re.compile(r"\b(?:comments?|suggestions?|feedback|objections?|representations?|responses?|inputs|views|"
                      r"nominations?|applications?|proposals?|bids?|quotations?|expressions?\s+of\s+interest|eoi)\b", re.I)
# "invited till ...", or nothing at all between "comments" and "till": the date closes the invitation.
_OPEN = re.compile(r"\b(?:invit\w+|open|accepted|sought|solicited|requested|welcome)\b", re.I)
# "returns filed on or before ...", "loans registered by ...", "work to be completed by ...": not something to file.
_DONE = re.compile(r"(?<!\bbe\s)\b(?!(?:invited|listed|limited|required|requested|proposed|revised|related|extended|"
                   r"accepted|solicited)\b)(?:\w{3,}ed|made|held|pending|outstanding)\b"
                   r"|\bbe\s+(?!(?:submitted|furnished|filed|paid|complied|sent|made)\b)\w+(?:ed|en|ld)\b", re.I)
# An extension "up to <date>" of something other than the act of filing gives the end of a period or of a class of cases
# ("for deductions up to ...", "for charges created till ..."), so what stands right before the date has to be the act.
_ABOUT = re.compile(r"\b(?:for|relating\s+to|related\s+to|pertaining\s+to|concerning|in\s+(?:respect|relation|case)\s+(?:of|to)|"
                    r"with\s+(?:respect|regard)\s+to|on\s+account\s+of)\b", re.I)
_ACT = re.compile(r"\s*(?:the\s+)?(?:e-?)?(?:filing|furnishing|submission|submitting|payment|paying|registration|registering|holding|"
                  r"implementation|implementing|compliance|complying|linking|completion|receipt|comments|deposit\s+of|"
                  r"uploading|reporting)\b|\s*(?:forms?\s+)?(?:no\.?\s*)?[A-Z]{2,5}-?\d\w{0,3}\s*$", re.I)
_MONTH_NAMED = re.compile(rf"\s*(?:the\s+)?(?:tax\s+)?(?:month|quarter)\b.*{_MON}[\s,-]*\d{{4}}\s*$", re.I)
_YEAR = r"(?:fy|ay|f\.y\.|a\.y\.|financial\s+year|assessment\s+year)\s*\d{4}\s*[-–]\s*\d{2,4}"
_YEAR_NAMED = re.compile(rf"\s*(?:the\s+)?{_YEAR}(?:\s*\(\s*{_YEAR}\s*\))?\s*", re.I)
_CLASS_END = re.compile(r"\b(?:periods?|years?|quarters?|months?|deductions?|supplies|transactions?|deposits|salaries|charges|orders|"
                        r"imports|exports|invoices|purchases|sales|articles|notices|cases|valid|effective|"
                        r"(?:fy|ay)\s*\d{4}-\d{2,4}|\d{4}-\d{2,4})\s*$", re.I)
_OTHER_ING = re.compile(r"(?<!and\s)(?<!or\s)\b\w{3,}ing\b", re.I)
# "over 40 lakh returns submission by ...": a statistic, unless the title also names a due date.
_COUNTED = re.compile(r"\b(?:lakhs?|crores?|millions?|(?:over|more\s+than|nearly|almost|about|around|record)\s+\d[\d,.]*)\b", re.I)
_NEGATED = re.compile(r"\b(?:not(?!\s+later)|no(?!\s*\.|\s+later|\s*\d)|den(?:y|ies|ied)|fake|rumou?rs?|clarif\w+\s+false|"
                      r"withdraw\w*|rescind\w*|revok\w*|disposal|processing|"
                      r"penalt(?:y|ies)|failures?|delay(?:s|ed)?|defaults?|attracts?|non-?\s?(?:filing|compliance|submission|"
                      r"payment|furnishing|registration))\b", re.I)
# "to" after these words points at a document or a period, not at a new deadline.
_NOT_TO = re.compile(r"\b(?:relating|related|respect|pursuant|prior|applicable|due|subject|reference|regard|according|"
                     r"compared|amendments?|corrigendum|addendum|erratum|years?|quarters?|months?|periods?|fy|ay)"
                     r"(?:\s+of\s+\w+)?\s*$", re.I)
_PERIOD_FROM = re.compile(r"\b(?:periods?|years?|quarters?|months?|fy|ay|effect|effective|applicable|held)\s*(?:of\s+\w+\s*)?$", re.I)
_OWN_DATE_AFTER = re.compile(r"\s*(?:circular|notification|order|press|letter|instruction)", re.I)


def _to_date(m: re.Match) -> date | None:
    d1, mon1, y1, mon2, d2, y2, dn, _, mn, yn, yi, mi, di = m.groups()
    try:
        if d1:
            return date(int(y1), _MONTHS[mon1[:3].lower()], int(d1))
        if d2:
            return date(int(y2), _MONTHS[mon2[:3].lower()], int(d2))
        if dn:
            return date(int(yn), int(mn), int(dn))  # day first, as every Indian regulator writes it
        return date(int(yi), int(mi), int(di))
    except ValueError:
        return None


def _gap(cue: re.Pattern, text: str, stop: str = ".;", most: int = 120) -> str | None:
    """What stands between the last mention of a cue and the end of the text; None if it isn't near."""
    last = None
    for last in cue.finditer(text):
        pass
    gap = text[last.end():] if last else ""
    return gap if last and len(gap) <= most and not any(c in gap for c in stop) else None


def _extends(gap: str, lead: str) -> bool:
    """Whether "extension<gap><lead> <date>" moves a deadline to that date, rather than saying which period or which
    cases the extension covers."""
    froms = list(re.finditer(r"\bfrom\b", gap, re.I))
    if froms:
        # "extended from 31 December to 31 January" is a move; "for the period from 1 April to 30 June" is a range
        if _PERIOD_FROM.search(gap[:froms[-1].start()]):
            return False
        if _DATE.fullmatch(gap[froms[-1].end():].strip()):
            gap = gap[:froms[-1].start()]
    parts = _ABOUT.split(gap)
    if lead == "to":  # "to" seldom ends a class of cases, but "for the period October 2026 to ..." can be a range
        return not (len(parts) > 1 and re.search(r"\bperiods?\b", parts[-1], re.I))
    if len(parts) > 2 and _MONTH_NAMED.match(parts[-1]):
        parts.pop()  # "... for the month of December 2026 till": a named month is over; the date is the new one
    elif len(parts) > 1 and _YEAR_NAMED.fullmatch(parts[-1]):
        parts.pop()  # "... for FY 2025-26 till", likewise
    act = parts[-1]
    if len(parts) > 1:
        m = _ACT.match(act)
        if not m:
            return False
        act = act[m.end():]
    else:
        act = re.sub(r"\b(?:filing|furnishing|holding|submitting|reporting)\b", "", act, flags=re.I)
    return not (_DONE.search(act) or _CLASS_END.search(act) or _OTHER_ING.search(act))


def _is_deadline(before: str) -> str:
    """What makes the date after this text a deadline: 'extended' (a new date for an old one), 'due' (the title names a
    due date), 'asked' (something is to be filed or sent by then), or '' when nothing does."""
    m = _LEAD.search(before)
    if not m:
        # "Last date: 31.01.2027" / "Due date for comments : 31.01.2027"
        colon = re.search(rf"\b(?:{_DUE})\s*(?:\([^)]*\)\s*)?$", _COLON.sub("", before), re.I) or (
            before.rstrip().endswith(":") and re.search(rf"\b(?:{_DUE})\b[^.;:]{{0,80}}:\s*$", before, re.I))
        return "due" if colon else ""
    lead, text = " ".join(m.group(1).lower().split()), before[:m.start(1)]
    moves = lead in ("to", "till", "until", "upto", "up to")
    if moves and not (lead == "to" and _NOT_TO.search(text)):
        gap = _gap(_EXTENDED, text, stop=";", most=200)
        if gap is not None:
            if _DUE_ANY.search(text) or (_FILING.search(text) and not _STATE.search(text)):
                return "extended" if _extends(gap, lead) else ""
            return ""
    if lead in ("to", "as"):
        return ""
    if lead in ("is", "falls on", "by", "on or before", "latest by", "not later than", "no later than"):
        gap = _gap(_DUE_ANY, text)
        if gap is not None and not _DATE.search(gap) and not _DONE.search(gap):
            return "due"
    if lead in ("is", "falls on"):
        return ""
    # "returns filing up to ..." describes a range; "comments invited till ..." closes
    gap = _gap(_INVITED if moves else _ASKED, text)
    if gap is None or _DATE.search(gap) or _DONE.search(gap):
        return ""
    if moves and not (_OPEN.search(text) and (not gap.strip() or re.search(_OPEN.pattern + r"\s*$", gap, re.I))):
        return ""  # "bids for a maintenance contract up to ...", "comments on the order effective till ..."
    asked = text[:len(text) - len(gap)]  # "exemption from filing ... by": the date bounds the exemption
    return "" if _STATE.search(asked) and not _INVITED.search(asked) else "asked"


def suggest(title: str, published: date | None) -> date | None:
    """The deadline a title states outright, or None. `published` is the item's own date, used to rule out
    dates already past when it was issued."""
    text = " ".join((title or "").split())
    if _NEGATED.search(text):
        return None
    found: dict[str, set[date]] = {"extended": set(), "due": set(), "asked": set()}
    for m in _DATE.finditer(text):
        kind = _is_deadline(text[:m.start()])
        if kind == "asked" and _COUNTED.search(text):
            kind = ""
        d = _to_date(m) if kind else None
        if d and not _OWN_DATE_AFTER.match(text[m.end():]):
            found[kind].add(d)
    best = found["extended"] or found["due"] | found["asked"]  # "last date 31 Jan extended to 15 Feb": the new date is the one
    if len(best) != 1:
        return None
    d = best.pop()
    if published and not 0 <= (d - published).days <= MAX_AHEAD_DAYS:
        return None
    return d
