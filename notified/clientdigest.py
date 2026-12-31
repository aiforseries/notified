"""Client digest: a short PDF for one client, under the firm's own name, with the updates that affect it and its next
filings. It never carries the team's notes, owners or stamps, nor another client's name."""
from __future__ import annotations

import base64
import binascii
import io
import re
from datetime import date
from pathlib import Path

from .clients import Problem, names_client, squash
from .digest import AMBER, INK, INK2, INK3, RULE, _Doc, _hex, _topic, long_date, period_text, reg_colour, short_date
from .filings import OPEN
from .palette import THEMES

MAX_LOGO = 600   # pixels, longest side
DEFAULT_MESSAGE = "Please find below the updates that affect you, and the dates coming up."   # as in panels.js
FOOT = "Compiled from official websites. Dates are a guide: confirm them on the official site before filing."


# ---------------------------------------------------------------- the firm's logo

def logo_uri(raw: bytes) -> str:
    """Any common picture as a small PNG data link. Problem if it isn't one."""
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(raw), formats=("PNG", "JPEG", "GIF", "BMP", "WEBP"))
        if im.width * im.height > 50_000_000:
            raise Problem("That picture is too large. Use one under 50 megapixels.")
        im = ImageOps.exif_transpose(im).convert("RGBA")
        im.thumbnail((MAX_LOGO, MAX_LOGO))
        buf = io.BytesIO()
        im.save(buf, "PNG", optimize=True)
    except Problem:
        raise
    except Exception:  # noqa: BLE001 - Pillow raises many kinds for a file that is no picture
        raise Problem("That file isn't a picture the app can read. Use a PNG or JPG.") from None
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def logo_bytes(uri: str) -> bytes:
    head, _, data = uri.partition(",")
    try:
        if not re.fullmatch(r"data:image/[a-z+.-]+;base64", head):
            raise ValueError
        return base64.b64decode(data, validate=True)
    except (ValueError, binascii.Error):
        raise Problem("The logo could not be read. Pick the picture again.") from None


# ---------------------------------------------------------------- what goes in

def _message(text: str, updates: bool, dates: bool) -> str:
    """The user's message. The one the app suggests doesn't promise what this client's PDF has none of."""
    text = text.replace("\r\n", "\n").strip()
    if text != DEFAULT_MESSAGE or updates and dates:
        return text
    return "Please find below the updates that affect you." if updates else "Please find below the dates coming up." if dates else ""


def _names_another(title: str, client: dict, clients: list[dict], named: dict[str, list[dict]]) -> bool:
    if title not in named:
        named[title] = [o for o in clients if names_client(o["name"], title)]
    return any(o["id"] != client["id"] and not names_client(o["name"], client["name"]) for o in named[title])


def compose(client: dict, clients: list[dict], rows: list[dict], state: dict[str, str], why: dict[str, str], filings: list[dict],
            since: date, until: date, message: str, firm: dict, named: dict[str, list[dict]] | None = None) -> dict:
    """What the PDF will say; the preview shows the same. rows: the register's. state / why: {row uid: "yes" | "no" | ""}
    and {row uid: reason it was matched}. Updates turned down for the client are left out. named: pass one dict for several clients
    of the same list, and which clients a title names is looked up once and not for each digest."""
    sure, maybe, left = [], [], 0
    named = {} if named is None else named
    for r in rows:
        day = r["date"] or (r["first_seen"].date() if r["first_seen"] else None)
        s = state.get(r["uid"], "")
        if not day or not since <= day <= until or s == "no" or s != "yes" and r["uid"] not in why:
            continue
        if _names_another(r["title"], client, clients, named):
            left += 1
            continue
        item = {"uid": r["uid"], "title": r["title"], "regulator": r["regulator"], "date": r["date"].isoformat() if r["date"] else "",
                "type": r["doc_type"] or "", "ref": r["ref_no"] or "", "url": r["url"] or "", "topic": _topic(r["tags"])}
        (sure if s == "yes" else maybe).append(item)

    def groups(items: list[dict]) -> list[dict]:
        out: dict[str, list[dict]] = {}
        for i in sorted(items, key=lambda i: i["date"], reverse=True):
            out.setdefault(i["topic"], []).append(i)
        return [{"topic": t, "items": v} for t, v in out.items()]
    # a date the user typed in is a note to the team until they say otherwise, and may name anyone
    own = [f for f in filings if f["manual"] and f["state"] == OPEN]
    dues = [{"name": f["name"], "form": f["form"], "period": f["period"], "due": f["due"], "estimated": f["estimated"],
             "confirm": f["confidence"] != "sure"} for f in filings if f["state"] == OPEN and not f["maybe"] and not f["manual"]]
    return {"client": {"id": client["id"], "name": client["name"]}, "firm": firm, "since": since.isoformat(), "until": until.isoformat(),
            "period": period_text(since, until), "title": "What changed for you", "message": _message(message, bool(sure or maybe), bool(dues)),
            "affects": groups(sure), "mayAffect": groups(maybe), "topics": [{"name": g["topic"], "items": g["items"]} for g in groups(sure + maybe)],
            "filings": dues,
            "counts": {"affects": len(sure), "mayAffect": len(maybe), "filings": len(dues)}, "leftOut": left, "ownLeftOut": len(own),
            "toAsk": list(dict.fromkeys(k for f in filings if f["state"] == OPEN for k in f["maybe"]))}


# ---------------------------------------------------------------- the PDF

def with_period(name: str, period: str) -> str:
    """The period after the name, unless the name has it: "Yearly accounts (FY 2025-26)"."""
    said = not period or period in name or period.removeprefix("FY ") in name
    return name if said else f"{name}, {period}"


class _ClientDoc(_Doc):
    def __init__(self, head: str, firm: str, total: int = 0):
        super().__init__(head, total)
        self.firm = firm

    def header(self):
        if self.page_no() == 1:
            return
        self.use("sans", 7.5, INK3)
        self.set_xy(self.l_margin, 10)
        self.cell(self.epw * 0.65, 4, self.safe(self.running_head))
        self.cell(self.epw * 0.35, 4, self.safe(self.firm), align="R")
        self.hline(15.2, RULE)
        self.set_y(22)

    def footer(self):
        y = self.h - 13
        self.hline(y - 1.6, RULE)
        self.set_xy(self.l_margin, y)
        self.use("sans", 7, INK3)
        self.cell(self.epw - 24, 4, FOOT)
        self.cell(24, 4, f"Page {self.page_no()} of {self.total_pages}", align="R")


def _initials(name: str) -> str:
    return "".join(w[0] for w in re.findall(r"\w+", name)[:2]).upper()


def _draw(c: dict, total: int = 0) -> _ClientDoc:
    firm = c["firm"].get("name") or ""
    FIELD, FIELD_INK, FIELD_DIM, MARK, ACCENT = map(_hex, THEMES.get(c.get("theme"), THEMES["ink"])[2:])
    pdf = _ClientDoc(f"{c['client']['name']}, {c['period']}", firm, total)
    pdf.set_title(f"{c['client']['name']}: {c['title']}, {c['period']}")
    pdf.set_author(firm or "Notified")
    pdf.set_creator("Notified")
    pdf.add_page()
    L, W = pdf.l_margin, pdf.epw

    def ensure(h: float):
        if pdf.get_y() + h > pdf.bottom:
            pdf.add_page()
            pdf.set_y(22)

    def text(kind: str, size: float, lh: float, s: str, colour=INK, x: float = L, w: float = W, link: str = "", bold: bool = False):
        """A paragraph that may run over the page."""
        pdf.use(kind, size, colour, bold)
        for line in pdf.multi_cell(w, lh, pdf.safe(s), dry_run=True, output="LINES", align="L"):
            ensure(lh)
            pdf.use(kind, size, colour, bold)
            pdf.set_x(x)
            pdf.cell(w, lh, line, link=link, new_x="LMARGIN", new_y="NEXT")

    # ---------- cover band ----------
    name_h = pdf.text_height("serif", 24, W, 10, c["title"], True)
    who_h = pdf.text_height("sans", 11, W, 6, f"{c['client']['name']}, {c['period']}")
    band = 16 + 13 + 12 + name_h + 2 + who_h + 9
    pdf.set_fill_color(*FIELD)
    pdf.rect(0, 0, pdf.w, band, style="F")
    x, mark = L, 13
    if c["firm"].get("logo"):
        raw = logo_bytes(c["firm"]["logo"])
        from PIL import Image
        iw, ih = Image.open(io.BytesIO(raw)).size
        k = min(38 / iw, mark / ih)
        pdf.set_fill_color(255, 255, 255)   # a logo is drawn for white paper
        pdf.rect(L, 14.5, iw * k + 3, mark + 3, style="F", round_corners=True, corner_radius=1)
        pdf.image(io.BytesIO(raw), x=L + 1.5, y=16 + (mark - ih * k) / 2, w=iw * k, h=ih * k)
        x += iw * k + 7
    elif firm and _initials(firm):
        pdf.set_draw_color(*MARK)
        pdf.set_line_width(0.5)
        pdf.rect(L, 16, mark, mark)
        pdf.set_xy(L, 16)
        pdf.use("serif", 13, MARK, True)
        pdf.cell(mark, mark, pdf.safe(_initials(firm)), align="C")
        x += mark + 4
    addr = "\n".join(x for x in (squash(line) for line in (c["firm"].get("address") or "").split("\n")) if x)
    if firm:
        pdf.set_xy(x, 17 if addr else 20)
        pdf.use("sb", 11, FIELD_INK)
        size = 11.0
        while pdf.get_string_width(pdf.safe(firm)) > L + W - x and size > 7:
            size -= 0.5
            pdf.use("sb", size, FIELD_INK)
        pdf.cell(L + W - x, 5, pdf.safe(firm))
    if addr:
        pdf.use("sans", 8, FIELD_DIM)
        lines = pdf.multi_cell(L + W - x, 3.8, "\n".join(map(pdf.safe, addr.split("\n"))), dry_run=True, output="LINES", align="L")
        if len(lines) > 2:   # the band has room for two: run the lines on rather than lose one
            lines = pdf.multi_cell(L + W - x, 3.8, pdf.safe(addr.replace(",\n", ", ").replace("\n", ", ")), dry_run=True, output="LINES", align="L")[:3]
        for n, line in enumerate(lines):
            pdf.set_xy(x, 22.6 + 3.8 * n)
            pdf.cell(L + W - x, 3.8, line)
    pdf.set_xy(L, 16 + 13 + 12)
    pdf.use("serif", 24, FIELD_INK, True)
    pdf.multi_cell(W, 10, pdf.safe(c["title"]), align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.set_xy(L, pdf.get_y() + 2)
    pdf.use("sans", 11, FIELD_DIM)
    pdf.multi_cell(W, 6, pdf.safe(f"{c['client']['name']}, {c['period']}"), align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.set_y(band + 9)

    for para in c["message"].split("\n"):
        text("serif", 11.5, 5.8, para) if para.strip() else pdf.set_y(pdf.get_y() + 3)

    def heading(s: str, sub: str = ""):
        ensure(40)
        pdf.set_y(pdf.get_y() + (7 if pdf.get_y() > 23 else 0))
        pdf.set_x(L)
        pdf.use("serif", 15, INK, True)
        pdf.cell(W, 8, s, new_x="LMARGIN", new_y="NEXT")
        pdf.hline(pdf.get_y() + 0.8, INK, 0.4)
        pdf.set_y(pdf.get_y() + 4)
        if sub:
            text("sans", 8.6, 4.4, sub, INK2)
            pdf.set_y(pdf.get_y() + 2)

    def updates(groups: list[dict]):
        for g in groups:
            ensure(24)
            pdf.set_x(L)
            pdf.use("sb", 9.2, ACCENT)
            pdf.cell(W, 5, pdf.safe(g["topic"]), new_x="LMARGIN", new_y="NEXT")
            pdf.set_y(pdf.get_y() + 1.5)
            for i in g["items"]:
                h = pdf.text_height("serif", 10.6, W - 5, 5, i["title"]) + 5
                ensure(min(h, 60))
                y, page = pdf.get_y(), pdf.page_no()
                text("serif", 10.6, 5, i["title"], x=L + 5, w=W - 5, link=i["url"])
                kind, ref = i["type"], i["ref"]
                bits = [i["regulator"], "" if ref.lower().startswith(kind.lower()) else kind, ref,
                        long_date(date.fromisoformat(i["date"])) if i["date"] else ""]
                text("sans", 7.9, 4.2, ", ".join(b for b in bits if b), INK2, L + 5, W - 5, i["url"])
                if pdf.page_no() == page:
                    pdf.set_fill_color(*reg_colour(i["regulator"]))
                    pdf.rect(L, y + 0.7, 0.9, pdf.get_y() - y - 1.4, style="F")
                pdf.set_y(pdf.get_y() + 3.2)
            pdf.set_y(pdf.get_y() + 1.5)

    if c["affects"]:
        heading("Affects you")
        updates(c["affects"])
    if c["mayAffect"]:
        heading("May affect you", "Picked out by what your organisation is and does. Ask us if you are not sure about one.")
        updates(c["mayAffect"])
    if not c["affects"] and not c["mayAffect"]:
        heading("Updates")
        text("serif", 11, 5.6, f"No updates for you were published between {long_date(date.fromisoformat(c['since']))} and "
                               f"{long_date(date.fromisoformat(c['until']))}.")
    if c["filings"]:
        heading("What is due next")
        for f in c["filings"]:
            what = with_period(f["name"], f["period"])
            quiet = [f["form"] if f["form"] and f["form"].casefold() not in f["name"].casefold() else "",
                     "Estimated until the AGM date is known" if f["estimated"] else "", "We will confirm this date" if f["confirm"] else ""]
            quiet = ". ".join(q for q in quiet if q)
            h = pdf.text_height("serif", 10.6, W - 36, 5, what) + (4.4 if quiet else 0) + 3
            ensure(h)
            y, d = pdf.get_y(), date.fromisoformat(f["due"])
            pdf.set_x(L)
            pdf.use("sb", 9.4, AMBER)
            pdf.cell(34, 5, f"{short_date(d)} {d.year}")
            pdf.set_y(y)
            text("serif", 10.6, 5, what, x=L + 36, w=W - 36)
            if quiet:
                text("sans", 7.9, 4.2, quiet, INK2, L + 36, W - 36)
            pdf.hline(pdf.get_y() + 1.2, RULE, 0.15, L + 36)
            pdf.set_y(pdf.get_y() + 3)
    return pdf


def build(content: dict, out: Path) -> Path:
    pdf = _draw(content, _draw(content).page_no())
    out.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out))
    return out


def file_name(client: str, since: date, until: date) -> str:
    """Safe on Windows, whatever the client is called."""
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", client)
    return f"{' '.join(n.split()).strip('. ')[:100] or 'Client'} - updates {since:%d %b} to {until:%d %b %Y}.pdf"
