"""Orchestrates a run: fetch sources in parallel -> tag -> history -> optional PDFs -> Excel."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

from . import http, pdfs
from .dedupe import merge_duplicates
from .excel import STATUS_CHOICES, TrackerChanged, _is_new, copy_path, is_locked, norm, signature, write_tracker
from .paths import config_dir, default_output_dir, moved
from .sources import all_sources
from .store import META_COLS, Store
from .tagger import Tagger, ensure_rules
from .usercols import settle, sync_all

log = logging.getLogger("notified")
TRACKER_NAME = "Notified_Tracker.xlsx"
LEGACY_TRACKER = "RegWatch_Tracker.xlsx"


_settings_lock = threading.Lock()  # the window's calls and the fetch thread may save at the same time


def migrate_tracker(output_dir: Path) -> None:
    """Carry an existing RegWatch tracker (with the team's Status/Owner/Notes) over to the new name."""
    old, new = output_dir / LEGACY_TRACKER, output_dir / TRACKER_NAME
    if old.exists() and not new.exists():
        try:
            shutil.copy2(old, new)
        except OSError:
            pass
# Regulators often post documents days or weeks after their issue date. Each source looks back this many
# extra days; an older-dated item is kept only if that source has run before and has never seen it.
LATE_BUFFER_DAYS = 45
# A source not read for a while is read from the day it was last read, however short the chosen period, so nothing in
# between is missed. Beyond this many days the user has to ask for a longer period.
CATCH_UP_DAYS = 180
# A source that keeps being only partly readable is not reread from further and further back each time: after this many
# such reads it continues from the last one, and the whole period it owes is tried again once it reads without a problem.
PARTIAL_READS = 3
RETRY_FULL_DAYS = 7  # at most this often, in case it is the long period itself that can't be read (too many pages)
LATE_TAG = "Posted late"


def clean_text(s: str) -> str:
    """Tidy a title: strip a stray ".pdf" file suffix; U+FFFD (a lost curly quote or dash) -> dash or quote."""
    s = re.sub(r"\.pdf\s*$", "", s, flags=re.I).strip()
    if "�" not in s:
        return s
    s = re.sub(r"\s�\s", " - ", s)
    return s.replace("�", "'")


def selected_sources(settings, sources) -> set[str]:
    """Source ids the user has switched on. A saved choice is respected even when it is empty ("all off");
    sources added in later versions that are on by default are switched on for existing users too."""
    defaults = {s.id for s in sources if s.enabled_by_default}
    if settings.known_ids:  # a choice has been saved (possibly "none")
        return set(settings.enabled) | (defaults - set(settings.known_ids))
    if settings.enabled:  # saved by an older version that didn't record known_ids
        return set(settings.enabled)
    return defaults  # first run


def _apply_baseline(store: Store, source_id: str, items: list) -> tuple[list, tuple[str, str]]:
    """For sources whose posts carry no date ("What's New" boxes). First run: keep undated items that mention
    the current year / financial year, remember the rest. Later runs: undated items not seen before are new. Also returns
    the (key, value) to store once the items themselves are."""
    key = f"baseline:{source_id}"
    raw = store.kv_get(key, "")
    first = raw == ""
    baseline = set(json.loads(raw)) if raw else set()
    y = date.today().year
    current = re.compile(rf"\b({y}|{y - 1}-{str(y)[2:]}|{y}-{str(y + 1)[2:]}|{y - 1}-{y}|{y}-{y + 1})\b")
    keep = []
    for i in items:
        if i.date:
            keep.append(i)
            continue
        if i.uid in baseline:
            continue
        baseline.add(i.uid)
        if not first or current.search(i.title):
            keep.append(i)
    return keep, (key, json.dumps(sorted(baseline)))


@dataclass
class Settings:
    output_dir: str = str(default_output_dir())
    days: int = 30
    enabled: list[str] = field(default_factory=list)       # source ids; empty = defaults
    pdf_regulators: list[str] = field(default_factory=list)
    known_ids: list[str] = field(default_factory=list)    # sources that existed when `enabled` was saved
    theme: str = "system"             # light | dark | system
    palette: str = "ink"              # one of palette.THEMES
    practice: str = "ca"              # ca | cs | both: whose work comes first in lists
    auto_check: str = "off"           # off | daily | weekly
    auto_time: str = "09:00"
    auto_weekday: int = 0             # 0 = Monday
    tray_on_close: bool = False       # keep running in the tray when the window is closed
    notify: bool = True               # Windows notification after a scheduled check
    check_updates: bool = True        # look for a newer Notified on GitHub at start-up
    last_auto_run: str = ""           # ISO datetime of the last scheduled check
    watch_terms: list[str] = field(default_factory=list)  # words the user wants pointed out in new entries

    @classmethod
    def load(cls) -> "Settings":
        p = config_dir() / "settings.json"
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            s = cls(**{k: v for k, v in data.items() if k in cls.__dataclass_fields__})
            s.output_dir = str(moved(Path(s.output_dir)))
            return s
        except FileNotFoundError:
            return cls()
        except Exception:  # noqa: BLE001 - damaged: start from the defaults, but keep the file for a look
            log.exception("settings.json could not be read")
            try:
                shutil.copy2(p, p.with_name("settings.unreadable.json"))
            except OSError:
                pass
            return cls()

    def save(self):
        p = config_dir() / "settings.json"
        tmp = p.with_name(f"settings.{os.getpid()}.part")
        with _settings_lock:
            tmp.write_text(json.dumps(self.__dict__, indent=2), encoding="utf-8")
            try:
                os.replace(tmp, p)
            except PermissionError:  # briefly held by a virus scanner or sync client
                p.write_text(tmp.read_text(encoding="utf-8"), encoding="utf-8")
                tmp.unlink(missing_ok=True)


@dataclass
class RunResult:
    tracker: Path
    new_count: int
    total_in_period: int
    pdfs_saved: int
    failures: list[str]               # names of sources that failed or were only partly read
    all_failed: bool = False          # not one source could be read (no network?): nothing was recorded as fetched
    tracker_backup: str = ""          # set when an unreadable tracker was kept under this path before writing afresh


def run(since: date, source_ids: list[str], pdf_regulators: list[str], output_dir: Path,
        progress: Callable[[str], None] = print, cancel: Callable[[], bool] = lambda: False) -> RunResult:
    output_dir.mkdir(parents=True, exist_ok=True)
    migrate_tracker(output_dir)
    store = Store(output_dir / "history.db")
    try:
        return _run(store, since, source_ids, pdf_regulators, output_dir, progress, cancel)
    finally:
        store.close()


def _run(store: Store, since: date, source_ids: list[str], pdf_regulators: list[str], output_dir: Path,
         progress: Callable[[str], None], cancel: Callable[[], bool]) -> RunResult:
    tagger = Tagger(ensure_rules(output_dir))
    sources = {s.id: s for s in all_sources()}
    chosen = [sources[i] for i in source_ids if i in sources]
    run_ts = datetime.now().isoformat(timespec="seconds")
    today = date.today()
    progress(f"Fetching {len(chosen)} sources since {since:%d-%b-%Y} ...")
    store.keep_covered_to({s.id: s.name for s in sources.values()})
    known = {s.id: store.known(s.id) for s in chosen}
    start: dict[str, date] = {}            # per source: the chosen period, or back to what it hasn't been read for
    read_from: dict[str, date] = {}        # where this run starts reading: later than `start` if that keeps failing
    covered: dict[str, date | None] = {}   # earliest date already scanned (unbroken up to `start`), or None
    broken: set[str] = set()               # away for longer than CATCH_UP_DAYS: earlier coverage no longer joins on
    for s in chosen:
        last = store.covered_to(s.id, s.name)
        back_to = min(d for d in (since, last, store.owed_from(s.id)) if d)
        start[s.id] = min(since, max(back_to, today - timedelta(days=CATCH_UP_DAYS)))
        covered[s.id] = store.covered_from(s.id)
        if last and last < start[s.id]:
            broken.add(s.id)
            covered[s.id] = start[s.id]
        read_from[s.id], p = start[s.id], store.partial_reads(s.id)
        if p and p["runs"] >= PARTIAL_READS and not (p["complete"] and (today - p["last_full"]).days >= RETRY_FULL_DAYS):
            read_from[s.id] = max(start[s.id], min(since, p["last_read"]))
    behind = [d for d in read_from.values() if d < since]
    if behind:
        progress(f"  Catching up: {len(behind)} source(s) not read since before {since:%d-%b-%Y}, going back to {min(behind):%d-%b-%Y}")

    def in_scope(i, sid) -> bool:
        if not i.date or i.date >= start[sid]:
            return True
        # Older-dated: keep only if an earlier run already scanned that date and didn't see it (= posted late).
        c = covered[sid]
        return c is not None and i.date >= max(c, read_from[sid] - timedelta(days=LATE_BUFFER_DAYS)) and i.uid not in known[sid]

    results, run_log, baselines = {}, [], []
    partly: dict[str, str] = {}  # sources that could be read only in part: what is missing
    for s in chosen:
        s.problems = []
    net = http.Fetch(cancel)
    with ThreadPoolExecutor(max_workers=6, initializer=net.join) as ex:
        futs = {ex.submit(s.fetch, read_from[s.id] - timedelta(days=LATE_BUFFER_DAYS)): s for s in chosen}
        for f in as_completed(futs):
            if net.stopped:   # in the middle of a source, which may not say so: what ends from here on is read again next time
                ex.shutdown(cancel_futures=True)
                break
            s = futs[f]
            try:
                items = f.result()
                for i in items:
                    i.title = clean_text(i.title)  # before in_scope: the title is part of the uid
                items = [i for i in items if in_scope(i, s.id)]
                if s.problems:
                    partly[s.id] = "; ".join(dict.fromkeys(s.problems))[:300]
                elif read_from[s.id] > start[s.id]:
                    partly[s.id] = f"Entries since {start[s.id]:%d-%b-%Y} were not all read. A later check goes back for them."
                if s.undated_baseline:
                    items, base = _apply_baseline(store, s.id, items)
                    if s.id not in partly or store.kv_get(base[0]):  # a first reading must be complete to compare with
                        baselines.append(base)
                results[s.id] = items
                progress(f"  OK    {s.name}: {len(items)}{' (only partly read)' if s.id in partly else ''}")
            except Exception as e:  # noqa: BLE001 - one site failing must not stop the run
                log.exception("source %s failed", s.id)
                results[s.id] = None
                msg = f"{type(e).__name__}: {str(e)[:200]}"
                progress(f"  FAIL  {s.name}: {type(e).__name__}: {str(e)[:120]}")
                store.mark_source(s.id, run_ts, error=msg)
                run_log.append(dict(id=s.id, group=s.group, name=s.name, status="ERROR", count=0, new=0,
                                    message=msg, homepage=s.homepage))
            if cancel():
                ex.shutdown(cancel_futures=True)
                break

    def counts(i) -> bool:
        """Part of this fetch, not just read again while going back for something else?"""
        return not i.date or i.date >= since or i.uid not in known[i.source_id]

    all_items = [i for items in results.values() if items for i in items]
    current = {sid: [i for i in items if counts(i)] for sid, items in results.items() if items is not None}
    fetched = [i for items in current.values() for i in items]
    for it in all_items:
        it.tags = tagger.tag(it)
        if it.date and it.date < start[it.source_id]:
            it.tags.append(LATE_TAG)
    for s in chosen:
        items = results.get(s.id)
        if items is None or s.id in partly:  # failed, stopped before its turn, or incomplete: read this period again
            store.mark_owed(s.id, start[s.id])
        if items is not None:
            newest = max((i.date for i in items if i.date and i.date <= today), default=None)
            if s.id in partly:
                store.mark_partial(s.id, today, full=read_from[s.id] <= start[s.id], complete=not s.problems)
            store.mark_source(s.id, run_ts, count=len(current[s.id]), newest=newest.isoformat() if newest else "",
                              error=partly.get(s.id, ""), partial=s.id in partly)
    all_failed = bool(chosen) and len(run_log) == len(chosen)
    failures = [s.name for s in sorted(chosen, key=lambda s: (s.group, s.name))
                if s.id in partly or s.id in results and results[s.id] is None]
    tracker = output_dir / TRACKER_NAME
    if chosen and not any(items or items is not None and sid not in partly for sid, items in results.items()):
        # Offline, or stopped at once. Keep the last real fetch (entries, New marks, date) instead of an empty one.
        progress(f"Done: none of {len(chosen)} source(s) could be read.")
        return RunResult(tracker, 0, 0, 0, failures, all_failed)
    unfinished = store.begin_run(run_ts)
    new_uids = store.upsert(all_items, run_ts)
    adopted = store.adopt(unfinished, run_ts)
    new_uids |= adopted
    for k, v in baselines:
        store.kv_set(k, v)
    for s in chosen:
        items = results.get(s.id)
        if items is not None:
            if s.id not in partly:
                store.mark_covered(s.id, start[s.id], today, reset=s.id in broken)  # the late-posting buffer doesn't count
            run_log.append(dict(id=s.id, group=s.group, name=s.name, status="PARTIAL" if s.id in partly else "OK",
                                count=len(current[s.id]), new=sum(1 for i in items if i.uid in new_uids),
                                message=partly.get(s.id, ""), homepage=s.homepage))
    run_log.sort(key=lambda e: (e["group"], e["name"]))

    saved = _save_pdfs(store, fetched, pdf_regulators, sources, output_dir, progress, cancel)

    progress("Writing Excel tracker ...")
    run_uids = {i.uid for i in fetched} | adopted
    store.set_last_run(run_uids, since, run_ts)
    store.kv_set("run_log", json.dumps(run_log))
    path, backup = save_tracker(store, tracker, tagger.retag(store.all_rows()), new_uids, run_log, sources, run_uids)
    store.end_run()
    if backup:
        progress(f"  The tracker could not be read. It was kept as {backup.name} and a new one was written.")
    progress(f"Done: {len(new_uids)} new, {len(fetched)} in period, {len(failures)} source(s) failed or were only partly read.")
    return RunResult(path, len(new_uids), len(fetched), saved, failures, all_failed, str(backup or ""))


def _save_pdfs(store: Store, items: list, regulators: list[str], sources: dict, output_dir: Path,
               progress: Callable[[str], None], cancel: Callable[[], bool]) -> int:
    """Download and index the PDFs of `items` for the chosen regulators; returns how many were saved."""
    _release_shared_pdfs(store, output_dir)
    if not regulators or cancel():
        return 0
    want = [i for i in items if i.regulator in regulators]
    progress(f"Downloading PDFs for {', '.join(regulators)} ({len(want)} items) ...")
    rows = {r["uid"]: r for r in store.all_rows()}
    saved = 0
    for n, it in enumerate(want, 1):
        if cancel():
            break
        row = rows.get(it.uid)
        if not row:
            continue
        have = row.get("local_pdf") or ""
        if have and Path(have).exists():
            continue
        if have:  # the output folder was moved: look for the same file in its new place
            moved = output_dir.joinpath("PDFs", *have.replace("\\", "/").split("/")[-3:])
            if moved.exists():
                store.set_pdf(it.uid, "", str(moved))
                continue
        dest = pdfs.target_path(output_dir, row)
        if dest.exists():  # another entry's PDF: same day and title
            dest = pdfs.target_path(output_dir, row, unique=True)
        try:
            url = it.pdf_url or row["pdf_url"] or sources[it.source_id].resolve_pdf(it)
            if url and pdfs.download(url, dest):
                store.set_pdf(it.uid, url, str(dest))
                saved += 1
        except Exception as e:  # noqa: BLE001
            log.warning("pdf failed %s: %s", it.url, e)
        if n % 10 == 0:
            progress(f"  PDFs: {n}/{len(want)}")
    progress(f"  {saved} PDFs saved")
    try:  # full-text index of the saved PDFs (search never blocks writing the tracker)
        from .search import PdfIndex
        idx = PdfIndex(output_dir / "history.db")
        todo = len(idx.pending(store.all_rows()))
        if todo and not cancel():
            progress(f"Indexing PDFs 0/{todo} ...")
            n_ok = idx.index_pending(store.all_rows(), progress=progress, cancel=cancel)
            progress(f"  {n_ok} PDFs indexed for search")
        idx.close()
    except Exception as e:  # noqa: BLE001
        log.warning("pdf indexing failed: %s", e)
        progress(f"  PDF indexing skipped: {type(e).__name__}: {str(e)[:120]}")
    return saved


def _release_shared_pdfs(store: Store, output_dir: Path) -> None:
    """Before v0.6 two long titles of one day could be given the same file, so one of them opened the other's PDF.
    Which one is unknown: unlink both (the file stays), so they open from the website or are downloaded afresh."""
    wrong = [u for owners in store.pdf_claims().values() if len(owners) > 1 and len(set(owners.values())) > 1 for u in owners]
    if not wrong:
        return
    log.info("releasing %d entries that shared a PDF file", len(wrong))
    for uid in wrong:
        store.set_pdf(uid, "", "")
    try:
        from .search import PdfIndex
        idx = PdfIndex(output_dir / "history.db")
        idx.forget(wrong)
        idx.close()
    except Exception as e:  # noqa: BLE001 - search index optional
        log.warning("search index not cleaned: %s", e)


# ---------------------------------------------------------------- the tracker file
def save_tracker(store: Store, tracker: Path, rows: list[dict], new_uids: set[str], run_log: list[dict], sources: dict,
                 run_uids: set[str] | None) -> tuple[Path, Path | None]:
    """Take in edits made in Excel, then write the tracker and remember what was written. `rows` are retagged
    Store.all_rows(). Returns (path written, where an unreadable tracker was moved to or None)."""
    rows = merge_duplicates(rows)
    backup = None
    for attempt in range(4):
        target = tracker
        readable, sig = sync_all(store, tracker), signature(tracker)
        rec = store.tracker_file(tracker.name)
        if sig and (rec["sig"] if rec else "") != sig:
            if readable:
                continue  # saved again a moment ago: take that in first
            try:  # never write over notes we couldn't read
                bad = copy_path(tracker, "unreadable")
                os.replace(tracker, bad)
                backup, sig = bad, ""
                with store.db:
                    store.forget_tracker(tracker.name)
            except OSError:
                target, sig = copy_path(tracker), ""
        elif sig and not rec["written"]:
            _keep_original(tracker)
        copy = next((n for n in store.tracker_files() if n != tracker.name), None)
        copy = (tracker.with_name(copy), store.tracker_file(copy)["sig"]) if copy else None
        user = _settle(store, rows, new_uids)
        written: dict = {}
        if attempt == 3:
            target, sig = copy_path(tracker), ""
        try:
            path = write_tracker(target, rows, new_uids, run_log, sources, run_uids=run_uids, user_cols=user,
                                 premerged=True, expect=sig, written=written, copy=copy)
            break
        except TrackerChanged:  # saved in Excel while we were writing
            continue
    with store.db:
        store.set_tracker_seen(path.name, written, signature(path), path.stat().st_mtime, datetime.now().isoformat())
        for name in store.tracker_files():
            if not tracker.with_name(name).exists():
                store.forget_tracker(name)
    return path, backup


def _keep_original(tracker: Path) -> None:
    """One copy of the tracker as an older version (or another PC) left it, before this version first rewrites it."""
    dest = tracker.with_name(f"{tracker.stem} (before v0.6){tracker.suffix}")
    if not dest.exists():
        try:
            shutil.copy2(tracker, dest)
        except OSError as e:
            log.warning("no copy of the old tracker kept: %s", e)


def _settle(store: Store, rows: list[dict], new_uids: set[str]) -> dict[str, dict]:
    """Bring the team's columns in line with the merged rows: every source's copy of a document gets the same values,
    and new entries start as "To review". Returns {uid: {Status, ...}}."""
    with store.db:
        store.db.execute("BEGIN IMMEDIATE")  # the app may be saving a stamp right now: don't work from an old reading
        meta, stamps, now = store.user_meta(), store.meta_stamps(), datetime.now().isoformat()
        store.set_groups([r["member_uids"] for r in rows if r.get("member_uids")])
        for r in rows:
            uids = r.get("member_uids") or [r["uid"]]
            if any(u in meta for u in uids):
                if len(uids) > 1:
                    vals, when = settle(uids, meta, stamps)
                    for u in uids:
                        store.put_meta(u, {META_COLS[c]: v for c, v in vals.items()}, when)
            elif _is_new(r, new_uids):
                for u in uids:
                    store.put_meta(u, {"status": STATUS_CHOICES[0]}, now)
    return store.user_meta()


def _pending(store: Store, name: str) -> bool:
    """Does the app hold values that this tracker file doesn't show?"""
    meta, shown = store.user_meta(), {}
    for (_, uid), vals in store.tracker_seen(name).items():
        for c, v in vals.items():
            shown.setdefault(uid, {}).setdefault(c, set()).add(norm(v))
    return any(norm(meta.get(uid, {}).get(c)) not in v for uid, cols in shown.items() for c, v in cols.items())


def rewrite_tracker(output_dir: Path) -> Path | None:
    """Re-write the tracker without fetching, when something was edited in the app that it doesn't show yet.
    Returns the path to open (a copy if the tracker is open in Excel), or None if nothing needed doing."""
    migrate_tracker(output_dir)
    tracker = output_dir / TRACKER_NAME
    db = output_dir / "history.db"
    if not db.exists():
        return None
    store = Store(db)
    try:
        if sync_all(store, tracker) and tracker.exists():
            if not _pending(store, tracker.name):
                return None
            last = store.tracker_files()[0]
            if last != tracker.name and is_locked(tracker) and (output_dir / last).exists() and not _pending(store, last):
                return output_dir / last  # the copy written last time is still right: don't make another
        run_uids, _, run_ts = store.last_run()
        rows = Tagger(ensure_rules(output_dir)).retag(store.all_rows())
        new_uids = {r["uid"] for r in rows if r["first_seen"] and r["first_seen"].isoformat(timespec="seconds") == run_ts}
        run_log = json.loads(store.kv_get("run_log", "[]"))
        return save_tracker(store, tracker, rows, new_uids, run_log, {s.id: s for s in all_sources()}, run_uids or None)[0]
    finally:
        store.close()
