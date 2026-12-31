"""Clients: their profile, the import from Excel or CSV, and which updates may affect them.

Nothing here decides for the user: a missing answer stays "unknown", and a match always says what it rests on."""
from __future__ import annotations

import csv
import functools
import io
import json
import re
import threading
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

from . import watch
from .compliance import COMPANIES, FACT_KEYS, FACTS, QUESTIONS, NEEDS, SCHEMES, TYPES, Book, area_order, fact, fy_name, fy_year, parse_fy
from .store import Store
from .tagger import NOISE_TAGS

MAX_ROWS = 5000
CIN = re.compile(r"[LU]\d{5}[A-Z]{2}\d{4}[A-Z]{3}\d{6}")
LLPIN = re.compile(r"[A-Z]{3}-?\d{4}")
PAN = re.compile(r"[A-Z]{5}\d{4}[A-Z]")
GSTIN = re.compile(r"\d{2}(?:[A-Z]{5}\d{4}|[A-Z]{4}\d{5})[A-Z][0-9A-Z]{3}")   # the second form is that of one who only deducts TDS
CIN_HELP = "A CIN has 21 characters and starts with L or U, for example U + 5 digits + state + year + 3 letters + 6 digits."
LLPIN_HELP = "An LLPIN is three letters and four digits, with a hyphen between them."


ANSWERS = {"yes": True, "no": False, "": None, "unknown": None, None: None, True: True, False: False}


class Problem(ValueError):
    """Something the user can put right; the text is shown as it is."""


def squash(s) -> str:
    return " ".join(str(s or "").split())


def same_name(name: str) -> str:
    """Two spellings of one name compare equal: case, punctuation and Ltd / Limited don't matter."""
    s = re.sub(r"[^\w\s]", " ", name.casefold().replace("&", " and "))
    s = re.sub(r"\bprivate\b", "pvt", re.sub(r"\blimited\b", "ltd", re.sub(r"^\s*m s\s", "", s)))
    return " ".join(s.split())


def to_date(v, what: str) -> date:
    try:
        d = date.fromisoformat(v) if isinstance(v, str) else v
        assert isinstance(d, date)
    except (ValueError, AssertionError):
        raise Problem(f"Enter the {what} as a full date.") from None
    if not 1900 <= d.year <= 2100:
        raise Problem(f"Check the year of the {what}: it reads {d.year:04d}.")
    return d


def gstin_ok(s: str) -> bool:
    """The pattern, and the last character, which is worked out from the others: a slip in typing shows."""
    if not GSTIN.fullmatch(s):
        return False
    chars, total = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ", 0
    for n, c in enumerate(s[:14]):
        total += sum(divmod(chars.index(c) * (1 + n % 2), 36))
    return s[14] == chars[-total % 36]


# ---------------------------------------------------------------- profile

def clean(data: dict, old: dict | None = None) -> dict:
    """A profile ready to store: what `data` holds laid over the `old` one. Problem when something can't be right."""
    if not isinstance(data, dict):
        raise Problem("There is nothing to save.")
    old = old or {}
    out = {k: old.get(k, "") for k in ("name", "type", "industry", "owner", "notes", "cin", "gst_scheme", "incorporated", "pan", "address")}
    out.update(watch=old.get("watch", []), gstin=list(old.get("gstin") or []), facts=dict(old.get("facts") or {}))
    for k in ("name", "type", "industry", "owner", "gst_scheme", "incorporated"):
        if k in data:
            out[k] = squash(data[k])
    if not out["name"]:
        raise Problem("Enter the client's name.")
    if len(out["name"]) > 200:
        raise Problem("The name is too long. Keep it under 200 characters.")
    if out["type"] not in TYPES:
        raise Problem("Choose what kind of client this is.")
    answers = data.get("facts") or {}
    said = {"yes": "qrmp", "no": "monthly", True: "qrmp", False: "monthly"}.get(answers.get("gst_scheme"), "")
    if "gst_scheme" in answers and said != old.get("gst_scheme", "") and out["gst_scheme"] == old.get("gst_scheme", ""):
        out["gst_scheme"] = said   # answered as a yes / no question, like the facts
    if out["gst_scheme"] and out["gst_scheme"] not in SCHEMES:
        raise Problem("Choose monthly or quarterly GST returns.")
    if "notes" in data:
        out["notes"] = str(data["notes"] or "").replace("\r\n", "\n").strip()
    if "address" in data:
        out["address"] = str(data["address"] or "").replace("\r\n", "\n").strip()[:600]
    if "gstin" in data:
        got = data["gstin"] or []
        got = [re.sub(r"\s", "", str(g)).upper() for g in (re.split(r"[,;\n]", got) if isinstance(got, str) else got)]
        out["gstin"] = list(dict.fromkeys(g for g in got if g))
        wrong = next((g for g in out["gstin"] if not gstin_ok(g)), None)
        if wrong:
            raise Problem(f"Check the GSTIN {wrong[:20]}: it has 15 characters, and one of these is wrong or missing.")
    if "pan" in data:
        out["pan"] = re.sub(r"\s", "", str(data["pan"] or "")).upper()
    if out["pan"] and not PAN.fullmatch(out["pan"]):
        raise Problem("Check the PAN. It has five letters, four digits and a letter.")
    if {"gstin", "pan"} & set(data):
        pans = [g[2:12] for g in out["gstin"] if PAN.fullmatch(g[2:12])]
        out["pan"] = out["pan"] or next(iter(pans), "")
        if any(p != out["pan"] for p in pans):
            raise Problem("The GSTIN and the PAN don't belong together: characters 3 to 12 of a GSTIN are the PAN.")
    if "cin" in data:
        out["cin"] = squash(data["cin"]).upper().replace(" ", "")
    if out["cin"] and out["type"] in COMPANIES and not CIN.fullmatch(out["cin"]):
        raise Problem("Check the CIN. " + CIN_HELP)
    if out["cin"] and out["type"] == "llp" and not LLPIN.fullmatch(out["cin"]):
        raise Problem("Check the LLPIN. " + LLPIN_HELP)
    if out["incorporated"]:
        d = to_date(out["incorporated"], "incorporation date")
        if d > date.today():
            raise Problem("The incorporation date is in the future.")
        out["incorporated"] = d.isoformat()
    if "watch" in data:
        terms = data["watch"] or []
        out["watch"], dropped = watch.clean_terms(re.split(r"[,;\n]", terms) if isinstance(terms, str) else terms)
        if dropped:
            raise Problem(f'The watch term "{dropped[0][:60]}" can\'t be used.')
    for k, v in answers.items():
        if k in FACT_KEYS:
            if v not in ANSWERS:
                raise Problem(f"{QUESTIONS[k]} Answer yes, no or not sure.")
            out["facts"][k] = ANSWERS[v]
    if out["gstin"] and "gstin" in data and out["facts"].get("gst") is None:
        out["facts"]["gst"] = True
    if out["facts"].get("gst") is False:
        out["gst_scheme"] = ""
    out["facts"] = {k: out["facts"].get(k) for k in FACT_KEYS}
    return out


def from_row(row: dict, agm: dict[str, str] | None = None) -> dict:
    d = json.loads(row["data"] or "{}")
    return {"id": row["id"], "gstin": [], "pan": "", "address": "", **d, "name": row["name"], "type": row["type"] or "", "typeLabel": TYPES.get(row["type"], ""),
            "facts": {k: (d.get("facts") or {}).get(k) for k in FACT_KEYS}, "agm": agm or {},
            "fy_end": "31 March", "created": (row["created"] or "")[:10], "updated": row["updated"]}


def public(c: dict) -> dict:
    """A client as the page sees it: facts are "yes", "no" or "" (nobody has said)."""
    word = {True: "yes", False: "no", None: ""}
    return {**c, "facts": {**{k: word[v] for k, v in c["facts"].items()},
                           "gst_scheme": {"qrmp": "yes", "monthly": "no"}.get(c.get("gst_scheme"), "")}}


def load(st: Store, client_id: int | None = None) -> list[dict]:
    agm: dict[int, dict[str, str]] = {}
    for r in st.rows("client_agm"):
        agm.setdefault(r["client_id"], {})[r["fy"]] = r["date"]
    rows = st.rows("clients") if client_id is None else st.rows("clients", id=client_id)
    return sorted((from_row(r, agm.get(r["id"])) for r in rows), key=lambda c: c["name"].casefold())


def one(st: Store, client_id) -> dict:
    got = load(st, client_id) if isinstance(client_id, int) and not isinstance(client_id, bool) else []
    if not got:
        raise Problem("That client is no longer in the app.")
    return got[0]


def change(profile: dict, client_id: int | None = None) -> tuple[str, dict, dict]:
    """The row to write for a cleaned profile."""
    values = {"name": profile["name"], "type": profile["type"],
              "data": json.dumps({k: v for k, v in profile.items() if k not in ("name", "type")}, ensure_ascii=False)}
    if client_id is None:
        values["created"] = datetime.now().isoformat(timespec="seconds")
    return "clients", {"id": client_id}, values


def check_unused(name: str, clients: list[dict], but: int | None = None):
    twin = next((c for c in clients if c["id"] != but and same_name(c["name"]) == same_name(name)), None)
    if twin:
        raise Problem(f"There is already a client called {twin['name']}.")


def options(book: Book, practice: str = "ca") -> dict:
    """What the client form offers. `types` under a fact: the kinds of client for which a filing depends on it. `needs`:
    the fact that has to be a yes before this one is worth asking."""
    def types_for(key: str) -> list[str]:
        out = set()
        for r in [*book.rules.values(), *book.events.values()]:
            c = r.get("applies") or {}
            if key in (c.get("facts") or {}) or key in (r.get("maybe") or ()) or key == "gst_scheme" and c.get("scheme"):
                out |= {t for t in TYPES if t in (c.get("types") or TYPES) and t not in (c.get("not_types") or ())}
        return [t for t in TYPES if t in out and fact({"type": t}, key) is None]
    this = fy_year(date.today())
    return {"types": [{"key": k, "label": v} for k, v in TYPES.items()],
            "facts": [{"key": f[0], "label": f[3], "question": f[1].rstrip("?"), "help": f[2],
                       "types": list(COMPANIES) if f[0] == "nbfc" else types_for(f[0]),
                       "needs": NEEDS.get(f[0], "")} for f in FACTS]
            # not a line of its own on the form (types is empty): the form asks it under GST, a filing may ask it by itself
            + [{"key": "gst_scheme", "label": "Files GST returns quarterly (QRMP)", "types": [],
                "question": "Does it file GST returns quarterly, under the QRMP scheme",
                "help": "No means it files GSTR-1 and GSTR-3B every month."}],
            "schemes": [{"key": k, "label": v} for k, v in SCHEMES.items()], "schemeTypes": types_for("gst_scheme"),
            "questions": QUESTIONS, "areas": list(area_order(practice)), "agmTypes": [t for t in COMPANIES if t != "opc"],
            "agmYears": [fy_name(y) for y in (this - 1, this - 2, this)]}


def clean_agm(client: dict, fy: str, on: str) -> tuple[str, dict, dict | None]:
    y = parse_fy(fy)
    if y is None:
        raise Problem("Choose the financial year of the AGM.")
    key = {"client_id": client["id"], "fy": fy}
    if not on:
        return "client_agm", key, None
    d = to_date(on, "AGM date")
    if d <= date(y + 1, 3, 31):
        raise Problem(f"The AGM for FY {fy} is held after 31 March {y + 1}.")
    if d > date(y + 3, 3, 31):
        raise Problem(f"Check the year: that is long after FY {fy} ended.")
    return "client_agm", key, {"date": d.isoformat()}


# ---------------------------------------------------------------- import

_COLS = {
    "name": ("name", "client", "client name", "company", "company name", "name of client", "name of the client", "name of company", "name of the company",
             "client's name", "clients name", "name of assessee", "name of the assessee", "assessee", "assessee name", "party name", "name of party", "name of the party", "firm name", "entity name"),
    "type": ("type", "kind", "constitution", "entity type", "client type", "status", "type of client", "type of entity"),
    "industry": ("industry", "business", "nature of business", "sector"),
    "owner": ("owner", "handled by", "assigned to", "person in charge", "in charge", "staff", "partner", "handler", "incharge", "responsible"),
    "watch": ("watch terms", "watch", "terms", "keywords"),
    "notes": ("notes", "remarks", "note"),
    "cin": ("cin", "llpin", "cin/llpin", "cin / llpin", "cin or llpin", "cin no", "llpin no"),
    "gstin": ("gstin", "gstin/uin", "gst no", "gst number", "gst in", "gstin no", "gstin number", "gst registration no", "gst registration number"),
    "pan": ("pan", "pan no", "pan number", "pan card"),
    "address": ("address", "registered office", "registered address", "office address"),
    "incorporated": ("incorporated", "incorporation date", "date of incorporation", "incorporated on"),
    "gst_scheme": ("gst returns", "gst scheme", "gst return", "gst frequency"),
    "gst": ("gst", "gst registered", "registered for gst"),
    "gst_annual": ("turnover above rs 2 crore", "turnover above 2 crore", "gst annual return"),
    "tds": ("tds", "deducts tds", "tds/tcs"),
    "tds_salary": ("tds on salaries", "tds on salary", "salary tds"),
    "tds_nonresident": ("tds on non-residents", "tds on non residents", "non-resident tds"),
    "tcs": ("tcs", "collects tcs"),
    "advance_tax": ("advance tax", "pays advance tax"),
    "presumptive": ("presumptive income", "presumptive", "presumptive taxation"),
    "trust_audit": ("trust audit", "trust audit report"),
    "donations_80g": ("80g", "80g donations", "80g approval"),
    "csr": ("csr", "csr applies"),
    "foreign_investment": ("foreign investment", "fdi"),
    "invested_abroad": ("invested abroad", "overseas investment", "odi"),
    "sme_exchange": ("sme exchange", "sme listed", "listed on sme exchange"),
    "governance_exempt": ("exempt from corporate governance", "corporate governance exempt"),
    "pf": ("pf", "epf", "provident fund", "registered for pf"),
    "esi": ("esi", "esic", "registered for esi"),
    "tax_audit": ("tax audit",),
    "small_company": ("small company",),
    "nbfc": ("nbfc",),
    "has_msme_dues": ("msme dues over 45 days", "msme dues", "has msme dues"),
    "has_deposits_or_loans": ("deposits or loans", "has deposits or loans"),
}
_HEAD = {a: k for k, names in _COLS.items() for a in names}
# header, example, how to fill it in
TEMPLATE = (
    ("Name", "Required. Each client once."),
    ("Type", "Required. Private, Public, Listed, OPC, LLP, Partnership, Proprietor, Trust or Other."),
    ("CIN / LLPIN", "If you have it."),
    ("GSTIN", "15 characters. Several are separated by commas."),
    ("PAN", "Ten characters. It is read from the GSTIN if you leave it blank."),
    ("Address", "Printed at the head of letters."),
    ("Incorporation date", "Day-month-year, for example 15-08-2019."),
    ("Industry", "In a few words. Updates that mention it are pointed out."),
    ("Handled by", "Who in your team looks after this client."),
    ("GST", "Yes or No. Leave blank if you are not sure."),
    ("GST returns", "Monthly or Quarterly (QRMP)."),
    ("Turnover above Rs 2 crore", "Yes or No: is it above Rs 2 crore a year? It decides the GST annual return."),
    ("TDS", "Yes or No: does it deduct TDS or collect TCS?"),
    ("TDS on salaries", "Yes or No."),
    ("TDS on non-residents", "Yes or No: does it deduct TDS on payments to non-residents?"),
    ("TCS", "Yes or No: does it collect TCS?"),
    ("PF", "Yes or No: is it registered with EPFO?"),
    ("ESI", "Yes or No: is it registered with ESIC?"),
    ("Tax audit", "Yes or No."),
    ("Advance tax", "Yes or No: is its tax for the year Rs 10,000 or more after TDS?"),
    ("Presumptive income", "Yes or No. Only for proprietors and partnership firms."),
    ("Trust audit", "Yes or No. Only for trusts: does it need an audit report?"),
    ("80G donations", "Yes or No. Only for trusts: is it approved for 80G donations?"),
    ("Small company", "Yes or No. Only for private and one person companies."),
    ("NBFC", "Yes or No."),
    ("MSME dues over 45 days", "Yes or No: does it owe micro or small enterprises for more than 45 days?"),
    ("Deposits or loans", "Yes or No: money received and outstanding on 31 March, loans included."),
    ("CSR", "Yes or No. Only for companies."),
    ("Foreign investment", "Yes or No: foreign investment in it, or invested abroad."),
    ("Invested abroad", "Yes or No: does it hold shares in an entity outside India?"),
    ("SME exchange", "Yes or No. Only for listed companies."),
    ("Exempt from corporate governance", "Yes or No. Only for listed companies."),
    ("Watch terms", "Words to look for in updates, separated by commas."),
    ("Notes", "For your team only. Never printed in a client digest."),
)


def _type(s: str) -> str | None:
    t = re.sub(r"[^a-z ]", " ", s.casefold())
    t = " ".join(t.split())
    for key, rx in (("opc", r"\bopc\b|one person|single person"), ("llp", r"\bllp\b|limited liability partnership"),
                    ("listed", r"^(?!.*\b(?:not|non|un) ?listed\b).*\blisted\b"),
                    ("trust", r"\btrust\b|\bsociety\b|\bngo\b|\bnon profit\b"), ("private", r"\b(?:private|pvt)\b"), ("public", r"\bpublic\b"), ("partnership", r"\bpartnership\b|^firm$"), ("proprietor", r"proprietor|proprietary|^individual$"),
                    ("other", r"^others?$|\bhuf\b|\baop\b|\bboi\b")):
        if re.search(rx, t):
            return key
    return None


def type_from(name: str, pan: str = "") -> tuple[str, str]:
    """(kind of client, "name" or "PAN") when the name or the PAN says it for sure; ("", "") otherwise. "Ltd" alone is
    listed or not, and the PAN of a firm is also that of an LLP: those are asked."""
    n = " ".join(re.sub(r"[^a-z ]", " ", name.casefold()).split())
    for key, rx in (("opc", r"\bopc\b"), ("llp", r"\bllp\b|\blimited liability partnership$"), ("private", r"\b(?:private|pvt|p) (?:limited|ltd)\b"), ("other", r"\bhuf\b")):
        if re.search(rx, n):
            return key, "name"
    if PAN.fullmatch(pan) and not re.search(r"\b(?:limited|ltd)\b", n):
        got = {"P": "proprietor", "H": "other", "T": "trust"}.get(pan[3], "")
        return got, "PAN" if got else ""
    return "", ""


def _yes_no(s: str) -> bool | None:
    t = s.casefold().strip(" .")
    if t in ("yes", "y", "true", "1", "applicable", "registered", "✓", "✔"):
        return True
    if t in ("no", "n", "false", "0", "not applicable", "na", "n/a", "nil", "not registered"):
        return False
    raise ValueError


def _any_date(v) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    s = squash(v).replace("/", "-").replace(".", "-").replace(",", "")
    for f in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%d-%m-%Y", "%d-%b-%Y", "%d %b %Y", "%d %B %Y", "%d-%B-%Y"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    raise ValueError(s)


def _cell(v) -> str:
    if v is None:
        return ""
    return str(int(v)) if isinstance(v, float) and v.is_integer() else squash(v)


def _table(path: Path) -> list[list]:
    """The cells of the first sheet that has a Name column (or of the first sheet)."""
    ext = path.suffix.lower()
    if ext in (".csv", ".txt", ".tsv"):
        raw = path.read_bytes()
        for enc in (("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252", "latin-1")):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise Problem("That file can't be read. Save it as an Excel workbook and try again.")
        first = next((x for x in text.splitlines() if x.strip()), "")
        sep = max(",;\t", key=first.count)
        return [r for _, r in zip(range(MAX_ROWS + 50), csv.reader(io.StringIO(text, newline=""), delimiter=sep))]
    if ext not in (".xlsx", ".xlsm"):
        raise Problem("Choose an Excel workbook (.xlsx) or a CSV file. An older .xls has to be saved as .xlsx first.")
    from openpyxl import load_workbook
    try:
        with open(path, "rb") as f:   # ours to close: openpyxl keeps a damaged workbook open, and it stays locked on Windows
            wb = load_workbook(f, read_only=True, data_only=True)
            sheets = [[list(r) for r in ws.iter_rows(max_row=MAX_ROWS + 50, max_col=60, values_only=True)] for ws in wb.worksheets]
    except PermissionError:
        raise Problem("That file is open in another program. Close it there and try again.") from None
    except Exception:  # noqa: BLE001 - damaged, password-protected or not a workbook
        raise Problem("That workbook can't be read. If it has a password, remove it first.") from None
    return next((s for s in sheets if _header(s)), sheets[0] if sheets else [])


def _header(table: list[list]) -> tuple[int, dict[int, str]] | None:
    for n, row in enumerate(table[:20]):
        cols, used = {}, set()
        for i, v in enumerate(row):
            k = _HEAD.get(_cell(v).casefold().strip(" *:?."))
            if k and k not in used:
                cols[i] = k
                used.add(k)
        if "name" in used:
            return n, cols
    return None


def open_table(path: Path) -> list[list]:
    try:
        return _table(path)
    except PermissionError:
        raise Problem("That file is open in another program. Close it there and try again.") from None


def read_import(path: Path, existing: list[dict]) -> list[dict]:
    """The rows of a file that has a Name column (see read_rows)."""
    table = open_table(path)
    head = _header(table)
    if not head:
        raise Problem('No column called "Name" was found. Use the template, or name the column with the clients "Name".')
    return read_rows(table, *head, existing)


def columns_of(table: list[list]) -> dict:
    """{at, headings, columns: [{index, heading, use, example}]}: what each column of a list is taken for ("" for nothing).
    at: the row of the headings, -1 when there are none. Without a Name column the names are guessed, for the user to say."""
    head = _header(table)
    if head:
        at, cols = head
    else:
        at = next((n for n, r in enumerate(table[:20]) if sum(bool(_cell(v)) for v in r) >= 2), next((n for n, r in enumerate(table[:20]) if any(map(_cell, r))), -1))
        if at < 0:
            raise Problem("That file is empty.")
        first = [_cell(v) for v in table[at]]
        if any(re.search(r"\d{3}", v) for v in first):   # a number, a GSTIN, a date: this is a client already
            at -= 1
        cols = {} if at < 0 else {i: k for i, v in reversed(list(enumerate(first))) if (k := _HEAD.get(v.casefold().strip(" *:?.")))}
        named = [i for i, v in enumerate(first) if i not in cols and re.search(r"(?i)\b(?:name|party|client|assessee|firm|company|m/s)\b", v)] if at >= 0 else []
        below = table[at + 1:at + 40]

        def texts(i: int) -> int:
            return len({_cell(r[i]) for r in below if i < len(r) and re.search(r"[^\W\d_]{3}", _cell(r[i])) and not re.search(r"\d{4}|@", _cell(r[i]))})
        free = named or [i for i in range(max(map(len, below), default=0)) if i not in cols]
        if free:
            cols[max(free, key=lambda i: (texts(i), -i))] = "name"
    width = max((len(r) for r in table[max(at, 0):at + 60]), default=0)
    out = []
    for i in range(width):
        heading = _cell(table[at][i]) if at >= 0 and i < len(table[at]) else ""
        example = next((_cell(r[i]) for r in table[at + 1:at + 60] if i < len(r) and _cell(r[i])), "")
        if heading or example:
            out.append({"index": i, "heading": heading[:60], "use": cols.get(i, ""), "example": example[:60]})
    return {"at": at, "found": bool(head), "columns": out}


def column_choices() -> list[dict]:
    """What a column can be taken for, in the words of the template."""
    return [{"key": _HEAD[t.casefold()], "label": t} for t, _ in TEMPLATE]


def _numbers(got: dict, problems: list[str]) -> dict:
    """GSTINs and the PAN as far as they are right; what is not is named and left blank."""
    out = {}
    gst = [g.upper() for g in re.split(r"[,;/\s]+", _cell(got.get("gstin"))) if g]
    good = [g for g in gst if gstin_ok(g)]
    bad = [g for g in gst if g not in good]
    if bad:
        problems.append(f"GSTIN {bad[0][:20]} is not right: it has 15 characters, and one is wrong or missing. It is left blank.")
    pan = re.sub(r"\s", "", _cell(got.get("pan"))).upper()
    if pan and not PAN.fullmatch(pan):
        problems.append(f"PAN {pan[:20]} is not right: it has five letters, four digits and a letter. It is left blank.")
        pan = ""
    pans = {g[2:12] for g in good if PAN.fullmatch(g[2:12])}
    if len(pans | ({pan} if pan else set())) > 1:
        problems.append("The GSTIN and the PAN don't belong together. Both are left blank.")
        return out
    if good:
        out["gstin"] = good
    if pan:
        out["pan"] = pan
    return out


def read_rows(table: list[list], at: int, cols: dict[int, str], existing: list[dict]) -> list[dict]:
    """[{line, data, problems, duplicate, repeats, canAdd, needsType, typeFrom}] for each row. repeats: the line of this file
    that has the same client, 0 when it is in the app already. What can't be understood stays blank and is reported.
    typeFrom: "name" or "PAN" when the kind of client was read from there; needsType: only that is missing."""
    seen, out = {same_name(c["name"]): 0 for c in existing}, []   # name -> line it is on; 0: already in the app
    for line, row in enumerate(table[at + 1:], at + 2):
        got = {k: row[i] for i, k in cols.items() if i < len(row) and _cell(row[i])}
        if not got:
            continue
        if len(out) == MAX_ROWS:
            raise Problem(f"That file has more than {MAX_ROWS:,} clients. Split it into smaller files.")
        data, problems = {"facts": {}}, []
        if "gst" in got and "gstin" not in got and GSTIN.fullmatch(re.sub(r"\s", "", _cell(got["gst"])).upper()):
            got["gstin"] = got.pop("gst")   # a column headed GST that holds the numbers
        data.update(_numbers(got, problems))
        for k, v in got.items():
            s = _cell(v)
            if k in ("gstin", "pan"):
                continue
            if k == "type":
                data["type"] = _type(s) or ""
                if not data["type"]:
                    problems.append(f'Type "{s[:40]}" was not understood. Use Private, Public, Listed, OPC, LLP, Partnership, Proprietor, Trust or Other.')
            elif k == "incorporated":
                try:
                    data[k] = _any_date(v).isoformat()
                    clean({"name": "x", "type": "other", k: data[k]})
                except ValueError:
                    data.pop(k, None)
                    problems.append(f'Incorporation date "{s[:40]}" was not understood. It is left blank.')
            elif k == "gst_scheme":
                t = s.casefold()
                data[k] = "qrmp" if "qrmp" in t or "quarter" in t else "monthly" if "month" in t else ""
                if not data[k]:
                    problems.append(f'GST returns "{s[:40]}" was not understood. It is left blank.')
            elif k in FACT_KEYS:
                try:
                    data["facts"][k] = _yes_no(s)
                except ValueError:
                    problems.append(f'{QUESTIONS[k]} "{s[:40]}" is neither yes nor no. It is left blank.')
            else:
                data[k] = str(v).strip() if k in ("notes", "address") else s
        read_from = ""
        if not data.get("type") and data.get("name"):
            pan = data.get("pan") or next((g[2:12] for g in data.get("gstin") or ()), "")
            data["type"], read_from = type_from(data["name"], pan)
        if data.get("cin"):
            try:
                clean({"name": "x", "type": data.get("type") or "other", "cin": data["cin"]})
            except Problem as e:
                problems.append(f"{e} It is left blank.")
                data["cin"] = ""
        asks = bool(data.get("name")) and not data.get("type")
        try:
            data = clean(data)
            ok = True
        except Problem as e:
            ok = False
            if data.get("name") and not data.get("type"):
                if not any(p.startswith("Type ") for p in problems):
                    problems.insert(0, "No type given. Add one in the file, or add this client by hand.")
            else:
                problems.insert(0, str(e))
        key = same_name(data.get("name", ""))
        duplicate = bool(key) and key in seen
        out.append({"line": line, "data": data, "problems": problems, "duplicate": duplicate, "repeats": seen.get(key, 0), "canAdd": ok and not duplicate,
                    "needsType": asks and not duplicate and _only_type(data), "typeFrom": read_from})
        if ok:   # a row that can't be added doesn't stand in the way of a later one that can
            seen.setdefault(key, line)
    if not out:
        raise Problem("There are no clients under the headings in that file.")
    return out


def _only_type(data: dict) -> bool:
    try:
        clean({**data, "type": "other"})
        return True
    except Problem:
        return False


def write_template(path: Path):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook()
    ws, tips = wb.active, wb.create_sheet("How to fill this in")
    ws.title = "Clients"
    head, bold = PatternFill("solid", fgColor="16223F"), Font(bold=True, color="FFFFFF")
    lists = {"Type": "Private,Public,Listed,OPC,LLP,Partnership,Proprietor,Trust,Other", "GST returns": "Monthly,Quarterly (QRMP)"}
    for n, (title, how) in enumerate(TEMPLATE, 1):
        c, col = ws.cell(1, n, title), get_column_letter(n)
        c.fill, c.font, c.alignment = head, bold, Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[col].width = 34 if title == "Name" else 24 if title in ("CIN / LLPIN", "Industry", "Watch terms", "Notes", "GSTIN", "Address") else 15
        choices = lists.get(title) or ("Yes,No" if how.startswith("Yes or No") else "")
        if choices:
            dv = DataValidation(type="list", formula1=f'"{choices}"', allow_blank=True)
            ws.add_data_validation(dv)
            dv.add(f"{col}2:{col}{MAX_ROWS}")
        if title == "Incorporation date":
            for r in range(2, 500):
                ws.cell(r, n).number_format = "DD-MM-YYYY"
        tips.cell(n + 1, 1, title).font = Font(bold=True)
        tips.cell(n + 1, 2, how)
    ws.row_dimensions[1].height = 32
    ws.freeze_panes = "B2"
    tips["A1"], tips["B1"] = "Column", "What goes in it"
    for c in tips[1]:
        c.fill, c.font = head, bold
    tips.column_dimensions["A"].width, tips.column_dimensions["B"].width = 28, 90
    wb.save(path)


# ---------------------------------------------------------------- updates

MATCH_DAYS = 90
_STOP = set("""services service company companies limited private public business general trading trader traders manufacturing
manufacturer manufacturers industry industries products product solutions other others group india indian consulting consultancy
international enterprises enterprise management national central financial finance limited retail wholesale layer base upper middle
related activities work works supply supplies dealer dealers sector firm office export exports exporter exporters import imports importer
importers unit units part parts component components payment payments credit capital market markets investment investments technology
technologies digital online developer developers development holding holdings equipment material materials goods processing based
various with from their this that income return returns audit notice order rules board""".split())
_SUFFIX = re.compile(r"\b(?:private|pvt|limited|ltd|llp|opc|company|co|and|india|p)\b", re.I)
_RX = {k: re.compile(v, re.I) for k, v in {
    "nbfc": r"\bNBFCs?\b|non[- ]banking financ", "regulated": r"\ball regulated entities\b|\bknow your customer\b|\bKYC\b",
    "qrmp": r"\bQRMP\b|quarterly return.{0,20}monthly payment", "tds": r"\b(?:TDS|TCS|24Q|26Q|27Q|27EQ)\b|tax (?:deduct|collect)\w+ at source|deduction of tax",
    "audit": r"\btax audit\b|\b3C[ABD]\b|\b44AB\b", "return": r"\bITR\b|return of income|income[- ]tax returns?\b|advance tax",
    "llp": r"\bLLPs?\b|limited liability partnership", "company": r"\bcompan(?:y|ies)\b", "small": r"\bsmall compan",
    "pf": r"\bE?PFO?\b|provident fund|higher pension", "esi": r"\bESIC?\b|state insurance", "deposit": r"\bDPT-?3\b|acceptance of deposits",
    "msme": r"\bMSME-?1\b|\bMSMED\b|micro (?:and|&) small enterprises?.{0,40}(?:payment|dues)|delayed payments?",
    "listed": r"\blisted (?:entit|compan)|\bLODR\b|listing obligations|related party|\bBRSR\b|insider trading|\bSAST\b|takeover",
    "one_person": r"\bone person compan|\bOPCs?\b"}.items()}


def name_term(name: str) -> str:
    """The client's name as it may be written in a title, without Pvt Ltd; "" if that leaves too little to go by."""
    core = squash(_SUFFIX.sub(" ", re.sub(r"[.,()]", " ", re.sub(r"^\s*m/s\.?\s", "", name, flags=re.I))))
    return core if len(core.split()) >= 2 and len(core) >= 7 else ""


_FORM_OF_FIRM = re.compile(r"\b(?:private|pvt|public|limited|ltd|llp|opc)\b|\(p\)", re.I)
_ACRONYMS = {"tcs", "tds", "gst", "pan", "tan", "itr", "nbfc", "msme", "llp", "sebi", "rbi", "mca", "esi", "epf", "pf", "kyc", "ipo", "ca", "cs"}


@functools.lru_cache(maxsize=4096)   # each title is held against every client's name
def _plain_letters(s: str) -> str:
    """"L&T", "L & T" and "L and T" are one name, and so are "Muller" and "Müller"."""
    return squash(re.sub("[\u0300-\u036f]", "", unicodedata.normalize("NFKD", s)).replace("&", " and "))


@functools.lru_cache(maxsize=MAX_ROWS)
def _core_name(name: str) -> tuple[str, list[str], re.Pattern | None]:
    """(a name without Pvt Ltd, its words, what finds it in a title)"""
    core = squash(_FORM_OF_FIRM.sub(" ", re.sub(r"^\s*m/s\.?\s", "", _plain_letters(name), flags=re.I))).strip(" .,-")
    words = re.findall(r"\w+", core.casefold())
    return core, words, watch.pattern(core) if words else None


def names_client(name: str, title: str) -> bool:
    """Whether a title names this client. Used to keep one client's name out of another's papers, so a short name counts
    too: "Infosys", "TCS Ltd". One that is also an everyday word or a tax term counts only with Ltd or the like behind it."""
    title, (core, words, rx) = _plain_letters(title), _core_name(name)
    if not words:
        return False
    found = rx.finditer(title)
    if len(words) > 1:
        return next(found, None) is not None
    common = words[0] in _ACRONYMS or words[0] in _STOP or len(words[0]) < 3 or words[0].isdigit()

    def as_name(m: re.Match) -> bool:
        if re.match(r"[\s.,(]*(?:p\)|(?:private|pvt|limited|ltd|llp|opc)\b)", title[m.end():], re.I):
            return True   # whatever its case: "3M Ltd", "eMudhra Limited"
        plain = m[0].islower() and m[0] != core and not re.search(r"\d", m[0])   # "reliance on experts" is not Reliance
        return not common and not plain
    return any(map(as_name, found))


def _industry_terms(industry: str) -> list[tuple[str, list[re.Pattern]]]:
    """What is looked for in a title: for each part of "Textiles, auto parts", the words that say something."""
    out = {}
    for part in re.split(r"[,;/&|]|\band\b", industry.casefold()):
        words = [w for w in dict.fromkeys(re.findall(r"[a-z]{4,}", part)) if w not in _STOP]
        if words:
            out[" ".join(words)] = [re.compile(rf"\b{re.escape(w[:-1] if w.endswith('s') else w)}(?:s|es)?\b", re.I) for w in words]
    return list(out.items())


def flags(rows: list[dict]) -> list[tuple[dict, set[str], dict[str, bool]]]:
    """The entries that can concern a client, with their topics and what their titles speak of. The same for everyone."""
    noise = set(NOISE_TAGS)
    return [(r, tags, {k: bool(v.search(r["title"] or "")) for k, v in _RX.items()}) for r in rows if not (tags := set(r["tags"])) & noise]


# the forms every client of a kind files, as a title names them: (form, words, kinds of client)
_ROC_FORMS = tuple((f, re.compile(rx, re.I), kinds) for f, rx, kinds in (
    ("AOC-4", r"\bAOC[\s-]?4\b", COMPANIES), ("MGT-7", r"\bMGT[\s-]?7(?!\s?A)\b", ("private", "public", "listed")), ("MGT-7A", r"\bMGT[\s-]?7\s?A\b", ("opc",)),
    ("ADT-1", r"\bADT[\s-]?1\b", COMPANIES), ("LLP Form 8", r"\bLLP[\s-]+Form[\s-]*(?:No\.?\s*)?8\b|\bForm[\s-]*(?:No\.?\s*)?8\b(?=.{0,40}\bLLP)", ("llp",)),
    ("LLP Form 11", r"\bLLP[\s-]+Form[\s-]*(?:No\.?\s*)?11\b|\bForm[\s-]*(?:No\.?\s*)?11\b(?=.{0,40}\bLLP)", ("llp",))))


def _reasons(r: dict, tags: set[str], rx: dict[str, bool], c: dict, facts: set[str]) -> list[str]:
    """Why an entry may concern a client, going by its topic and title. facts: those answered yes; others give no reason."""
    t, out, yes = c["type"], [], facts.__contains__
    if t == "listed" and "SEBI / Listing" in tags and rx["listed"]:
        out.append("Listed company")
    if yes("nbfc") and (rx["nbfc"] or r["regulator"] == "RBI" and rx["regulated"]):
        out.append("NBFC")
    if yes("gst") and "GST" in tags and (not rx["qrmp"] or c.get("gst_scheme") == "qrmp"):
        out.append("Files GST returns quarterly (QRMP)" if rx["qrmp"] else "Registered for GST")
    if "Income Tax / TDS" in tags:
        if yes("tds") and rx["tds"]:
            out.append("Deducts TDS")
        if yes("tax_audit") and rx["audit"]:
            out.append("Needs a tax audit")
        if rx["return"] and t:
            out.append("Files income tax returns")
    if "Companies Act / LLP" in tags:
        if t == "llp" and rx["llp"]:
            out.append("LLP")
        elif yes("small_company") and rx["small"]:
            out.append("Small company")
        elif t == "opc" and rx["one_person"]:
            out.append("One person company")
        elif t in COMPANIES and r["regulator"] == "MCA" and rx["company"] and not (rx["small"] or rx["one_person"] or rx["llp"]):
            out.append(TYPES[t])
        elif r["regulator"] == "MCA":   # "Extension of time for filing AOC-4 and MGT-7" names no company
            files = [f for f, rx_, kinds in _ROC_FORMS if (t in kinds or f == "MGT-7A" and yes("small_company")) and rx_.search(r["title"] or "")]
            if files:
                out.append(f"Files {' and '.join(files[:2])}")
        if yes("has_deposits_or_loans") and rx["deposit"]:
            out.append("Has deposits or loans outstanding")
    if yes("has_msme_dues") and rx["msme"]:
        out.append("Owes micro or small enterprises for over 45 days")
    if yes("pf") and (r["regulator"] == "EPFO" or "Labour & Payroll" in tags and rx["pf"]):
        out.append("Registered for PF")
    if yes("esi") and (r["regulator"] == "ESIC" or "Labour & Payroll" in tags and rx["esi"]):
        out.append("Registered for ESI")
    return out


class Matches:
    """{client id: {row uid: why}}, worked out again only for the clients whose profile changed."""

    def __init__(self):
        self._lock = threading.Lock()
        self.clear()

    def clear(self):
        self._key, self._flags, self._done = None, [], {}

    def get(self, key, rows: list[dict], clients: list[dict], db: Path) -> dict[int, dict[str, str]]:
        with self._lock:
            if key != self._key:
                self._key, self._flags, self._done = key, flags(rows), {}
            says = {c["id"]: json.dumps([c.get(k) for k in ("name", "type", "facts", "gst_scheme", "industry", "watch")], sort_keys=True) for c in clients}
            todo = [c for c in clients if self._done.get(c["id"], ("",))[0] != says[c["id"]]]
            if todo:
                for cid, got in match_updates(rows, todo, db, self._flags).items():
                    self._done[cid] = (says[cid], got)
            return {c["id"]: self._done[c["id"]][1] for c in clients}


def match_updates(rows: list[dict], clients: list[dict], db: Path, flagged: list | None = None) -> dict[int, dict[str, str]]:
    """{client id: {row uid: why}} for the register's rows. Watch terms are also looked up in saved PDFs."""
    flagged = flags(rows) if flagged is None else flagged
    same: dict[str, list[tuple[str, list[str]]]] = {}   # clients that answered alike match alike
    terms: dict[str, str] = {}
    mine: dict[int, list[tuple[str, str]]] = {}   # client -> [(term, reason)]
    for c in clients:
        named = name_term(c["name"])
        mine[c["id"]] = [(terms.setdefault(t.casefold(), t), why) for t, why in
                         [*((t, f'Mentions "{t}"') for t in c.get("watch") or ()), *([(named, "Names this client")] if named else [])]]
    hits: dict[str, set[str]] = {}
    for uid, found in watch.match_rows(rows, list(terms.values()), db).items():
        for t in found:
            hits.setdefault(t, set()).add(uid)
    out, trades = {}, {}   # trades: industry words -> uids of the entries that mention them
    for c in clients:
        got: dict[str, list[str]] = {}
        for t, why in mine[c["id"]]:
            for uid in hits.get(t, ()):
                got.setdefault(uid, []).append(why)
        alike = json.dumps([c["type"], c["facts"], c.get("gst_scheme")], sort_keys=True)
        if alike not in same:
            facts = {k for k in FACT_KEYS if fact(c, k) is True}
            same[alike] = [(r["uid"], why) for r, tags, rx in flagged if (why := _reasons(r, tags, rx, c, facts))]
        for uid, why in same[alike]:
            got.setdefault(uid, []).extend(why)
        for what, words in _industry_terms(c.get("industry") or ""):
            if what not in trades:
                trades[what] = [r["uid"] for r, _, _ in flagged if all(p.search(r["title"] or "") for p in words)]
            for uid in trades[what]:
                got.setdefault(uid, []).append(f"Industry: {what}")
        out[c["id"]] = {u: ", ".join(dict.fromkeys(w)) for u, w in got.items()}
    return out


def recent(r: dict, days: int = MATCH_DAYS) -> bool:
    d = r["date"] or (r["first_seen"].date() if r["first_seen"] else None)
    return bool(d and d >= date.today() - timedelta(days=days))
