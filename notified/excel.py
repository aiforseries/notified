"""Excel tracker, laid out like the app's register.

Sheets: 'Latest fetch' (what the last fetch found), 'All updates' (history), 'Events & notices' (events,
courses, student and admin notices kept out of the main sheets), 'Sources' (per-source status) and 'About'.
The team's own columns (Status / Owner / Due / Notes) are read back by item UID; usercols decides what was edited."""
from __future__ import annotations

import os
import re
from copy import copy
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.cell_style import StyleArray
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import from_excel
from openpyxl.worksheet.datavalidation import DataValidation

from .dedupe import merge_duplicates
from .palette import FILE_TABS

RUN_SHEET = "Latest fetch"
HISTORY_SHEET = "All updates"
NOISE_SHEET = "Events & notices"
LEGACY_SHEETS = ("Updates", "This run")  # names used by earlier versions, still read for notes
USER_COLS = ["Status", "Owner", "Due", "Notes"]
STATUS_CHOICES = ["To review", "Relevant - action needed", "Reviewed / noted", "Not relevant"]
NOISE_TAGS = ("Students / Exams", "Internal / Admin", "Enforcement news", "Events & CPE")
KEY_TAG = "Key change"
FLAG_TAGS = ("Deadline / Extension", "Posted late", KEY_TAG)

COLUMNS = [  # (header, width)
    ("New", 7), ("Date", 11), ("Regulator", 10), ("Type", 15), ("Reference", 26), ("Title", 62),
    ("Topic", 26), ("Key change", 11), ("PDF", 6), ("Status", 21), ("Owner", 12), ("Due", 11), ("Notes", 38),
    ("Also at", 13), ("UID", 18),
]
COL = {h: i for i, (h, _) in enumerate(COLUMNS, 1)}
HEADER_ROW = 5  # rows 1-3: sheet heading and context

# palette: the app's ledger ink, blue accent and stamp violet
INK, INK2, INK3 = "1D2A33", "56646C", "8A969B"
RULE, PAPER = "DDE1DA", "F5F6F2"
ACCENT, VIOLET, AMBER, DANGER = "2C4390", "5B3E96", "8A5A12", "A33A2C"
SANS, SERIF = "Segoe UI", "Sitka Text"

THIN = Side(style="thin", color=RULE)
ROW_BORDER = Border(bottom=THIN)
HEAD_FILL = PatternFill("solid", fgColor=INK)
HEAD_FONT = Font(name="Segoe UI Semibold", size=10, color="FFFFFF")
BODY = Font(name=SANS, size=10, color=INK)
MUTED = Font(name=SANS, size=9.5, color=INK2)
TITLE_LINK = Font(name=SERIF, size=10.5, color=INK)
LINK = Font(name=SANS, size=10, color=ACCENT, underline="single")
WRAP_TOP = Alignment(wrap_text=True, vertical="top")
TOP = Alignment(vertical="top")


class TrackerChanged(Exception):
    """The tracker was saved by someone else while a new version was being prepared."""


def signature(path: Path) -> str:
    """Changes whenever the file does; "" if it isn't there."""
    try:
        st = path.stat()
    except OSError:
        return ""
    return f"{st.st_mtime_ns}:{st.st_size}"


def norm(v) -> str:
    """A text value as it survives a round trip through Excel."""
    return ILLEGAL_CHARACTERS_RE.sub("", str(v or "")).replace("\r\n", "\n").replace("\r", "\n").strip()[:32767]


def is_iso(s: str) -> bool:
    """A real date, not just the look of one (2027-02-29)."""
    try:
        return bool(re.fullmatch(r"\d{4}-\d\d-\d\d", s) and date.fromisoformat(s))
    except ValueError:
        return False


def _due_text(v) -> str:
    """A Due cell as an ISO date; text that isn't a date comes back as typed."""
    if isinstance(v, (int, float)) and not isinstance(v, bool) and 30000 < v < 80000:  # a date shown as a number
        v = from_excel(v)
    if isinstance(v, date):
        return (v.date() if isinstance(v, datetime) else v).isoformat()
    s = norm(v)
    t = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", s, flags=re.I).replace(",", " ")
    t = " ".join(re.sub(r"[-/.\s]+", " ", t).split())
    for fmt in ("%d %m %Y", "%Y %m %d", "%d %m %y", "%d %b %Y", "%d %B %Y", "%d %b %y", "%d %B %y"):  # day first
        try:
            return datetime.strptime(t, fmt).date().isoformat()
        except ValueError:
            pass
    return s


def _cell_text(col: str, v) -> str:
    if col == "Due":
        return _due_text(v)
    if isinstance(v, datetime) and not (v.hour or v.minute):
        return f"{v:%d-%b-%Y}"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return norm("0" if v == 0 and v is not False else v)


def read_sheets(path: Path) -> dict[str, dict[str, dict[str, str]]]:
    """{sheet: {uid: {column: text}}} for the team's columns that the file has; blank cells are "". Sheets from older
    versions come first and the latest fetch last. Raises if the file can't be read or isn't a tracker."""
    out: dict[str, dict[str, dict[str, str]]] = {}
    with open(path, "rb") as f:   # ours to close: openpyxl keeps a damaged workbook open, and Windows then won't move it
        wb = load_workbook(f, read_only=True)
        for name in (*LEGACY_SHEETS, NOISE_SHEET, HISTORY_SHEET, RUN_SHEET):
            if name not in wb.sheetnames:
                continue
            rows = wb[name].iter_rows(values_only=True)
            header = None
            for _ in range(12):  # the header row is a few rows down below the sheet heading
                r = next(rows, None)
                if r is None:
                    break
                cells = [str(h) if h is not None else "" for h in r]
                if "UID" in cells:
                    header = cells
                    break
            if not header:
                continue
            iu = header.index("UID")
            idx = {c: header.index(c) for c in USER_COLS if c in header}
            sheet = out[name] = {}
            for r in rows:
                if r and iu < len(r) and r[iu]:
                    sheet[str(r[iu])] = {c: _cell_text(c, r[i] if i < len(r) else None) for c, i in idx.items()}
    if not out:
        raise ValueError("no sheet with a UID column")
    return out


def _read_user_columns(path: Path) -> dict[str, dict[str, str]]:
    """{uid: {column: text}} without the blanks, all sheets together (empty if the file can't be read). A real status
    on one sheet beats "To review" on another."""
    try:
        sheets = read_sheets(path)
    except Exception:  # noqa: BLE001 - missing, damaged or locked
        return {}
    out: dict[str, dict[str, str]] = {}
    for rows in sheets.values():
        for uid, vals in rows.items():
            for c, v in vals.items():
                if v and not (v == STATUS_CHOICES[0] and out.get(uid, {}).get(c)):
                    out.setdefault(uid, {})[c] = v
    return out


def write_tracker(path: Path, rows: list[dict], new_uids: set[str], run_log: list[dict], sources_by_id: dict,
                  run_uids: set[str] | None = None, user_cols: dict | None = None, *, premerged: bool = False,
                  expect: str | None = None, written: dict | None = None,
                  copy: tuple[Path, str] | None = None) -> Path:
    """Write the workbook; if the file is open in Excel, write a timestamped copy instead. Returns the path.
    premerged: `rows` already went through merge_duplicates. expect: signature() the existing file must still have, else
    TrackerChanged. copy: (path, signature) of an earlier copy to replace instead of adding another. `written` is filled with the team's columns as written: {sheet: {uid: {column: text}}}."""
    keep = user_cols if user_cols is not None else _read_user_columns(path)  # usercols.merged() adds in-app edits
    if not premerged:
        rows = merge_duplicates(rows)  # one row per document; the primary keeps its UID
    from .usercols import combined
    keep = {r["uid"]: combined(_members(r), keep) for r in rows if any(u in keep for u in _members(r))}

    def noise(r):
        return bool(set(r.get("tags") or []) & set(NOISE_TAGS))

    run_rows = [r for r in rows if run_uids is None or any(u in run_uids for u in _members(r))]
    when = datetime.now()
    wb = Workbook()
    n_new = sum(1 for r in run_rows if not noise(r) and _is_new(r, new_uids))
    _register(wb.active, RUN_SHEET, [r for r in run_rows if not noise(r)], new_uids, keep, sources_by_id,
              heading="Latest fetch",
              context=f"Fetched {when:%d %b %Y, %H:%M}.  {_count(sum(1 for r in run_rows if not noise(r)), 'update')}, "
                      f"{n_new} new.", tab=ACCENT)
    _register(wb.create_sheet(), HISTORY_SHEET, [r for r in rows if not noise(r)], new_uids, keep, sources_by_id,
              heading="All updates", context=f"{_count(sum(1 for r in rows if not noise(r)), 'update')} fetched so far.",
              tab=INK)
    _register(wb.create_sheet(), NOISE_SHEET, [r for r in rows if noise(r)], new_uids, keep, sources_by_id,
              heading="Events & notices",
              context="Events, courses, student and internal admin notices, kept apart from the main register.",
              tab=INK3)
    _sources_sheet(wb.create_sheet("Sources"), run_log, when)
    _about(wb.create_sheet("About"))
    if written is not None:
        written.update((name, _written(wb[name])) for name in (NOISE_SHEET, HISTORY_SHEET, RUN_SHEET))
    path.parent.mkdir(parents=True, exist_ok=True)
    return _save(wb, path, expect, copy)


def _written(ws) -> dict[str, dict[str, str]]:
    return {ws.cell(n, COL["UID"]).value: {c: _cell_text(c, ws.cell(n, COL[c]).value) for c in USER_COLS}
            for n in range(HEADER_ROW + 1, ws.max_row + 1) if ws.cell(n, COL["UID"]).value}


def _save(wb: Workbook, path: Path, expect: str | None, copy: tuple[Path, str] | None) -> Path:
    """Write next to the target and swap it in, so a crash or a full disk never leaves half a tracker."""
    tmp = path.with_name(f"~{path.stem}.{os.getpid()}.part")
    try:
        wb.save(tmp)
        if expect is not None and signature(path) != expect:
            raise TrackerChanged(path)
        try:
            os.replace(tmp, path)
            return path
        except PermissionError:  # open in Excel
            if copy and signature(copy[0]) == copy[1]:
                try:
                    os.replace(tmp, copy[0])
                    return copy[0]
                except PermissionError:  # that one too
                    pass
            alt = copy_path(path)
            os.replace(tmp, alt)
            return alt
    finally:
        tmp.unlink(missing_ok=True)


def copy_path(path: Path, note: str = "") -> Path:
    """A free, dated name next to `path`."""
    stem = f"{path.stem} {note + ' ' if note else ''}{datetime.now():%Y-%m-%d %H%M}"
    alt, n = path.with_name(stem + path.suffix), 2
    while alt.exists():
        alt, n = path.with_name(f"{stem} ({n}){path.suffix}"), n + 1
    return alt


def is_locked(path: Path) -> bool:
    """True if the file is open in Excel."""
    try:
        with open(path, "r+b"):
            return False
    except PermissionError:
        return True
    except OSError:
        return False


def _count(n: int, word: str) -> str:
    return f"{n:,} {word}{'s' if n != 1 else ''}"


def _members(r: dict) -> list[str]:
    return r.get("member_uids") or [r["uid"]]


def _is_new(r: dict, new_uids: set[str]) -> bool:
    """A merged document is new only if every source reporting it is new (else it was seen before)."""
    return all(u in new_uids for u in _members(r))


def _as_date(iso: str) -> date | str:
    return date.fromisoformat(iso) if is_iso(iso) else iso


def _source_label(source_id: str, sources_by_id: dict) -> str:
    if source_id.startswith("egazette_"):
        return "e-Gazette"
    if source_id.startswith("pib_"):
        return "PIB"
    src = sources_by_id.get(source_id)
    return src.regulator if src else source_id


def _topic(tags: list[str]) -> str:
    pro = [t for t in tags if t not in FLAG_TAGS and t not in NOISE_TAGS]
    return ", ".join(pro[:2]) if pro else ", ".join(t for t in tags if t in NOISE_TAGS)


def _lines(text, width: float, per_char: float) -> int:
    """Rough number of wrapped lines for `text` in a column `width` wide (Excel width units)."""
    import math
    if not text:
        return 1
    cap = max(4, int(width * per_char))
    return sum(max(1, math.ceil(len(part) / cap)) for part in str(text).splitlines() or [""])


def _row_height(values: dict) -> float:
    """Size a row to its tallest wrapped cell, so long references and notes are never clipped."""
    widths = dict(COLUMNS)
    # calibrated against Excel's own rendering: Sitka (titles) is taller per line than Segoe UI
    title = _lines(values["Title"], widths["Title"], 0.95) * 17.5
    other = max(
        _lines(values["Reference"], widths["Reference"], 1.0),  # long unbroken refs wrap mid-token
        _lines(values["Topic"], widths["Topic"], 1.15),
        _lines(values["Type"], widths["Type"], 1.15),
        _lines(values["Notes"], widths["Notes"], 1.1),
        _lines(values["Also at"], widths["Also at"], 1.15),
    ) * 13.2
    return round(max(title, other) + 6, 1)


def _heading(ws, heading: str, context: str, ncols: int):
    ws.sheet_view.showGridLines = False
    ws.row_dimensions[1].height = 30
    c = ws.cell(1, 1, heading)
    c.font = Font(name=SERIF, size=18, bold=True, color=INK)
    c.alignment = Alignment(vertical="bottom")
    c = ws.cell(2, 1, context)
    c.font = Font(name=SANS, size=10, color=INK2)
    c = ws.cell(3, 1, "Status, Owner, Due and Notes are yours and are kept every time the tracker refreshes. "
                      "Click a title to open it on the regulator's site.")
    c.font = Font(name=SANS, size=9, color=INK3)
    for col in range(1, ncols + 1):
        ws.cell(4, col).border = Border(bottom=Side(style="medium", color=INK))


def _register(ws, title, rows, new_uids, keep, sources_by_id, *, heading: str, context: str, tab: str):
    ws.title = title
    ws.sheet_properties.tabColor = tab
    n_cols = len(COLUMNS)
    _heading(ws, heading, context, n_cols - 1)
    for i, (h, w) in enumerate(COLUMNS, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
        c = ws.cell(HEADER_ROW, i, h)
        c.fill, c.font = HEAD_FILL, HEAD_FONT
        c.alignment = Alignment(vertical="center", horizontal="left", indent=0)
    ws.row_dimensions[HEADER_ROW].height = 22
    ws.freeze_panes = ws.cell(HEADER_ROW + 1, COL["Title"])

    fonts: dict[tuple, Font] = {}   # the semibold ones, by size and colour
    looks: dict[tuple, StyleArray] = {}

    def semibold(size: float, colour: str) -> Font:
        if (size, colour) not in fonts:
            fonts[size, colour] = Font(name="Segoe UI Semibold", size=size, color=colour)
        return fonts[size, colour]

    def dress(cell, font: Font, alignment: Alignment = TOP, fmt: str = "General"):
        """Setting a font or a border takes openpyxl longer than writing the cell, so only the first cell of each look is
        styled that way and the others copy it, as openpyxl's own WorksheetCopy does. Fonts and alignments are told apart by
        id(): all of them live as long as `looks`."""
        look = (id(font), id(alignment), fmt)
        if look in looks:
            cell._style = copy(looks[look])
            return
        cell.font, cell.alignment, cell.border, cell.number_format = font, alignment, ROW_BORDER, fmt
        looks[look] = copy(cell._style)

    ordered = sorted(rows, key=lambda r: (not _is_new(r, new_uids),
                                          -(r["date"].toordinal() if r["date"] else 0)))
    for n, r in enumerate(ordered, HEADER_ROW + 1):
        user = keep.get(r["uid"], {})
        is_new = _is_new(r, new_uids)
        tags = r.get("tags") or []
        also = []
        for a in r.get("also") or []:
            lab = _source_label(a["source_id"], sources_by_id)
            if lab not in also:
                also.append(lab)
        marker = "New" if is_new else ("Late" if "Posted late" in tags else "")
        values = {
            "New": marker, "Date": r["date"], "Regulator": r["regulator"], "Type": r["doc_type"],
            "Reference": r["ref_no"], "Title": r["title"], "Topic": _topic(tags),
            "Key change": "Key change" if KEY_TAG in tags else ("Deadline" if "Deadline / Extension" in tags else ""),
            "PDF": "", "Status": user.get("Status", "To review" if is_new else ""), "Owner": user.get("Owner", ""),
            "Due": _as_date(user.get("Due", "")), "Notes": norm(user.get("Notes", "")), "Also at": ", ".join(also), "UID": r["uid"],
        }
        cells = {h: ws.cell(n, COL[h], norm(v) if isinstance(v, str) else v) for h, v in values.items()}
        for c in cells.values():
            if c.data_type == "f":  # a title or note that starts with "=" is text, not a formula
                c.data_type = "s"
        key, p = values["Key change"], cells["PDF"]
        if r.get("local_pdf"):
            p.value, p.hyperlink = "Open", Path(r["local_pdf"]).as_uri()
        elif r["pdf_url"]:
            p.value, p.hyperlink = "PDF", r["pdf_url"]
        if r["url"]:
            cells["Title"].hyperlink = r["url"]
        dress(cells["Status"], BODY)
        dress(cells["UID"], BODY)
        for h in ("Date", "Due"):
            dress(cells[h], BODY, fmt="DD-MMM-YY")
        for h in ("Type", "Reference", "Topic", "Also at"):
            dress(cells[h], MUTED, WRAP_TOP)
        for h in ("Notes", "Owner"):
            dress(cells[h], BODY, WRAP_TOP)
        dress(cells["Regulator"], semibold(10, FILE_TABS.get(r["regulator"], ("#" + INK2,))[0].lstrip("#")))
        dress(cells["New"], semibold(9.5, VIOLET if marker == "New" else AMBER) if marker else BODY)
        dress(cells["Key change"], semibold(9.5, ACCENT if key == "Key change" else AMBER) if key else BODY)
        dress(cells["Title"], TITLE_LINK, WRAP_TOP)
        dress(p, LINK if p.value else BODY)
        if also:
            link = next((a["pdf_url"] or a["url"] for a in r.get("also") or [] if a["pdf_url"] or a["url"]), "")
            if link:
                cells["Also at"].hyperlink = link
        ws.row_dimensions[n].height = _row_height(values)

    last = max(ws.max_row, HEADER_ROW + 1)
    span = f"A{HEADER_ROW}:{get_column_letter(n_cols)}{last}"
    ws.auto_filter.ref = span
    # Status: dropdown + colour like the app's stamps
    st = get_column_letter(COL["Status"])
    rng = f"{st}{HEADER_ROW + 1}:{st}{max(last, 2000)}"
    dv = DataValidation(type="list", formula1='"' + ",".join(STATUS_CHOICES) + '"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(rng)
    styles = {   # Excel takes the colour of a conditional fill from bgColor, others from fgColor
        "Relevant - action needed": (PatternFill("solid", fgColor="F6E3DF", bgColor="F6E3DF"), Font(color=DANGER, bold=True)),
        "Reviewed / noted": (PatternFill("solid", fgColor="E6EAF7", bgColor="E6EAF7"), Font(color=ACCENT)),
        "Not relevant": (None, Font(color=INK3)),
        "To review": (None, Font(color=VIOLET)),
    }
    for val, (fill, font) in styles.items():
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{val}"'], fill=fill, font=font))
    first = HEADER_ROW + 1
    due = get_column_letter(COL["Due"])
    rng = f"{due}{first}:{due}{max(last, 2000)}"
    dates = DataValidation(type="date", operator="greaterThan", formula1="36526", allow_blank=True, showErrorMessage=True,
                           errorTitle="Due", error="Please enter a date, for example 31-Jan-2027.")
    ws.add_data_validation(dates)
    dates.add(rng)
    ws.conditional_formatting.add(rng, FormulaRule(  # overdue and still open
        formula=[f'AND(ISNUMBER(${due}{first}),${due}{first}<TODAY(),${st}{first}<>"Not relevant",'
                 f'${st}{first}<>"Reviewed / noted")'], font=Font(color=DANGER, bold=True)))
    # dim rows marked "Not relevant"
    ws.conditional_formatting.add(
        f"A{first}:{get_column_letter(n_cols - 1)}{max(last, 2000)}",
        FormulaRule(formula=[f'${st}{first}="Not relevant"'], font=Font(color=INK3)))
    ws.column_dimensions[get_column_letter(COL["UID"])].hidden = True
    # printing
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{HEADER_ROW}:{HEADER_ROW}"
    if len(rows) == 0:
        c = ws.cell(HEADER_ROW + 1, COL["Title"], "Nothing here yet.")
        c.font = Font(name=SANS, size=10, color=INK3, italic=True)


SOURCE_STATUS = {"OK": "OK", "PARTIAL": "Partial"}


def _sources_sheet(ws, run_log, when: datetime):
    ws.sheet_properties.tabColor = INK3
    cols = [("Group", 22), ("Source", 46), ("Status", 10), ("In period", 10), ("New", 8), ("Message", 50),
            ("Website", 10)]
    _heading(ws, "Sources", f"Checked {when:%d %b %Y, %H:%M}.  "
                            f"{sum(1 for e in run_log if e['status'] == 'OK')} of {len(run_log)} read successfully.",
             len(cols))
    ws.cell(3, 1).value = "If a source shows Error or Partial, its website may have changed. Use the link to check it by hand."
    for i, (h, w) in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
        c = ws.cell(HEADER_ROW, i, h)
        c.fill, c.font = HEAD_FILL, HEAD_FONT
    ws.row_dimensions[HEADER_ROW].height = 22
    ws.freeze_panes = ws.cell(HEADER_ROW + 1, 1)
    for n, e in enumerate(sorted(run_log, key=lambda e: (e["status"] == "OK", e["group"], e["name"])), HEADER_ROW + 1):
        vals = [e["group"], e["name"], SOURCE_STATUS.get(e["status"], "Error"), e["count"], e["new"], e["message"],
                "Open" if e["homepage"] else ""]
        for i, v in enumerate(vals, 1):
            c = ws.cell(n, i, v)
            c.font, c.alignment, c.border = BODY, TOP, ROW_BORDER
        ws.cell(n, 1).font = MUTED
        ws.cell(n, 6).font, ws.cell(n, 6).alignment = Font(name=SANS, size=9.5, color=DANGER), WRAP_TOP
        ok = e["status"] == "OK"
        ws.cell(n, 3).font = Font(name="Segoe UI Semibold", size=10, color=ACCENT if ok else AMBER if e["status"] == "PARTIAL" else DANGER)
        if e["homepage"]:
            ws.cell(n, 7).hyperlink, ws.cell(n, 7).font = e["homepage"], LINK


def _about(ws):
    ws.sheet_properties.tabColor = INK3
    ws.sheet_view.showGridLines = False
    ws.column_dimensions["A"].width = 110
    c = ws.cell(1, 1, "About this tracker")
    c.font = Font(name=SERIF, size=18, bold=True, color=INK)
    lines = [
        ("Latest fetch", "only what the most recent fetch found, for the sources and period you picked."),
        ("All updates", "everything fetched so far."),
        ("Events & notices", "webinars, courses, student and internal admin notices, kept out of the main sheets."),
        ("New", "first seen in the latest fetch.  Late: published after its date had already been checked."),
        ("Key change", "new or amended rules, regulations, master directions, frameworks and standards, or "
                       "requirements taking effect.  Deadline: a due date or timeline change."),
        ("Status, Owner, Due, Notes", "yours. They are kept every time the tracker refreshes, whether you edit them "
                                      "here or in the app; if both changed, the later edit counts. Type Due as a date."),
        ("Also at", "the same document published by another source (e.g. e-Gazette, PIB); click for the first one."),
        ("Topics", "keyword-based. Edit tag_rules.json in the output folder to tune them."),
        ("Accuracy", "titles and dates are as published on the regulator's website. Rely on the official document "
                     "before acting."),
    ]
    for n, (k, v) in enumerate(lines, 3):
        c = ws.cell(n, 1)
        from openpyxl.cell.rich_text import CellRichText, TextBlock
        from openpyxl.cell.text import InlineFont
        c.value = CellRichText(TextBlock(InlineFont(rFont=SANS, sz=10.5, b=True, color=INK), k + "   "),
                               TextBlock(InlineFont(rFont=SANS, sz=10.5, color=INK2), v))
        c.alignment = Alignment(wrap_text=True, vertical="top")
