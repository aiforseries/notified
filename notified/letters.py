"""Letters: the reply to a notice and the request for papers. Data in, a list of blocks out, then Word, PDF or plain text.

Nothing here argues or admits: the answers are the user's own words, and what nobody has filled in stands in the letter as
"[Label]".

build(kind, ctx, state) needs in ctx (what is missing counts as blank):
  "job"     the job, as in jobs.data or the FULL shape: title, ref, dated, period, to, points, figures, due, handler, area
  "client"  clients.from_row(): name, type, address, gstin (list), pan
  "firm"    {"name", "address", "logo"}
  "kind"    the notice kind from notices.json
  "papers"  rows of job_papers or the FULL shape; left out: job["papers"]
  "sums"    jobs.figures(); left out: job["sums"]
  "due"     the reply date, ISO; left out: job["due"]
  "gstin"   the notice's own GSTIN, for a client with several; may be left out
  "today"   date, default today
  "asked_on" the day the client was first asked for the papers still missing, ISO; may be left out
  "asked_all" False when the list has papers that the client was not asked for yet
state is what job_letters.data holds. In state["fields"], "" is a field the user emptied and None is the automatic value."""
from __future__ import annotations

import base64
import io
import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from .clients import Problem, squash
from .digest import INK, INK2, INK3, RULE_STRONG, _Doc, long_date

KINDS = ("reply", "request", "time")
_CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f\ud800-\udfff\ufffe\uffff]")   # not allowed in a Word file
_HOLE = re.compile(r"\{(\w+)\}")


# ---------------------------------------------------------------- values as they are printed

def money(v) -> str:
    """₹1,84,000 the Indian way; paise only when there are any."""
    d = _number(v)
    if d is None:
        return squash(v)
    d = d.quantize(Decimal("0.01"), ROUND_HALF_UP)
    whole, _, paise = f"{abs(d):.2f}".partition(".")
    if len(whole) > 3:
        whole = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", whole[:-3]) + "," + whole[-3:]
    return ("-" if d < 0 else "") + "₹" + whole + (f".{paise}" if paise != "00" else "")


def _number(v) -> Decimal | None:
    if v is None or isinstance(v, bool):
        return None
    try:
        d = Decimal(re.sub(r"(?i)rs\.?|inr|[₹,\s]", "", str(v)))
        return d if d.is_finite() and abs(d) < 10 ** 15 else None
    except InvalidOperation:
        return None


def _day(v) -> date | None:
    try:
        return date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None


def _show(kind: str, v) -> str:
    if kind == "date":
        d = _day(v)
        return long_date(d) if d else squash(v)
    return money(v) if kind == "money" else _clean(v)


def _clean(v) -> str:
    s = _CONTROL.sub("", str("" if v is None else v).replace("\r\n", "\n").replace("\r", "\n")).replace("\t", " ")
    return "\n".join(line.rstrip() for line in s.split("\n")).strip()


# ---------------------------------------------------------------- the model

class _Letter:
    """Collects the blocks, fields and parts of one letter while it is put together."""

    def __init__(self, state: dict | None):
        s = state or {}
        self.typed, self.on, self.edits = s.get("fields") or {}, s.get("parts") or {}, s.get("edits") or {}
        self.fields: dict[str, dict] = {}
        self.parts: list[dict] = []
        self.blocks: list[dict] = []
        self.labels: dict[str, str] = {}   # of what is missing but is no field of the letter: an answer, the papers

    def field(self, key: str, label: str, kind: str = "text", auto="", need: bool = True):
        auto = "" if auto is None else auto
        v = self.typed.get(key)
        v = auto if v is None else v
        f = {"key": key, "label": label, "type": kind, "value": v, "auto": auto, "missing": need and not _show(kind, v)}
        if kind == "money" and auto != "":   # typed over the working: the figures step no longer moves it
            f["differs"] = _number(v) != _number(auto)
        self.fields[key] = f

    def has(self, key: str) -> bool:
        f = self.fields.get(key)
        return bool(f and _show(f["type"], f["value"]))

    def seg(self, key: str) -> dict:
        f = self.fields[key]
        shown = _show(f["type"], f["value"])
        return {"f": key, "t": shown} if shown else {"f": key, "t": f["label"], "missing": True}

    def part(self, key: str, label: str, default: bool) -> bool:
        on = self.on.get(key)
        on = default if on is None else bool(on)
        self.parts.append({"key": key, "label": label, "on": on})
        return on

    def fill(self, text: str) -> list[dict]:
        """"notice {ref} dated {dated}" as segments."""
        out, at = [], 0
        for m in _HOLE.finditer(text):
            if m[1] in self.fields:
                out += [{"t": text[at:m.start()]}, self.seg(m[1])]
                at = m.end()
        return [s for s in (*out, {"t": text[at:]}) if s["t"]]

    def add(self, id_: str, type_: str, content, optional: str | None = None, **more):
        auto = self.fill(content) if isinstance(content, str) else content
        base, edit = _plain(auto), self.edits.get(id_)
        text = None if not edit else _clean(edit.get("text"))
        gone = text == ""
        # the date moves by itself every day, which is no reason to doubt an edited one
        stale = text is not None and not gone and id_ != "date" and _clean(edit.get("base")) != _clean(base)
        self.blocks.append({"id": id_, "type": type_, "auto": auto, "text": text, "stale": stale, "removed": gone, "optional": optional, **more})

    def model(self, kind: str, subject: str, head: dict) -> dict:
        missing = [f["key"] for f in self.fields.values() if f["missing"] and f["key"] in ("name", "address")]
        for b in self.blocks:
            for s in b["auto"]:
                # an edited paragraph may still carry the "[Label]" it was made with
                if s.get("missing") and not b["removed"] and (b["text"] is None or f"[{s['t']}]" in b["text"]):
                    missing.append(s["f"])
        missing = list(dict.fromkeys(missing))
        for f in self.fields.values():
            f["missing"] = f["key"] in missing
        return {"kind": kind, "subject": subject, "blocks": self.blocks, "fields": list(self.fields.values()), "parts": self.parts,
                "missing": missing, "head": head}


def _plain(segments: list[dict]) -> str:
    return "".join(f"[{s['t']}]" if s.get("missing") else s["t"] for s in segments)


def text_of(block: dict) -> str:
    """What a block says: the user's words if they changed it. "" for one they took out."""
    return "" if block["removed"] else _clean(block["text"] if block["text"] is not None else _plain(block["auto"]))


def build(kind: str, ctx: dict, state: dict | None) -> dict:
    if kind not in KINDS:
        raise Problem("That kind of letter isn't in the app.")
    job = ctx.get("job") or {}
    ctx = {**ctx, "job": job, "client": ctx.get("client") or {}, "firm": ctx.get("firm") or {}, "kind": ctx.get("kind") or {},
           "papers": (job.get("papers") if ctx.get("papers") is None else ctx["papers"]) or [],
           "sums": (job.get("sums") if ctx.get("sums") is None else ctx["sums"]) or {},
           "due": ctx.get("due") or job.get("due") or "", "today": ctx.get("today") or date.today()}
    return {"reply": _reply, "request": _request, "time": _more_time}[kind](ctx, _Letter(state))


def _area(ctx: dict) -> str:
    return ctx["kind"].get("area") or ctx["job"].get("area") or ""


def _identity(ctx: dict, L: _Letter) -> list[str]:
    """The number the office knows the client by. A client with several GSTINs: only the notice says which one."""
    c, area = ctx["client"], _area(ctx)
    several = [c["gstin"]] if isinstance(c.get("gstin"), str) else list(c.get("gstin") or [])
    several = [g for g in several if g]
    gstin = ctx.get("gstin") or ctx["job"].get("gstin") or (several[0] if len(several) == 1 else "")
    if area == "GST":
        L.field("gstin", "GSTIN", auto=gstin)
        return ["gstin"]
    if area == "TDS":
        L.field("tan", "TAN", auto=c.get("tan") or ctx["job"].get("tan") or "")
        L.field("pan", "PAN", auto=c.get("pan") or "", need=False)
        return ["tan", "pan"] if L.has("pan") else ["tan"]
    if area == "Income tax":
        L.field("pan", "PAN", auto=c.get("pan") or "")
        return ["pan"]
    L.field("gstin", "GSTIN", auto=gstin, need=False)
    L.field("pan", "PAN", auto=c.get("pan") or "", need=False)
    return [k for k in ("gstin", "pan") if L.has(k)]


def _notice(ctx: dict, L: _Letter) -> str:
    """"notice {ref} dated {dated}, {period}": only a period may be left out, not every notice has one."""
    job = ctx["job"]
    L.field("ref", "Notice reference", auto=job.get("ref"))
    L.field("dated", "Notice dated", "date", job.get("dated"))
    L.field("period", "Period", auto=job.get("period"), need=False)
    return "notice {ref} dated {dated}" + (" for {period}" if L.has("period") else "")


def _awaited(ctx: dict) -> list[dict]:
    return [p for p in ctx["papers"] if p.get("state") == "want"]


def _head(L: _Letter, name: str, address: str, logo: bool = False) -> dict:
    if L.part("letterhead", "Print the name and address on top", True):
        return {"name": name, "address": address, "logo": logo}
    return {"name": "", "address": "", "logo": False}   # it goes on the sender's own letter paper


def _reply(ctx: dict, L: _Letter) -> dict:
    job, client, kind, today = ctx["job"], ctx["client"], ctx["kind"], ctx["today"]
    L.field("date", "Letter dated", "date", today.isoformat())
    L.field("to", "Addressed to", "long", job.get("to"))
    notice, ids = _notice(ctx, L), _identity(ctx, L)
    money_keys = _money_fields(ctx, L)

    L.add("date", "right", "{date}")
    L.add("to", "p", "To\n{to}")
    L.add("subject", "h", f"Subject: Reply to {notice}")
    if ids:
        L.add("ids", "p", "\n".join(f"{L.fields[k]['label']}: {{{k}}}" for k in ids))
    L.add("salute", "p", "Respected Sir or Madam,")
    L.add("opening", "p", _sentence(kind.get("opening")) or "We refer to the notice mentioned above. Our reply is given below.")

    points = [p for p in job.get("points") or [] if _clean(p.get("ask")) or _clean(p.get("answer"))]
    for n, p in enumerate(points, 1):
        no, id_ = f"{n}. " if len(points) > 1 else "", p.get("id", n)
        ask = _clean(p.get("ask")) or f"Point {n}"
        own = _number(p.get("amount"))   # not twice, when the notice's own words have it
        amount = f" ({money(own)})" if own and own not in [_number(x) for x in re.findall(r"\d[\d,]*(?:\.\d+)?", ask)] else ""
        L.add(f"ask:{id_}", "h", [{"t": no + ask + amount}])
        said, key = _clean(p.get("answer")), f"answer:{id_}"
        L.add(f"answer:{id_}", "p", [{"f": key, "t": said} if said else
                                     {"f": key, "t": f"Answer to point {n}" if no else "Your answer", "missing": True}])
    if not points:
        L.add("answer:", "p", [{"f": "answer:", "t": "Your answer", "missing": True}])

    if money_keys and L.part("figures", "Show how the difference is made up" if "shown" in money_keys else "Show the figures", True):
        _figures(ctx, L, money_keys)

    heard = ctx["kind"].get("event") == "gst_notice" or ctx["kind"].get("id") in ("it_143_2", "it_148", "it_penalty")
    if L.part("hear", "Ask to be heard before any order", heard):
        L.add("hear", "p", "If any point remains open, we request an opportunity to be heard before any order is passed.", "hear")
    if L.part("time", "Ask for more time", False):
        L.field("more_time", "More time until", "date")
        why = "We are still collecting some of the records." if _awaited(ctx) else "We need more time to complete this reply."
        L.add("time", "p", why + " We request time until {more_time}" + (" to complete this reply." if _awaited(ctx) else "."), "time")
    L.add("closing", "p", _sentence(kind.get("closing")) or "We request you to take this reply on record and consider it.")

    L.field("signatory", "Signed by", auto=client.get("contact"))
    L.field("position", "Position", auto=client.get("position") or ("Proprietor" if client.get("type") == "proprietor" else ""))
    L.field("name", "Client", auto=client.get("name"))
    L.add("sign", "sign", "Yours faithfully,\nFor {name}\n\n\n{signatory}\n{position}")

    # marked for the reply and really here: the pack holds the same files in the same order
    sent = [p for p in ctx["papers"] if p.get("enclose") and p.get("state") == "in"]
    if sent and L.part("enclosures", "List the enclosed papers", True):
        L.add("enclosed", "h", "Enclosed", "enclosures")
        for n, p in enumerate(sent, 1):
            L.add(f"enc:{p.get('id', n)}", "li", [{"t": _paper_name(p)}], "enclosures", n=n)

    # last, so that the fields are listed in the order in which a person fills them
    if L.on.get("letterhead", True) is not False:
        L.field("address", "Client's address", "long", client.get("address"))
    subject = _plain(L.fill(f"Reply to {notice}"))
    return L.model("reply", subject, _head(L, _plain([L.seg("name")]), _plain([L.seg("address")]) if "address" in L.fields else ""))


def _sentence(v) -> str:
    """What notices.json holds for the opening or the close: a text, or several of which the first is used."""
    if isinstance(v, list):
        v = v[0] if v else ""
    return _clean(v.get("text") if isinstance(v, dict) else v)


def _paper_name(p: dict) -> str:
    return squash(_CONTROL.sub("", str(p.get("name") or ""))) or "Paper"


def _money_fields(ctx: dict, L: _Letter) -> set[str]:
    """The figures the letter can use. None at all when the notice is not about money."""
    f, s = ctx["job"].get("figures") or {}, ctx["sums"]
    if ctx["kind"].get("figures") == "none" or not s:
        return set()
    both = _number(f.get("shown")) is not None and _number(f.get("paid")) is not None
    values = {"shown": ("Amount shown", f.get("shown") if both else None), "paid": ("Amount paid", f.get("paid") if both else None),
              "difference": ("Difference" if both else "Amount in the notice", s.get("difference")), "left": ("Amount left", s.get("left")),
              "interest": ("Interest, estimated", (s.get("interest") or {}).get("amount"))}
    if (_number(values["difference"][1]) or 0) <= 0:   # nothing to pay, or the amounts are the wrong way round
        return set()
    got = set()
    for k, (label, v) in values.items():
        if _number(v) is not None:
            L.field(k, label, "money", v)
            got.add(k)
    L.field("pay_on", "Payment date", "date", f.get("pay_on"), need=False)
    return got


def _figures(ctx: dict, L: _Letter, keys: set[str]):
    f, today = ctx["job"].get("figures") or {}, ctx["today"]
    L.add("figures", "h", "Figures", "figures")
    L.add("difference", "p", "The notice points out a difference of {difference}, between {shown} and {paid}." if "shown" in keys
          else "The amount in the notice is {difference}.", "figures")
    explained = [x for x in f.get("explained") or [] if _number(x.get("amount"))]
    if explained:
        L.add("explained", "p", "Of this amount, we explain the following:", "figures")
        for n, x in enumerate(explained, 1):
            L.add(f"part:{x.get('id', n)}", "li", [{"t": f"{_clean(x.get('label')) or 'Explained'}: {money(x['amount'])}"}], "figures")
        if "left" in keys:
            left = _number(L.fields["left"]["value"])
            # an officer can read it as agreeing to that amount: it stands there only when the user says so, or edited it before
            if (left is None or left >= 0) and L.part("say_left", "Say what amount is left", "left" in L.edits):
                L.add("left", "p", "Nothing is left after this." if left == 0 else "This leaves {left}.", "figures")
    # paying is accepting, so only the user can say so: a payment date may have been entered just to see the interest
    if "left" in keys and (_number(L.fields["left"]["value"]) or 0) > 0:
        if L.part("pay", "Accept what is left and say when it is paid", False):
            L.fields["pay_on"]["missing"] = not L.has("pay_on")
            on = _day(L.fields["pay_on"]["value"])
            day = "is being paid today, on" if on == today else "was paid on" if on and on < today else "will be paid on"
            interest = ", with interest of {interest}" if "interest" in keys and f.get("use_interest", True) else ""
            L.add("pay", "p", "We accept {left}. It " + day + " {pay_on}" + interest + ".", "pay")


def _request(ctx: dict, L: _Letter) -> dict:
    job, client, firm, today = ctx["job"], ctx["client"], ctx["firm"], ctx["today"]
    due = _day(ctx["due"])
    # a week, or less when the reply is due sooner; tomorrow at the earliest
    by = max(min(today + timedelta(7), due - timedelta(3)) if due else today + timedelta(7), today + timedelta(1))
    L.field("by", "Please send by", "date", by.isoformat())
    L.field("contact", "Dear", auto=client.get("contact") or "Sir or Madam")
    L.field("date", "Letter dated", "date", today.isoformat())
    notice = _notice(ctx, L)
    L.field("due", "Reply due on", "date", ctx["due"], need=False)
    L.field("name", "Client", auto=client.get("name"))

    L.add("date", "right", "{date}")
    address = _clean(client.get("address"))
    L.add("to", "p", [{"t": "To\n"}, L.seg("name"), *([{"t": "\n" + address}] if address else [])])
    about = _clean(job.get("title")) or _clean(ctx["kind"].get("name")) or "reply to a notice"
    L.add("subject", "h", [{"t": f"Papers needed: {about}"}])
    L.add("salute", "p", "Dear {contact},")
    first = _day(ctx.get("asked_on"))
    if first and first < today and L.part("reminder", "Say when you first asked", True):
        L.field("asked_on", "First asked on", "date", first.isoformat())
        L.add("opening", "p", f"On {{asked_on}} we asked you for papers for the reply to {notice}. "
              + ("These have not reached us yet. Please send them by {by}:" if ctx.get("asked_all", True) else "Please send us these papers by {by}:"))
    else:
        L.add("opening", "p", f"We are preparing the reply to {notice}. Please send us these papers by {{by}}:")
    want = [p for p in ctx["papers"] if p.get("state") == "want" and p.get("source") == "client"]
    for n, p in enumerate(want, 1):
        L.add(f"paper:{p.get('id', n)}", "li", [{"t": _paper_name(p)}], n=n)
    if not want:
        L.add("papers", "p", [{"f": "papers", "t": "Papers needed from the client", "missing": True}])
    if L.has("due"):
        gone = _day(L.fields["due"]["value"])
        L.add("due", "p", "The reply was due on {due}, so please send the papers as early as you can." if gone and gone < today
              else "The reply is due on {due}, and we need time to go through the papers before that.")
    if L.part("how", "Say how to send them", True):
        L.add("how", "p", "Scans or Excel files by email are fine. If a paper does not exist or does not apply, please tell us.", "how")
    L.field("signatory", "Signed by", auto=job.get("handler") or client.get("owner"))
    L.field("firm", "Firm", auto=firm.get("name"))
    L.add("sign", "sign", "Regards,\n\n\n{signatory}\n{firm}")
    head = _head(L, _plain([L.seg("firm")]), _clean(firm.get("address")), bool(firm.get("logo")))
    return L.model("request", f"Papers needed: {about}", head)


def _more_time(ctx: dict, L: _Letter) -> dict:
    """A request for time and nothing else: no word on what the notice says."""
    job, client, today = ctx["job"], ctx["client"], ctx["today"]
    L.field("date", "Letter dated", "date", today.isoformat())
    L.field("to", "Addressed to", "long", job.get("to"))
    notice, ids = _notice(ctx, L), _identity(ctx, L)
    L.field("due", "Reply due on", "date", ctx["due"])
    L.field("more_time", "More time until", "date")
    L.add("date", "right", "{date}")
    L.add("to", "p", "To\n{to}")
    L.add("subject", "h", f"Subject: Request for more time to reply to {notice}")
    if ids:
        L.add("ids", "p", "\n".join(f"{L.fields[k]['label']}: {{{k}}}" for k in ids))
    L.add("salute", "p", "Respected Sir or Madam,")
    gone = _day(L.fields["due"]["value"])
    L.add("opening", "p", f"We refer to the notice mentioned above. The reply {'was' if gone and gone < today else 'is'} due on {{due}}.")
    want = _awaited(ctx)
    L.add("why", "p", ("We are still collecting some of the records needed for a complete reply." if want else "We need more time to prepare a complete reply.")
          + " We request time until {more_time} to submit it.")
    if want and L.part("awaited", "List the papers still awaited", False):
        L.add("awaited", "p", "These records are still awaited:", "awaited")
        for n, p in enumerate(want, 1):
            L.add(f"paper:{p.get('id', n)}", "li", [{"t": _paper_name(p)}], "awaited", n=n)
    L.add("closing", "p", "We request you to grant this time.")
    L.field("signatory", "Signed by", auto=client.get("contact"))
    L.field("position", "Position", auto=client.get("position") or ("Proprietor" if client.get("type") == "proprietor" else ""))
    L.field("name", "Client", auto=client.get("name"))
    L.add("sign", "sign", "Yours faithfully,\nFor {name}\n\n\n{signatory}\n{position}")
    if L.on.get("letterhead", True) is not False:
        L.field("address", "Client's address", "long", client.get("address"))
    return L.model("time", _plain(L.fill(f"Request for more time to reply to {notice}")),
                   _head(L, _plain([L.seg("name")]), _plain([L.seg("address")]) if "address" in L.fields else ""))


# ---------------------------------------------------------------- plain text

def as_text(model: dict) -> str:
    """The letter as plain text. A request starts at "Dear", ready for an email: the subject is model["subject"]."""
    skip = {"date", "to", "subject"} if model["kind"] == "request" else set()
    out, before = [], ""
    for b in model["blocks"]:
        t = text_of(b)
        if not t or b["id"] in skip:
            continue
        if b["type"] == "li":
            t = (f"{b['n']}. " if b.get("n") else "- ") + t
        if b["type"] == "sign":
            t = re.sub(r"\n{3,}", "\n\n", t) if model["kind"] != "request" else re.sub(r"\n{2,}", "\n", t)
        out.append(("\n" if b["type"] == "li" and before == "li" else "\n\n" if out else "") + t)
        before = b["type"]
    return "".join(out) + "\n"


# ---------------------------------------------------------------- Word

def _logo(model: dict, firm: dict | None) -> bytes | None:
    if not model["head"].get("logo") or not (firm or {}).get("logo"):
        return None
    try:
        return base64.b64decode(firm["logo"].partition(",")[2], validate=True)
    except ValueError:
        return None   # a letter without its logo is better than no letter


def _write(path, save) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(path, "wb") as f:
            save(f)
    except PermissionError:
        raise Problem(f"{path.name} is open in another program. Close it there and try again.") from None
    return path


def write_docx(model: dict, path, *, firm: dict | None = None) -> Path:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = Mm(25)
    sec.top_margin, sec.bottom_margin = Mm(20), Mm(20)
    sec.footer_distance = Mm(10)
    info = doc.core_properties
    info.author, info.comments, info.title = model["head"]["name"], "", _clean(model["subject"])[:250]

    base = doc.styles["Normal"]
    base.font.name, base.font.size = "Cambria", Pt(11)
    fonts = base.element.get_or_add_rPr().get_or_add_rFonts()
    fonts.set(qn("w:cs"), "Nirmala UI")   # Word draws Hindi and the other Indian scripts with this one
    fonts.set(qn("w:eastAsia"), "Cambria")
    lang = OxmlElement("w:lang")
    lang.set(qn("w:val"), "en-IN")
    base.element.rPr.append(lang)
    base.paragraph_format.space_after, base.paragraph_format.line_spacing = Pt(8), 1.12

    def write(p, line: str, bold: bool = False):
        """The text of a line; a blank nobody has filled in stands out."""
        for bit in re.split(r"(\[[^\]\n]+\])", line):
            if bit:
                r = p.add_run(bit)
                r.bold = bold
                if bit[1:-1] in labels and bit[0] == "[":
                    r.font.highlight_color = WD_COLOR_INDEX.YELLOW

    def para(text: str, *, bold=False, align=None, after=None, before=None, keep=False, together=False):
        p = doc.add_paragraph()
        for n, line in enumerate(text.split("\n")):
            if n:
                p.add_run().add_break()
            write(p, line, bold)
        f = p.paragraph_format
        f.alignment, f.keep_with_next, f.keep_together, f.widow_control = align, keep, together, True
        if after is not None:
            f.space_after = Pt(after)
        if before is not None:
            f.space_before = Pt(before)
        return p

    def edge(p, side: str, colour: str, size: int):
        b, e = OxmlElement("w:pBdr"), OxmlElement(f"w:{side}")
        for k, v in (("val", "single"), ("sz", str(size)), ("space", "6"), ("color", colour)):
            e.set(qn(f"w:{k}"), v)
        b.append(e)
        p._p.get_or_add_pPr().insert_element_before(b, "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:spacing", "w:ind", "w:jc", "w:rPr")

    labels = _labels(model)
    head = model["head"]
    if head["name"]:
        raw = _logo(model, firm)
        if raw:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(4)
            try:
                from PIL import Image
                w, h = Image.open(io.BytesIO(raw)).size
                k = min(45 / w, 16 / h)
                pic = p.add_run().add_picture(io.BytesIO(raw), width=Mm(w * k))
                for side in "TBLR":
                    pic._inline.set(f"dist{side}", "0")
            except Exception:  # noqa: BLE001 - a damaged picture must not stop the letter
                p._p.getparent().remove(p._p)
        p = doc.add_paragraph()
        write(p, squash(head["name"]), True)
        for r in p.runs:
            r.font.size = Pt(15)
        p.paragraph_format.space_after = Pt(1)
        if head["address"]:
            p = para(head["address"], after=0)
            for r in p.runs:
                r.font.size, r.font.color.rgb = Pt(9.5), RGBColor(*INK2)
        edge(p, "bottom", "B9C1B6", 8)
        p.paragraph_format.space_after = Pt(16)
    else:
        doc.add_paragraph().paragraph_format.space_after = Pt(70)   # room for the sender's own letterhead

    shown = [(b, t) for b in model["blocks"] if (t := text_of(b))]
    for i, (b, t) in enumerate(shown):
        kind, nxt = b["type"], shown[i + 1][0]["type"] if i + 1 < len(shown) else ""
        if kind == "right":
            para(t, align=WD_ALIGN_PARAGRAPH.RIGHT, after=12)
        elif kind == "h":
            para(t, bold=True, keep=True, before=6, after=4)
        elif kind == "li":
            p = para((f"{b['n']}." if b.get("n") else "•") + "\t" + t, after=8 if nxt != "li" else 2)
            f = p.paragraph_format
            f.left_indent, f.first_line_indent = Mm(8), Mm(-8)
            f.tab_stops.add_tab_stop(Mm(8))
        elif kind == "sign":
            para(t, before=10, after=14, together=True)
        else:
            many = [x for x in re.split(r"\n\s*\n", t) if x.strip()]
            for n, x in enumerate(many):
                para(x, keep=nxt in ("li", "sign") and n == len(many) - 1, together=b["id"] in ("to", "ids"))

    foot = sec.footer.paragraphs[0]
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER

    def field(code: str):
        for kind, text in (("begin", ""), ("", code), ("separate", ""), ("t", "1"), ("end", "")):
            r = foot.add_run(text if kind == "t" else "")
            if kind == "":
                e = OxmlElement("w:instrText")
                e.set(qn("xml:space"), "preserve")
                e.text = code
                r._r.append(e)
            elif kind != "t":
                e = OxmlElement("w:fldChar")
                e.set(qn("w:fldCharType"), kind)
                r._r.append(e)
    foot.add_run("Page ")
    field(" PAGE ")
    foot.add_run(" of ")
    field(" NUMPAGES ")
    for r in foot.runs:
        r.font.size, r.font.color.rgb = Pt(8.5), RGBColor(*INK3)
    return _write(path, doc.save)


def _labels(model: dict) -> set[str]:
    return {s["t"] for b in model["blocks"] for s in b["auto"] if s.get("missing")} | {f["label"] for f in model["fields"] if f["missing"]}


# ---------------------------------------------------------------- PDF

class _Page(_Doc):
    """An A4 letter: no running head, only a page number."""

    def header(self):
        if self.page_no() > 1:
            self.set_y(22)

    def footer(self):
        self.set_xy(self.l_margin, self.h - 14)
        self.use("sans", 8, INK3)
        self.cell(self.epw, 4, f"Page {self.page_no()} of {self.total_pages}", align="C")


def write_pdf(model: dict, path, *, firm: dict | None = None) -> Path:
    pdf = _draw(model, firm, _draw(model, firm, 0).page_no())   # the first pass counts the pages
    return _write(path, lambda f: f.write(bytes(pdf.output())))


def _draw(model: dict, firm: dict | None, total: int) -> _Page:
    pdf = _Page("", total)
    pdf.set_margins(25, 20, 25)
    pdf.set_title(_clean(model["subject"])[:250])
    pdf.set_author(model["head"]["name"])
    pdf.set_creator("Notified")
    pdf.add_page()
    X, W, SIZE, LH = pdf.l_margin, pdf.epw, 11, 5.2

    def lines(t: str, w: float, size=SIZE, kind="serif", bold=False, lh=LH) -> list[str]:
        pdf.use(kind, size, bold=bold)
        out = []
        for line in t.split("\n"):
            line = pdf.safe(line)
            out += pdf.multi_cell(w, lh, line, dry_run=True, output="LINES", align="L") if line else [""]
        return out

    def text(t: str, *, x=X, w=W, bold=False, align="L", size=SIZE, kind="serif", colour=INK, lh=LH, keep: float = 0):
        """A paragraph; `keep` is the room to leave after it. Never one line alone at the foot of a page or on the next one."""
        got = lines(t, w, size, kind, bold, lh)
        for n, line in enumerate(got):
            left = len(got) - n
            need = lh * (2 if left == 2 or n == 0 and left > 1 else 1) + (keep if left <= 2 else 0)
            if pdf.get_y() + need > pdf.bottom:
                pdf.add_page()
                pdf.set_y(22)
            pdf.font_family = ""   # so that the font is written out again: after a line in Hindi fpdf2 thinks it still is
            pdf.use(kind, size, colour, bold)
            pdf.set_x(x)
            pdf.cell(w, lh, line, align=align, new_x="LMARGIN", new_y="NEXT")

    head = model["head"]
    if head["name"]:
        raw = _logo(model, firm)
        if raw:
            try:
                from PIL import Image
                w, h = Image.open(io.BytesIO(raw)).size
                k = min(45 / w, 16 / h)
                pdf.image(io.BytesIO(raw), x=X, y=pdf.get_y(), w=w * k, h=h * k)
                pdf.set_y(pdf.get_y() + h * k + 3)
            except Exception:  # noqa: BLE001 - a damaged picture must not stop the letter
                pass
        text(head["name"], bold=True, size=15, lh=7)
        if head["address"]:
            text(head["address"], size=9.5, kind="sans", colour=INK2, lh=4.6)
        pdf.hline(pdf.get_y() + 2.5, RULE_STRONG, 0.35)
        pdf.set_y(pdf.get_y() + 9)
    else:
        pdf.set_y(50)   # room for the sender's own letterhead

    shown = [(b, t) for b in model["blocks"] if (t := text_of(b))]
    for i, (b, t) in enumerate(shown):
        kind, nxt = b["type"], shown[i + 1][0]["type"] if i + 1 < len(shown) else ""
        if kind == "right":
            text(t, align="R")
            gap = 4.5
        elif kind == "h":
            if pdf.get_y() > 23:
                pdf.set_y(pdf.get_y() + 1.5)
            text(t, bold=True, keep=2 * LH + 1.5)
            gap = 1.5
        elif kind == "li":
            if pdf.get_y() + LH * min(2, len(lines(t, W - 8))) > pdf.bottom:
                pdf.add_page()
                pdf.set_y(22)
            y = pdf.get_y()
            pdf.use("serif", SIZE)
            pdf.cell(8, LH, f"{b['n']}." if b.get("n") else pdf.safe("•"))
            pdf.set_y(y)
            text(t, x=X + 8, w=W - 8)
            gap = 0.6 if nxt == "li" else 2.8
        elif kind == "sign":
            pdf.set_y(pdf.get_y() + 3)
            text(t, keep=0) if len(lines(t, W)) > 20 else _together(pdf, len(lines(t, W)) * LH, lambda t=t: text(t))
            gap = 5
        else:
            many = [x for x in re.split(r"\n\s*\n", t) if x.strip()]
            # a signature doesn't stand on a page of its own
            follow = LH if nxt == "li" else len(lines(shown[i + 1][1], W)) * LH + 7 if nxt == "sign" else 0
            for n, x in enumerate(many):
                text(x, keep=min(follow, 80) if n == len(many) - 1 else 0)
                if n < len(many) - 1:
                    pdf.set_y(pdf.get_y() + 2.8)
            gap = 2.8
        pdf.set_y(pdf.get_y() + gap)
    return pdf


def _together(pdf: _Page, h: float, draw):
    if pdf.get_y() + h > pdf.bottom:
        pdf.add_page()
        pdf.set_y(22)
    draw()
