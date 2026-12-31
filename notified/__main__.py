"""Entry point. No arguments -> desktop window. With --cli -> headless run (for Task Scheduler)."""
from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, timedelta
from pathlib import Path

from .papers import scrub
from .paths import config_dir


class _Clean(logging.Formatter):
    """The text of an error can hold a file's name, and portals put the GSTIN or PAN of a client in it."""
    def format(self, record):
        return scrub(super().format(record))


def _setup_logging():
    to = logging.FileHandler(config_dir() / "notified.log", errors="backslashreplace")
    to.setFormatter(_Clean("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[to])


def _console():
    """The exe has no console of its own, so what is printed goes nowhere: write to the one it was started from."""
    if sys.platform != "win32":
        return
    for s in (sys.stdout, sys.stderr):
        if s is not None:   # sent to a file: Windows' code page has no rupee sign or Hindi
            s.reconfigure(encoding="utf-8", errors="replace")
    if sys.stdout is None or sys.stderr is None:
        import ctypes
        if ctypes.windll.kernel32.AttachConsole(-1):
            out = open("CONOUT$", "w", encoding="utf-8", errors="replace", buffering=1)  # noqa: SIM115 - until the end
            sys.stdout, sys.stderr = sys.stdout or out, sys.stderr or out


def cli(argv: list[str]) -> int:
    from .runner import Settings, run, selected_sources
    from .sources import all_sources

    ap = argparse.ArgumentParser(prog="Notified", description="Fetch Indian regulatory updates into an Excel tracker.")
    ap.add_argument("--cli", action="store_true", help="run without the window")
    ap.add_argument("--days", type=int, help="look back N days, or -1 for this financial year (default: last setting)")
    ap.add_argument("--since", help="start date dd-mm-yyyy (overrides --days)")
    ap.add_argument("--sources", help="comma-separated source ids (default: last selection in the app)")
    ap.add_argument("--pdf", help="comma-separated regulators to save PDFs for, e.g. SEBI,RBI ('none' to skip)")
    ap.add_argument("--out", help="output folder")
    ap.add_argument("--list", action="store_true", help="list source ids and exit")
    ap.add_argument("--digest", metavar="PATH", help="also write a client digest PDF for the same period")
    ap.add_argument("--digest-only", action="store_true", help="with --digest: skip fetching, use existing history")
    ap.add_argument("--digest-notes", action="store_true", help="with --digest: also print your team's owners and notes")
    ap.add_argument("--search", metavar="QUERY", help="search titles and saved PDFs in the output folder (no fetching)")
    ap.add_argument("--limit", type=int, default=50, help="max results for --search")
    a = ap.parse_args(argv)
    if a.search is not None:
        return _search(a.search, Path(a.out or Settings.load().output_dir), a.limit)

    srcs = all_sources()
    if a.list:
        for s in srcs:
            print(f"{s.id:32} {s.regulator:8} {s.name}{'' if s.enabled_by_default else '  [off by default]'}")
        return 0
    st = Settings.load()
    if a.since:
        from .dates import parse_date
        since = parse_date(a.since)
        if not since:
            ap.error("--since must be dd-mm-yyyy")
    else:
        from .background import fy_start
        days = a.days if a.days is not None else st.days
        since = fy_start(date.today()) if days == -1 else date.today() - timedelta(days=days if days > 0 else 30)
    out = Path(a.out or st.output_dir)
    if a.digest_only and not a.digest:
        ap.error("--digest-only needs --digest PATH")
    if a.digest_only:
        if not (out / "history.db").exists():
            ap.error(f"no history found in {out} - run once without --digest-only first")
        print(f"Digest: {_digest(out, since, a.digest, a.digest_notes)}")
        return 0
    ids = a.sources.split(",") if a.sources else sorted(selected_sources(st, srcs))
    pdf = [] if (a.pdf or "").lower() == "none" else (a.pdf.split(",") if a.pdf else st.pdf_regulators)
    res = run(since, ids, pdf, out)
    print(f"Tracker: {res.tracker}")
    if a.digest:
        print(f"Digest: {_digest(out, since, a.digest, a.digest_notes)}")
    return 0 if not res.failures else 2


def _digest(out: Path, since: date, path: str, notes: bool = False) -> Path:
    from .digest import build_digest
    from .store import Store
    from .runner import TRACKER_NAME
    from .tagger import ensure_rules
    from .usercols import merged
    store = Store(out / "history.db")
    try:
        return build_digest(store.all_rows(), since, date.today(), Path(path),
                            user_cols=merged(store, out / TRACKER_NAME), rules_file=ensure_rules(out),
                            notes=notes)
    finally:
        store.close()


def _search(query: str, out_dir: Path, limit: int) -> int:
    from .search import PdfIndex
    db = out_dir / "history.db"
    if not db.exists():
        print(f"No history.db in {out_dir} - run a fetch first (or pass --out).")
        return 1
    idx = PdfIndex(db)
    try:
        hits = idx.search(query, limit=limit)
    finally:
        idx.close()
    print(f"{len(hits)} result(s) for {query!r}")
    for h in hits:
        where = "+".join(w for w, f in (("title", h["in_title"]), ("pdf", h["in_pdf"])) if f)
        print(f"\n{h['date'] or 'undated':10}  {h['regulator']:6}  {h['title'][:110]}  [{where}]  uid={h['uid']}")
        print(f"    {h['snippet'][:300]}")
    return 0


def _self_test() -> int:
    """Everything a build could have left out: the rules, the notice kinds, Word, PDF and reading a PDF. For the build."""
    import tempfile
    from . import compliance, jobs, letters, noticeread
    assert compliance.book().rules and compliance.book().events and len(jobs.kinds()) > 5, "rules are missing"
    today, kind = date.today(), jobs.kind_of("gst_asmt_10")
    due = today + timedelta(days=20)
    ctx = {"job": {"ref": "TEST/1", "dated": today.isoformat(), "to": "The Superintendent", "points": [], "area": "GST"}, "due": due.isoformat(),
           "client": {"name": "Self Test \u20b9 \u092e\u0940\u0930\u093e LLP", "type": "llp"}, "firm": {}, "kind": kind, "papers": [], "sums": {}, "today": today}
    model = letters.build("reply", ctx, None)
    with tempfile.TemporaryDirectory() as tmp:
        word, pdf = letters.write_docx(model, Path(tmp) / "a.docx"), letters.write_pdf(model, Path(tmp) / "a.pdf")
        assert word.stat().st_size > 5000, "Word file"
        got = noticeread.read(pdf.read_bytes(), [], jobs.kinds(), today)
        assert "TEST/1" in got["text"], "PDF text"
    import io
    from PIL import Image
    from .clientdigest import logo_uri
    webp = io.BytesIO()
    Image.new("RGB", (4, 4)).save(webp, "WEBP")
    assert logo_uri(webp.getvalue()).startswith("data:image/png"), "WEBP logo"
    import cryptography  # noqa: F401 - opens protected PDFs
    import uharfbuzz  # noqa: F401 - sets Hindi
    print("self-test passed")
    return 0


def main() -> int:
    _setup_logging()
    args = sys.argv[1:]
    if args == ["--self-test"]:
        _console()
        return _self_test()
    if args and args != ["--tray"]:
        _console()
        return cli(args)
    # Asked before the rest of the app is loaded: a double-click while it waits in the tray only has to wake that copy.
    from . import __version__, background
    from .paths import config_dir
    hidden = args == ["--tray"]  # launched at Windows start-up, stay in the tray
    instance = background.single_instance(__version__, config_dir() / "running.txt", show=not hidden)
    if instance is None:
        return 0  # Notified is already open (or in the tray) and has been asked to show itself
    from .webapp import main as gui_main
    gui_main(instance, start_hidden=hidden)
    return 0


if __name__ == "__main__":
    sys.exit(main())
