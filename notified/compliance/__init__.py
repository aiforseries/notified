"""Regular filings and one-off events: reads the rule files beside this one and works out who they apply to and when.

rules_*.json hold the law; this module only does the arithmetic. A filing's key is "<rule id>|<period>", and what the
user records is stored under it, so the period formats below must never change:
  month "2026-12", quarter "2026-27-Q3", half "2026-27-H1", financial year "2026-27", instalment "2026-27-I3".
Dates are never moved for weekends or holidays, as no return gets that by itself."""
from __future__ import annotations

import calendar
import json
import logging
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from ..paths import resource

log = logging.getLogger("notified")

AREAS = ("GST", "Income tax", "TDS", "PF and ESI", "MCA", "SEBI", "Other")   # in the order a CA works through them
PRACTICES = ("ca", "cs", "both")


def area_order(practice: str) -> tuple[str, ...]:
    """The areas with the user's own work first. It only sets the order: every area is there for everyone."""
    first = ("MCA", "SEBI") if practice == "cs" else ()
    return (*first, *(a for a in AREAS if a not in first))


TYPES = {"private": "Private limited company", "public": "Public limited company, not listed", "listed": "Listed company",
         "opc": "One person company", "llp": "LLP", "partnership": "Partnership firm", "proprietor": "Proprietor",
         "trust": "Trust or society", "other": "Other"}
COMPANIES = ("private", "public", "listed", "opc")
# (key, question, help, what it says when the answer is yes, and when it is no)
FACTS = (
    ("gst", "Is it registered for GST?", "Yes if it has a GSTIN.", "Registered for GST", "Not registered for GST"),
    ("gst_annual", "Is its turnover above Rs 2 crore a year?", "Count all-India turnover on one PAN. Up to Rs 2 crore, the GST annual return is not needed.",
     "Turnover above Rs 2 crore", "Turnover up to Rs 2 crore"),
    ("tds", "Does it deduct TDS or collect TCS?",
     "Yes if it has a TAN, or pays salary, rent, interest, contractors or professionals with tax deducted.", "Deducts TDS", "Does not deduct TDS"),
    ("tds_salary", "Does it deduct TDS on salaries?", "Yes if at least one employee is paid enough for tax to be deducted.", "Deducts TDS on salaries", "No TDS on salaries"),
    ("tds_nonresident", "Does it deduct TDS on payments to non-residents?", "Yes for interest, fees, royalty or other payments to anyone who is not resident in India.",
     "Deducts TDS on payments to non-residents", "No TDS on payments to non-residents"),
    ("tcs", "Does it collect TCS?", "Yes if it sells scrap, motor vehicles, liquor, minerals, tour packages or anything else on which tax is collected.",
     "Collects TCS", "Does not collect TCS"),
    ("pf", "Is it registered for provident fund (EPFO)?", "Yes if it has a PF establishment code.", "Registered for PF", "Not registered for PF"),
    ("esi", "Is it registered for ESI (ESIC)?", "Yes if it has an ESIC employer code.", "Registered for ESI", "Not registered for ESI"),
    ("tax_audit", "Does it need a tax audit?", "Yes if its accounts are audited under the Income-tax Act. Change it in the year its turnover crosses the audit limit.", "Needs a tax audit", "No tax audit"),
    ("advance_tax", "Does it have to pay advance tax?", "Yes if its income tax for the year is Rs 10,000 or more after TDS and TCS.", "Pays advance tax", "No advance tax"),
    ("presumptive", "Is its income taxed on a presumptive basis?", "Yes if tax is on a fixed share of turnover or receipts, without regular books. All advance tax is then due by 15 March.",
     "Presumptive income", "Not on presumptive income"),
    ("trust_audit", "Does the trust need an audit report?", "Yes if it is registered or approved as a non-profit for income tax, and its income before the exemption is above the basic exemption limit.",
     "Trust needs an audit report", "Trust needs no audit report"),
    ("donations_80g", "Is it approved for 80G donations?", "Yes if donors can claim a deduction. It then reports donations and gives certificates.", "Approved for 80G donations", "Not approved for 80G donations"),
    ("small_company", "Is it a small company?",
     "Yes if it is one under the Companies Act, by paid-up capital and turnover. A public, holding or subsidiary company never is one.",
     "Small company", "Not a small company"),
    ("nbfc", "Is it an NBFC?", "Yes if it is registered with the RBI as a non-banking financial company.", "NBFC", "Not an NBFC"),
    ("has_msme_dues", "Does it owe micro or small enterprises for more than 45 days?",
     "Yes if goods or services accepted from them are still unpaid after 45 days.", "Owes micro or small enterprises for over 45 days",
     "No dues to micro or small enterprises over 45 days"),
    ("has_deposits_or_loans", "Does it have deposits or loans to report?",
     "Yes if money it received was outstanding on 31 March, including loans and advances that do not count as deposits.",
     "Has deposits or loans outstanding", "No deposits or loans outstanding"),
    ("csr", "Does CSR apply to it?", "Yes if, in the year before, net worth was Rs 500 crore or more, turnover Rs 1,000 crore or more, or net profit Rs 5 crore or more.",
     "CSR applies", "CSR does not apply"),
    ("foreign_investment", "Does it have foreign investment, or has it invested abroad?", "Yes if shares, capital or loans between group companies were outstanding on 31 March.",
     "Has foreign investment, or has invested abroad", "No foreign investment, and none made abroad"),
    ("invested_abroad", "Has it invested in an entity outside India?", "Yes if it holds shares or capital in a foreign company, joint venture or subsidiary.",
     "Has invested abroad", "Has not invested abroad"),
    ("sme_exchange", "Is it listed on an SME exchange?", "Yes for NSE Emerge or BSE SME.", "Listed on an SME exchange", "Listed on the main board"),
    ("governance_exempt", "Is it exempt from the corporate governance rules?",
     "Yes if paid-up capital is up to Rs 10 crore and net worth up to Rs 25 crore. Companies on an SME exchange are exempt too.",
     "Exempt from the corporate governance rules", "Corporate governance rules apply"),
)
FACT_KEYS = tuple(f[0] for f in FACTS)
SCHEMES = {"monthly": "Files GST returns monthly", "qrmp": "Files GST returns quarterly (QRMP)"}
QUESTIONS = {"type": "What kind of client is it?", "gst_scheme": "Does it file GST returns monthly or quarterly (QRMP)?",
                      **{f[0]: f[1] for f in FACTS}}
NEEDS = {"gst_annual": "gst", "tds_salary": "tds", "tds_nonresident": "tds", "tcs": "tds", "presumptive": "advance_tax", "invested_abroad": "foreign_investment"}   # asked only after a yes to the other
_ONLY = {   # for every other kind of client the answer is no
    "small_company": ("private", "opc", "other"), "presumptive": ("proprietor", "partnership", "other"), "trust_audit": ("trust",), "donations_80g": ("trust",),
    "csr": ("private", "public", "listed"), "sme_exchange": ("listed",), "governance_exempt": ("listed",)}

_QUARTERS = {"Q1": 6, "Q2": 9, "Q3": 12, "Q4": 3}   # last month of each
_HALVES = {"H1": 9, "H2": 3}
_FY = re.compile(r"(\d{4})-(\d{2})")


# ---------------------------------------------------------------- calendar arithmetic

def fy_year(d: date) -> int:
    """The year in which d's financial year starts."""
    return d.year if d.month >= 4 else d.year - 1


def fy_name(start: int) -> str:
    return f"{start}-{(start + 1) % 100:02d}"


def fy_end(start: int) -> date:
    return date(start + 1, 3, 31)


def parse_fy(s: str) -> int | None:
    """2025 for "2025-26"; None when it isn't a financial year."""
    m = _FY.fullmatch(s or "")
    return int(m[1]) if m and (int(m[1]) + 1) % 100 == int(m[2]) and 1900 < int(m[1]) < 2200 else None


def month_end(y: int, m: int) -> date:
    return date(y, m, calendar.monthrange(y, m)[1])


def on_day(y: int, m: int, day: int) -> date:
    """That day of the month, or its last day when the month is shorter."""
    return date(y, m, min(day, calendar.monthrange(y, m)[1]))


def add_months(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return on_day(y, m + 1, d.day)


def _mmdd(s: str) -> tuple[int, int]:
    m, d = map(int, s.split("-"))
    if not (1 <= m <= 12 and 1 <= d <= calendar.monthrange(2024, m)[1]):
        raise ValueError(s)
    return m, d


def _first_after(mmdd: str, end: date) -> date:
    m, d = _mmdd(mmdd)
    got = on_day(end.year, m, d)
    return got if got > end else on_day(end.year + 1, m, d)


def _long(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


# ---------------------------------------------------------------- AGM

def first_fy(incorporated: date | None, type_: str) -> int | None:
    """The first financial year of a company: one formed from January to March closes its first books a year later."""
    if not incorporated:
        return None
    y = fy_year(incorporated)
    return y + 1 if type_ in COMPANIES and incorporated.month <= 3 else y


def agm_last_day(fy: int, incorporated: date | None = None, type_: str = "", previous: date | None = None) -> date:
    """The last day for a financial year's AGM: six months after it ends (nine for the first one), and not more than
    15 months after the AGM before it."""
    if first_fy(incorporated, type_) == fy:
        return date(fy + 1, 12, 31)
    last = date(fy + 1, 9, 30)
    return min(last, add_months(previous, 15)) if previous else last


# ---------------------------------------------------------------- due dates

@dataclass(frozen=True)
class Occ:
    period: str        # as in the filing key
    label: str         # as people say it
    end: date          # last day of the period
    due: date
    estimated: bool = False
    note: str = ""


@dataclass
class Who:
    """What the due dates of one client depend on."""
    type: str = ""
    incorporated: date | None = None
    agm: dict[int, date] = field(default_factory=dict)   # by the year the financial year starts in


def _period_end(kind: str, period: str) -> tuple[date, int, str] | None:
    """(last day, year the FY starts in, Q3 / H1 / I2 / "") of a period, None when it isn't one of this kind."""
    if kind == "month":
        m = re.fullmatch(r"(\d{4})-(\d{2})", period)
        if not m or not 1 <= int(m[2]) <= 12 or not 1900 < int(m[1]) < 2200:
            return None
        end = month_end(int(m[1]), int(m[2]))
        return end, fy_year(end), ""
    fy, _, part = (period, "", "") if kind in ("year", "agm") else period.rpartition("-")
    y = parse_fy(fy)
    if y is None:
        return None
    if kind in ("year", "agm"):
        return fy_end(y), y, ""
    if kind in ("quarter", "half"):
        last = (_QUARTERS if kind == "quarter" else _HALVES).get(part)
        return (month_end(y + (last < 4), last), y, part) if last else None
    return (fy_end(y), y, part) if re.fullmatch(r"I[1-9]\d?", part) else None


def occurrence_end(period: str) -> date | None:
    """The last day of a quarter or half-year, from its name in a filing's key."""
    got = _period_end("quarter" if "-Q" in period else "half", period)
    return got and got[0]


def is_agm(due: dict) -> bool:
    """Whether what is due is the AGM itself."""
    return due.get("after") == "agm" and not due.get("days") and not due.get("months")


def kind_of(due: dict) -> str:
    return "agm" if due.get("after") == "agm" else due.get("every", "")


def occurrence(due: dict, period: str, who: Who = Who()) -> Occ | None:
    """One period's due date; None if the rule has no such period or did not cover it (from / until)."""
    kind = kind_of(due)
    got = _period_end(kind, period)
    if not got:
        return None
    end, y, part = got
    if due.get("from") and end < date.fromisoformat(due["from"]) or due.get("until") and end > date.fromisoformat(due["until"]):
        return None
    if who.incorporated and end < who.incorporated and not due.get("calendar_year"):   # that one ends on the due date
        return None
    estimated, note = False, ""
    if kind == "month":
        special = (due.get("month_days") or {}).get(str(end.month))
        if special:
            on = _first_after(special, end)
        else:
            n = end.year * 12 + end.month - 1 + due.get("after_months", 1)
            on = on_day(n // 12, n % 12 + 1, 31 if due["day"] == "last" else int(due["day"]))
        label = f"{end:%B %Y}"
    elif kind in ("quarter", "half"):
        if part not in due["dates"]:
            return None
        on = _first_after(due["dates"][part], end)
        start = add_months(end.replace(day=1), -2 if kind == "quarter" else -5)
        label = f"{start:%B}{f' {start.year}' if start.year != end.year else ''} to {end:%B %Y}"
    elif kind == "year":
        on = _first_after(due["date"], end)
        if due.get("years_after"):
            on = _first_after(due["date"], end.replace(year=end.year + due["years_after"]))
        if who.incorporated and on < who.incorporated:
            return None
        # what the law counts from January, or does for the year that has just begun, is named after that year
        label = str(on.year) if due.get("calendar_year") else f"FY {fy_name(fy_year(on)) if due.get('label') == 'due_fy' else period}"
    elif kind == "instalments":
        n = int(part[1:])
        if n > len(due["dates"]):
            return None
        m, d = _mmdd(due["dates"][n - 1])
        on = on_day(y + (m < 4), m, d)
        if who.incorporated and on < who.incorporated:
            return None
        label = f"Instalment {n} of {len(due['dates'])}, FY {fy_name(y)}" if len(due["dates"]) > 1 else f"FY {fy_name(y)}"
        if due.get("label") == "month_before":   # a payment for the month before the one it falls due in
            label = f"{add_months(on.replace(day=1), -1):%B %Y}"
    else:
        first = first_fy(who.incorporated, who.type)
        if first is not None and y < first:
            return None
        held = who.agm.get(y)
        base = held or agm_last_day(y, who.incorporated, who.type, who.agm.get(y - 1))
        on = add_months(base, due.get("months") or 0) + timedelta(days=due.get("days") or 0)
        estimated, label = not held or held > date.today(), f"FY {period}"
        if not held:
            note = f"Estimated from {_long(base)}, the last day for the AGM. Enter the AGM date to get the exact one."
        if not held and is_agm(due):   # the last day for the AGM is its due date, not an estimate of one
            estimated, note = False, ""
        elif held and estimated:
            note = f"Worked out from the AGM planned for {_long(held)}."
    return Occ(period, label, end, on, estimated, note)


def _periods(due: dict, first: int, last: int):
    """Every period of the financial years first..last."""
    kind = kind_of(due)
    for y in range(first, last + 1):
        fy = fy_name(y)
        if kind == "month":
            yield from (f"{y + (m < 4)}-{m:02d}" for m in (4, 5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3))
        elif kind in ("quarter", "half"):
            yield from (f"{fy}-{p}" for p in due["dates"])
        elif kind == "instalments":
            yield from (f"{fy}-I{n}" for n in range(1, len(due["dates"]) + 1))
        else:
            yield fy


def _first_looked_at(due: dict, lo: date) -> int:
    """The earliest financial year with a period that can fall due on or after lo."""
    return fy_year(lo) - 2 - (due.get("years_after") or 0) - (due.get("after_months") or 0) // 12


def formed_before(due: dict, lo: date, who: Who) -> bool:
    """The client is older than every period occurrences() looks at, so its incorporation date changes none of them. Not
    for what is counted from the AGM, where the first financial year has rules of its own."""
    return bool(who.incorporated) and kind_of(due) != "agm" and who.incorporated < date(_first_looked_at(due, lo), 4, 1)


def occurrences(due: dict, lo: date, hi: date, who: Who = Who()) -> list[Occ]:
    """The periods whose due date falls in lo..hi, earliest first."""
    found = (occurrence(due, p, who) for p in _periods(due, _first_looked_at(due, lo), fy_year(hi)))
    return sorted((o for o in found if o and lo <= o.due <= hi), key=lambda o: (o.due, o.end))


def event_due(form: dict, on: date) -> date:
    """Counted from the event, leaving out the day itself: 30 days from 1 January is 31 January. With "from": "month_end"
    the count starts at the end of the event's month, and whole months end on the last day of a month."""
    if form.get("before"):   # to be done that many days before what is planned
        return on - timedelta(days=form["days"])
    if form.get("from") == "month_end":
        end, special = month_end(on.year, on.month), (form.get("month_days") or {}).get(str(on.month))
        if special:
            return _first_after(special, end)
        if form.get("months"):
            later = add_months(end.replace(day=1), form["months"])
            end = month_end(later.year, later.month)
        return end + timedelta(days=form.get("days") or 0)
    return add_months(on, form.get("months") or 0) + timedelta(days=form.get("days") or 0)


# ---------------------------------------------------------------- who a rule applies to

def fact(client: dict, key: str) -> bool | None:
    """True, False, or None when nobody has said."""
    if client.get("type") and client["type"] not in _ONLY.get(key, TYPES) or key in NEEDS and fact(client, NEEDS[key]) is False:
        return False
    v = (client.get("facts") or {}).get(key)
    return v if isinstance(v, bool) else None


def applies(rule: dict, client: dict) -> tuple[bool | None, list[str], list[str]]:
    """(yes / no / None = can't tell, what has to be asked, why it applies in plain words). An unanswered question never
    counts as "no"."""
    cond, ask, why = rule.get("applies") or {}, [], []
    t = client.get("type") or ""
    if cond.get("types") or cond.get("not_types"):
        if not t:
            ask.append("type")
        elif cond.get("types") and t not in cond["types"] or t in (cond.get("not_types") or ()):
            return False, [], []
        else:
            why.append(TYPES.get(t, t))
    names = {f[0]: f for f in FACTS}
    for key, want in (cond.get("facts") or {}).items():
        have = fact(client, key)
        if have is None:
            ask.append(key)
        elif have != want:
            return False, [], []
        else:
            if t not in TYPES or t in _ONLY.get(key, TYPES):   # what goes without saying for this type isn't said
                why.append(names[key][3 if want else 4] if key in names else key)
    if cond.get("scheme"):
        have = client.get("gst_scheme") or ""
        if fact(client, "gst") is False or have and have != cond["scheme"]:
            return False, [], []
        if have:
            why.append(SCHEMES[have])
        else:
            ask.append("gst_scheme")
    ask += [k for k in rule.get("maybe") or () if k not in ask and (
        not client.get("gst_scheme") and fact(client, "gst") is not False if k == "gst_scheme" else not t if k == "type"
        else fact(client, k) is None)]
    if "gst" in ask and "gst_scheme" in ask:   # one question at a time: the answer to the first may settle both
        ask.remove("gst_scheme")
    ask = [k for k in ask if NEEDS.get(k) not in ask]
    return (None if ask else True), ask, why or ([TYPES[t]] if t in TYPES else [])


# ---------------------------------------------------------------- the rule files

@dataclass
class Book:
    rules: dict[str, dict] = field(default_factory=dict)
    events: dict[str, dict] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)


_ID = re.compile(r"[a-z0-9][a-z0-9_.-]*")


def _check_text(where: str, r: dict, need: tuple, out: list[str]):
    out += [f"{where}: {k} is missing" for k in need if not str(r.get(k) or "").strip()]
    out += [f"{where}: {k} is not an https link" for k in ("portal", "source")
            if r.get(k) and not re.match(r"https://[^\s/]+\.[^\s/]+", str(r[k]))]
    out += [f"{where}: {k} should be a list of sentences" for k in ("steps", "keep_ready")
            if not isinstance(r.get(k, []), list) or not all(isinstance(x, str) for x in r.get(k, []))]
    if not isinstance(r.get("task", False), bool):
        out.append(f"{where}: task must be true or false")
    if r.get("confidence") not in ("sure", "check"):
        out.append(f"{where}: confidence must be sure or check")


def _check_cond(where: str, c, out: list[str]):
    if not isinstance(c, dict):
        out.append(f"{where}: applies should be an object")
        return
    out += [f"{where}: unknown condition {k}" for k in c if k not in ("types", "not_types", "facts", "scheme")]
    out += [f"{where}: unknown type {t}" for t in [*(c.get("types") or []), *(c.get("not_types") or [])] if t not in TYPES]
    facts = c.get("facts") or {}
    out += [f"{where}: unknown fact {k}" for k, v in facts.items() if k not in FACT_KEYS or not isinstance(v, bool)]
    if c.get("scheme") and c["scheme"] not in SCHEMES:
        out.append(f"{where}: unknown scheme {c['scheme']}")


def check_rule(r: dict) -> list[str]:
    """What is wrong with a rule; nothing means its due dates can be worked out."""
    out: list[str] = []
    where = f"rule {r.get('id')}"
    if not _ID.fullmatch(str(r.get("id") or "")):
        out.append(f"{where}: the id must be lower-case letters, digits, - _ or .")
    _check_text(where, r, ("name", "form", "area", "regulator", "who", *(() if r.get("task") else ("portal",)), "source"), out)
    if r.get("area") not in AREAS:
        out.append(f"{where}: unknown area {r.get('area')}")
    _check_cond(where, r.get("applies") or {}, out)
    out += [f"{where}: unknown fact {k} under maybe" for k in r.get("maybe") or () if k not in QUESTIONS]
    due = r.get("due") or {}
    try:
        kind, days = kind_of(due), due.get("day")
        if kind not in ("month", "quarter", "half", "year", "instalments", "agm"):
            raise ValueError("unknown kind of due date")
        if kind == "month" and days != "last" and not 1 <= int(days) <= 31:
            raise ValueError("day")
        if kind == "month" and any(not 1 <= int(m) <= 12 for m in due.get("month_days") or {}):
            raise ValueError("month_days")
        if kind in ("quarter", "half") and (not due["dates"] or set(due["dates"]) - set(_QUARTERS if kind == "quarter" else _HALVES)):
            raise ValueError("dates")
        if kind == "agm" and due.get("days") is None and due.get("months") is None:
            raise ValueError("days or months after the AGM")
        if due.get("label") not in (None, *{"year": ("due_fy",), "instalments": ("month_before",)}.get(kind, ())):
            raise ValueError("label")
        for k in ("from", "until"):
            if due.get(k):
                date.fromisoformat(due[k])
        free = {k: v for k, v in due.items() if k not in ("from", "until")}
        if not [occurrence(free, p) for p in _periods(free, 2026, 2026)]:
            raise ValueError("no period")
    except (KeyError, TypeError, ValueError, AttributeError) as e:
        out.append(f"{where}: due date can't be worked out ({e})")
    return out


def check_event(e: dict) -> list[str]:
    out: list[str] = []
    where = f"event {e.get('id')}"
    if not _ID.fullmatch(str(e.get("id") or "")):
        out.append(f"{where}: the id must be lower-case letters, digits, - _ or .")
    out += [f"{where}: {k} is missing" for k in ("name", "ask") if not str(e.get(k) or "").strip()]
    _check_cond(where, e.get("applies") or {}, out)
    out += [f"{where}: {k} should be text" for k in ("date_is", "keywords") if not isinstance(e.get(k, ""), str)]
    extra = {x.get("key") for x in e.get("extra") or ()}
    if any(not x.get("key") or not x.get("label") for x in e.get("extra") or ()):
        out.append(f"{where}: a question has no key or label")
    if not e.get("forms"):
        out.append(f"{where}: no forms")
    ids = [f.get("id") for f in e.get("forms") or ()]
    out += [f"{where}: form id {i} is used twice" for i in {i for i in ids if ids.count(i) > 1}]
    for f in e.get("forms") or ():
        at = f"{where}, form {f.get('id')}"
        if not _ID.fullmatch(str(f.get("id") or "")):
            out.append(f"{at}: the id must be lower-case letters, digits, - _ or .")
        _check_text(at, f, ("name", "form", *(() if f.get("task") else ("portal",)), "source"), out)
        _check_cond(at, f.get("applies") or {}, out)
        out += [f"{at}: unknown fact {k} under maybe" for k in f.get("maybe") or () if k not in QUESTIONS]
        if f.get("from") not in (None, "month_end"):
            out.append(f"{at}: from can only be month_end")
        if f.get("before") and (not isinstance(f.get("days"), int) or not (e.get("planned") or {}).get("name")):
            out.append(f"{at}: before needs days, and an event that can be planned")
        if f.get("month_days"):
            try:
                if f.get("from") != "month_end" or any(not 1 <= int(m) <= 12 for m in f["month_days"]):
                    raise ValueError
                [_mmdd(d) for d in f["month_days"].values()]
            except (ValueError, AttributeError, TypeError):
                out.append(f"{at}: month_days can't be worked out")
        if not any(isinstance(f.get(k), int) and not isinstance(f.get(k), bool) and f[k] >= 0 for k in ("days", "months")):
            out.append(f"{at}: days or months is missing")
        out += [f"{at}: asks for {k}, which is not a question of this event" for k in f.get("when") or {} if k not in extra]
    return out


def load(files: list[Path] | None = None) -> Book:
    """Read the rule files. An entry that can't be used is left out and listed in problems, never guessed at."""
    if files is None:
        files = sorted(resource("compliance").glob("rules_*.json"))
    book = Book()
    for p in files:
        try:
            data = json.loads(Path(p).read_text(encoding="utf-8"))
            checked = date.fromisoformat(data["checked"]).isoformat()
            rules, events = list(data.get("rules") or []), list(data.get("events") or [])
        except (OSError, ValueError, KeyError, TypeError) as e:
            book.problems.append(f"{Path(p).name}: {type(e).__name__}: {e}")
            continue
        for what, entries, check, into in (("rule", rules, check_rule, book.rules), ("event", events, check_event, book.events)):
            for r in entries:
                bad = check(r) if isinstance(r, dict) else [f"{what}: not an object"]
                if not bad and r["id"] in into:
                    bad = [f"{what} {r['id']}: the id is used twice"]
                book.problems += [f"{Path(p).name}: {b}" for b in bad]
                if not bad:
                    into[r["id"]] = {**r, "checked": r.get("checked") or checked}
    if not files:
        book.problems.append("no rule files found")
    for b in book.problems:
        log.warning("filing rules: %s", b)
    return book


_book: tuple[tuple, Book] | None = None


def book() -> Book:
    """The shipped rules, read again only when a file changes."""
    global _book
    files = sorted(resource("compliance").glob("rules_*.json"))
    if not files and _book:
        return _book[1]   # something cleared the unpacked files while the app was open
    key = tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in files)
    if _book is None or _book[0] != key:
        _book = (key, load(files))
    return _book[1]
