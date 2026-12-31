"""Notified desktop window: HTML/CSS UI in Windows' Edge WebView2 (pywebview), backed by the Python engine.

JS calls `window.pywebview.api.<method>()`; Python pushes events with `RW.emit(name, payload)`."""
from __future__ import annotations

import ctypes
import functools
import inspect
import json
import logging
import os
import sqlite3
import subprocess
import threading
import time
import webbrowser
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import webview

from . import __version__, background, backup, duedates, updater, watch
from .clientapi import ClientApi
from .excel import STATUS_CHOICES
from .paths import config_dir, resource
from .runner import TRACKER_NAME, Settings, migrate_tracker, rewrite_tracker, run, selected_sources
from .sources import all_sources
from .store import Store
from .usercols import _join, combined, merged
from .workapi import WorkApi

log = logging.getLogger("notified.web")

from .compliance import PRACTICES, area_order  # noqa: E402
from .palette import FILE_TABS, THEMES  # noqa: E402
from .tagger import NOISE_TAGS as NOISE  # noqa: E402


ACTION, NOTED, IRRELEVANT = STATUS_CHOICES[1:4]
OPEN = ("", STATUS_CHOICES[0])   # not decided yet
CLOSED = (NOTED, IRRELEVANT)     # nothing left to do, so no deadline to chase


def _iso_or_none(v) -> str | None:
    """A due date from the page: "" clears it, an ISO date sets it, anything else (None) leaves it alone."""
    if v == "":
        return ""
    try:
        return date.fromisoformat(v).isoformat()
    except (TypeError, ValueError):
        return None


def _plain(note: str) -> str:
    return note.replace("\r\n", "\n").strip()


def _day(iso: str, what: str, latest: date | None = None) -> date:
    """A date typed on the page. ValueError with words for the user when it can't be meant: "01/12/26" arrives as the
    year 26, and would ask every site for (or put in a digest) everything there ever was."""
    try:
        d = date.fromisoformat(iso)
    except (TypeError, ValueError):
        raise ValueError(f"Enter a {what} date.") from None
    if d.year < 2000:
        raise ValueError(f"Check the year of the {what} date: it reads {d.year:04d}.")
    if latest and d > latest:
        raise ValueError(f"The {what} date is in the future.")
    return d


def _writes(fn):
    """Marks an Api call that saves something, so that finish() lets it end before the process does."""
    @functools.wraps(fn)
    def call(self, *a, **k):
        with self._writing(), self._data_lock:   # not into a folder that is being left, or data being replaced
            return fn(self, *a, **k)
    call.__signature__ = inspect.signature(fn)  # pywebview reads the parameters without following __wrapped__
    return call


@dataclass
class _Catalog:
    """The register as fetched: tagged, de-duplicated and matched, without the team's own columns."""
    key: tuple
    rows: list[dict]
    member: dict[str, dict]        # any copy's uid -> the row it is shown as
    last_uids: set[str]
    last_ts: str
    watch: dict[str, list[str]]    # row uid -> watchlist terms found
    suggested: dict[str, str]      # row uid -> deadline read from the title (ISO)

    def is_new(self, r: dict) -> bool:
        fs = r.get("first_seen")
        return bool(fs and self.last_ts and fs.isoformat(timespec="seconds") == self.last_ts)


def _members(r: dict) -> list[str]:
    return r.get("member_uids") or [r["uid"]]


class Api(ClientApi, WorkApi):
    """Methods exposed to the page. Keep return values JSON-friendly."""

    def __init__(self):
        self._s = Settings.load()
        self._sources = all_sources()
        self._by_id = {s.id: s for s in self._sources}
        self._window: webview.Window | None = None
        self._tray: background.Tray | None = None
        self._running = False
        self._run_lock = threading.Lock()
        self._cancel = False
        self._attempts = background.Attempts(config_dir() / "auto_check.json")
        self._cat: _Catalog | None = None
        self._cat_lock = threading.Lock()
        self._release: updater.Release | None = None
        self._quitting = False
        self._leaving = False
        self._saves = 0  # calls that are saving something right now
        self._saves_lock = threading.Lock()
        self._init_clients()
        self._init_work()

    # ---------- plumbing ----------
    @contextmanager
    def _writing(self):
        with self._saves_lock:
            self._saves += 1
        try:
            yield
        finally:
            with self._saves_lock:
                self._saves -= 1

    def _emit(self, name: str, payload=None):
        if self._window:
            try:
                self._window.evaluate_js(f"RW.emit({json.dumps(name)}, {json.dumps(payload, default=str)})")
            except Exception:  # noqa: BLE001 - window closing
                pass

    def _out(self) -> Path:
        return Path(self._s.output_dir).expanduser()

    def _enabled(self) -> set[str]:
        return selected_sources(self._s, self._sources)

    # ---------- start-up ----------
    def bootstrap(self):
        s = self._s
        enabled = self._enabled()
        groups: dict[str, dict] = {}
        for src in self._sources:
            g = groups.setdefault(src.group, {"name": src.group, "regulators": [], "sources": []})
            if src.regulator not in g["regulators"]:
                g["regulators"].append(src.regulator)
            g["sources"].append({"id": src.id, "name": src.name, "regulator": src.regulator,
                                 "on": src.id in enabled, "highVolume": not src.enabled_by_default,
                                 "homepage": src.homepage, "note": getattr(src, "note", "")})
        last = self._last_run_info()
        return {
            "version": __version__, "groups": list(groups.values()), "pdfRegulators": s.pdf_regulators,
            "fileTabs": FILE_TABS, "statuses": STATUS_CHOICES,
            "settings": {"outputDir": s.output_dir, "days": s.days, "theme": s.theme, "palette": s.palette, "practice": s.practice, "autoCheck": s.auto_check,
                         "autoTime": s.auto_time, "autoWeekday": s.auto_weekday, "trayOnClose": s.tray_on_close,
                         "notify": s.notify, "checkUpdates": s.check_updates, "startWithWindows": self._autostart(),
                         "watchTerms": s.watch_terms},
            "schedule": self._schedule_text(), "lastRun": last, "today": date.today().isoformat(),
            "fyStart": background.fy_start(date.today()).isoformat(), "areas": list(area_order(s.practice)),
        }

    def today(self) -> str:
        return date.today().isoformat()

    def _autostart(self) -> bool:
        try:
            return background.autostart_enabled()
        except Exception:  # noqa: BLE001
            return False

    def _last_run_info(self):
        db = self._out() / "history.db"
        if not db.exists():
            return None
        st = Store(db)
        try:
            uids, since, ts = st.last_run()
            if not ts:  # only clients so far
                return None
            return {"at": ts, "since": since.isoformat() if since else None, "count": len(uids)}
        finally:
            st.close()

    # ---------- window chrome ----------
    def _is_dark(self) -> bool:
        t = self._s.theme
        if t in ("light", "dark"):
            return t == "dark"
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
                return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
        except OSError:
            return False

    def _titlebar(self):
        """Match the native title bar to the app theme (Windows 10 2004+ / 11)."""
        try:
            hwnd = self._window.native.Handle.ToInt64()
            val = ctypes.c_int(1 if self._is_dark() else 0)
            for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new, old id)
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(hwnd), attr, ctypes.byref(val), 4) == 0:
                    break
        except Exception:  # noqa: BLE001 - cosmetic only
            pass

    # ---------- settings ----------
    @_writes
    def save_selection(self, enabled: list[str], pdf_regulators: list[str]):
        self._keep_settings(enabled=enabled, pdf_regulators=pdf_regulators, known_ids=list(self._by_id))
        return True

    def _keep_settings(self, **new):
        """Change settings and save them. If they can't be saved, the old ones stay in use, as the page then shows."""
        was = {k: getattr(self._s, k) for k in new}
        self._s.__dict__.update(new)
        try:
            self._s.save()
        except OSError:
            self._s.__dict__.update(was)
            raise

    @_writes
    def set_setting(self, key: str, value):
        s = self._s
        mapping = {"outputDir": "output_dir", "theme": "theme", "autoCheck": "auto_check", "autoTime": "auto_time",
                   "autoWeekday": "auto_weekday", "trayOnClose": "tray_on_close", "notify": "notify",
                   "checkUpdates": "check_updates", "days": "days"}
        if key == "watchTerms":
            terms, dropped = watch.clean_terms(value)
            self._keep_settings(watch_terms=terms)
        elif key == "startWithWindows":
            background.set_autostart(bool(value))
        elif key == "palette" and value in THEMES or key == "practice" and value in PRACTICES:
            self._keep_settings(**{key: value})
        elif key in mapping:
            new = {mapping[key]: value}
            if key == "autoCheck" and value != "off" and not s.last_auto_run:
                new["last_auto_run"] = datetime.now().isoformat(timespec="seconds")  # don't fire the moment it's enabled
            self._keep_settings(**new)
        if key == "theme":
            self._titlebar()
        if s.auto_check != "off" or key == "startWithWindows" and value:
            self._ensure_tray()
        if self._tray:
            self._tray.refresh()
        return {"schedule": self._schedule_text(), **({"watchTerms": s.watch_terms, "dropped": dropped} if key == "watchTerms" else {})}

    def pick_folder(self):
        """A folder the user chose, and what is in it. Nothing changes until use_folder()."""
        res = self._window.create_file_dialog(webview.FileDialog.FOLDER, directory=self._s.output_dir)
        if not res:
            return None
        new = Path(res[0])
        return {"path": str(new), "old": str(self._out()), "same": new.resolve() == self._out().resolve(),
                "there": (new / "history.db").exists(), "here": (self._out() / "history.db").exists()}

    # ---------- fetch ----------
    def fetch(self, since_iso: str, auto: bool = False, asked: bool = True):
        """auto: a background check (notifies through the tray). asked: a person started it just now."""
        ids = sorted(self._enabled())
        if not ids:
            self._emit("fetch:error", "No sources are switched on. Turn some on under Sources.")
            return False
        try:
            since = _day(since_iso, "From", latest=date.today())
        except ValueError as e:
            self._emit("fetch:error", str(e))
            return False
        with self._run_lock:  # the scheduler, the tray and the page can all ask at the same moment
            if self._running:
                return False
            self._running, self._cancel = True, False
        total = len(ids)
        state = {"done": 0}

        def progress(msg: str):
            m = msg.strip()
            if m.startswith(("OK ", "FAIL ")):
                state["done"] += 1
                self._emit("fetch:progress", {"phase": "sources", "done": state["done"], "total": total, "line": m})
            elif m.startswith(("PDFs:", "Downloading PDFs", "Indexing", "Writing Excel")) or "PDFs" in m:
                self._emit("fetch:progress", {"phase": "finishing", "done": state["done"], "total": total, "line": m})

        def work():
            try:
                res = run(since, ids, self._s.pdf_regulators, self._out(), progress=progress,
                          cancel=lambda: self._cancel)
                failed = res.all_failed and not self._cancel
                summary, watched, shown, noise = self._new_summary(res.new_count)
                payload = {"new": shown, "newHidden": noise, "total": res.total_in_period, "pdfs": res.pdfs_saved,
                           "failures": res.failures, "tracker": str(res.tracker),
                           "trackerCopy": res.tracker.name != TRACKER_NAME, "stopped": self._cancel,
                           "auto": auto, "summary": summary, "watch": watched, "allFailed": res.all_failed,
                           "trackerBackup": Path(res.tracker_backup).name if res.tracker_backup else ""}
                stopped_by_user = self._cancel and not self._quitting
                if failed:
                    if auto:
                        self._auto_failed(asked)
                elif (not self._cancel and (auto or self._attempts.count)) or (auto and stopped_by_user):
                    # Settled: a check that got through, one by hand after checks that failed, or a check the user
                    # stopped (it must not start again by itself). Not one cut short by quitting.
                    self._s.last_auto_run = datetime.now().isoformat(timespec="seconds")
                    self._s.save()
                    self._attempts.clear()
                if auto and shown:
                    self._notify("Notified", summary)
                self._emit("fetch:done", payload)
            except Exception as e:  # noqa: BLE001
                log.exception("fetch failed")
                if auto and not self._quitting:
                    self._auto_failed(asked)
                self._emit("fetch:error", f"{type(e).__name__}: {e}")
            finally:
                self._running = False

        threading.Thread(target=work, daemon=True).start()
        return True

    def cancel(self):
        self._cancel = True
        return True

    def _notify(self, title: str, msg: str):
        if self._s.notify:
            self._ensure_tray()
            if self._tray:
                self._tray.notify(title, msg)

    def _new_summary(self, n: int) -> tuple[str, int, int, int]:
        """(one-line summary of the last fetch, watchlist entries first; new entries on the watchlist, new entries the
        register shows, new events and notices it hides). `n` counts every source's copy, so it is only a fallback."""
        if not n:
            return "Nothing new.", 0, 0, 0
        text = f"{n} new update{'s' if n != 1 else ''}"
        try:
            st = self._store()
            try:
                cat = self._catalog(st)
            finally:
                st.close()
            every = [r for r in cat.rows if cat.is_new(r)]
            new = [r for r in every if r["uid"] in cat.watch or not set(r["tags"]) & set(NOISE)]  # as results() shows them
            noise = len(every) - len(new)
            if not new:
                return "Only events and notices are new.", 0, 0, noise
            text = f"{len(new)} new update{'s' if len(new) != 1 else ''}"
            c = Counter(r["regulator"] for r in new)
            text += ": " + ", ".join(f"{k} {v}" for k, v in c.most_common(4)) if c else ""
            hits = [r for r in new if r["uid"] in cat.watch]  # enforcement news naming a client counts too
            if hits:
                hits.sort(key=lambda r: r["date"] or date.min, reverse=True)
                t = hits[0]["title"]
                more = f" and {len(hits) - 1} more" if len(hits) > 1 else ""
                text = f"On your watchlist: {t if len(t) <= 110 else t[:109].rstrip() + '…'}{more}. {text}"
            return text, len(hits), len(new), noise
        except Exception:  # noqa: BLE001
            log.exception("summary failed")
            return text, 0, n, 0

    # ---------- register ----------
    def _store(self) -> Store | None:
        """The history, or None before the first fetch. The caller closes it."""
        db = self._out() / "history.db"
        return Store(db) if db.exists() else None

    def _catalog(self, st: Store) -> _Catalog:
        """Tagging, merging duplicates and matching are slow at a few thousand rows and only change with a fetch,
        the rules or the watchlist, so they are kept between calls (results() runs on every search keystroke)."""
        from .dedupe import merge_duplicates
        from .tagger import Tagger, ensure_rules
        db, rules = self._out() / "history.db", ensure_rules(self._out())
        terms, _ = watch.clean_terms(self._s.watch_terms)
        with self._cat_lock:
            last_uids, _, last_ts = st.last_run()
            size = st.db.execute("SELECT COUNT(*), MAX(first_seen), SUM(local_pdf<>'') FROM items").fetchone()
            try:
                indexed = st.db.execute("SELECT COUNT(*), MAX(indexed_at) FROM pdf_text").fetchone()
            except sqlite3.OperationalError:  # no PDF has been indexed yet
                indexed = (0, None)
            key = (str(db), last_ts, size, indexed, rules.stat().st_mtime_ns, tuple(terms))
            if self._cat is None or self._cat.key != key:
                rows = merge_duplicates(Tagger(rules).retag(st.all_rows()))
                due = {r["uid"]: duedates.suggest(r["title"], r["date"]) for r in rows}
                self._cat = _Catalog(key, rows, {u: r for r in rows for u in _members(r)}, last_uids, last_ts,
                                     watch.match_rows(rows, terms, db), {u: d.isoformat() for u, d in due.items() if d})
            return self._cat

    def _user_cols(self, st: Store) -> dict[str, dict]:
        migrate_tracker(self._out())
        return merged(st, self._out() / TRACKER_NAME)

    def _source_name(self, sid: str) -> str:
        return self._by_id[sid].name if sid in self._by_id else sid

    @staticmethod
    def _suggested(r: dict, cat: _Catalog, dismissed: dict[str, str]) -> str:
        """The deadline read from the title, unless that very date was turned down."""
        d = cat.suggested.get(r["uid"], "")
        return "" if any(dismissed.get(m) == d for m in _members(r)) else d

    def _row(self, r: dict, cat: _Catalog, u: dict[str, str], suggested: str, snippet: str = "") -> dict:
        """One entry as the page sees it."""
        return {
            "uid": r["uid"], "date": r["date"].isoformat() if r["date"] else None, "regulator": r["regulator"],
            "type": r["doc_type"], "ref": r["ref_no"], "title": r["title"], "url": r["url"],
            "pdf": bool(r.get("pdf_url")) or bool(r.get("local_pdf") and Path(r["local_pdf"]).exists()),
            "tags": [t for t in r["tags"] if t != "Posted late"], "late": "Posted late" in r["tags"],
            "new": cat.is_new(r),
            "status": u["Status"], "owner": u["Owner"], "due": u["Due"], "notes": u["Notes"],
            "suggestedDue": suggested, "watch": cat.watch.get(r["uid"], []),
            "source": self._source_name(r["source_id"]),
            "also": [{"regulator": a.get("regulator", ""), "source": self._source_name(a.get("source_id", "")),
                      "url": a.get("pdf_url") or a.get("url", "")} for a in r.get("also", [])],
            "snippet": snippet,
        }

    def _search(self, q: str) -> dict[str, str]:
        """{uid: snippet} for a full-text query; the snippet is "" when only the title matched."""
        try:
            from .search import PdfIndex
            idx = PdfIndex(self._out() / "history.db")
            try:
                return {h["uid"]: h.get("snippet", "") if h.get("in_pdf") else "" for h in idx.search(q, limit=1000)}
            finally:
                idx.close()
        except Exception:  # noqa: BLE001 - search index optional
            return {}

    def results(self, q: str = "", regulator: str = "", topic: str = "", scope: str = "run", show_noise: bool = False,
                status: str = "", owner: str = "", watch_only: bool = False):
        st = self._store()
        if not st:
            return {"rows": [], "regulators": [], "topics": [], "hasHistory": False, "hidden": 0, "lastRunCount": 0,
                    "owners": [], "counts": dict.fromkeys(("all", "open", "action", "noted", "irrelevant", "watch"), 0)}
        try:
            cat, user, dismissed = self._catalog(st), self._user_cols(st), st.dismissed_due()
        finally:
            st.close()
        rows, q = cat.rows, q.strip()
        regs = sorted({r["regulator"] for r in rows})
        topics = sorted({t for r in rows for t in r["tags"] if t != "Posted late"})
        mine = {r["uid"]: combined(_members(r), user) for r in rows}
        owners = {}
        for u in mine.values():
            if u["Owner"]:
                owners.setdefault(u["Owner"].casefold(), u["Owner"])

        if scope == "run" and cat.last_uids:
            rows = [r for r in rows if any(u in cat.last_uids for u in _members(r))]
        if regulator:
            rows = [r for r in rows if r["regulator"] == regulator]
        if topic:
            rows = [r for r in rows if topic in r["tags"]]
        if owner:
            rows = [r for r in rows if mine[r["uid"]]["Owner"].casefold() == owner.strip().casefold()]
        hidden = 0
        if not show_noise and not topic and not q:
            keep = [r for r in rows if r["uid"] in cat.watch or not set(r["tags"]) & set(NOISE)]
            hidden, rows = len(rows) - len(keep), keep
        snippets = self._search(q) if q else {}
        if q:
            ql = q.lower()
            rows = [r for r in rows if any(u in snippets for u in _members(r)) or ql in f"{r['title']} {r['ref_no']}".lower()]

        by_status = Counter(mine[r["uid"]]["Status"] for r in rows)
        counts = {"all": len(rows), "open": sum(by_status[s] for s in OPEN), "action": by_status[ACTION],
                  "noted": by_status[NOTED], "irrelevant": by_status[IRRELEVANT],
                  "watch": sum(r["uid"] in cat.watch for r in rows)}
        if status:
            want = OPEN if status == "open" else (status,)
            rows = [r for r in rows if mine[r["uid"]]["Status"] in want]
        if watch_only:
            rows = [r for r in rows if r["uid"] in cat.watch]
        out = [self._row(r, cat, mine[r["uid"]], self._suggested(r, cat, dismissed),
                         next((snippets[m] for m in _members(r) if snippets.get(m)), ""))
               for r in rows]
        out.sort(key=lambda r: (r["date"] or "", r["new"]), reverse=True)
        return {"rows": out, "regulators": regs, "topics": topics, "hasHistory": bool(cat.rows), "hidden": hidden,
                "lastRunCount": len(cat.last_uids), "counts": counts,
                "owners": sorted(owners.values(), key=str.casefold)}

    def deadlines(self):
        """Entries with a due date that still need work, and dates read from titles that nobody has accepted yet."""
        st = self._store()
        if not st:
            return {"rows": [], "suggested": []}
        try:
            cat, user, dismissed = self._catalog(st), self._user_cols(st), st.dismissed_due()
        finally:
            st.close()
        due, suggested, now = [], [], self.today()
        for r in cat.rows:
            u = combined(_members(r), user)
            if u["Status"] in CLOSED:
                continue
            if u["Due"]:
                due.append(self._row(r, cat, u, self._suggested(r, cat, dismissed)))
            elif (d := self._suggested(r, cat, dismissed)) >= now and (
                    r["uid"] in cat.watch or not set(r["tags"]) & set(NOISE)):
                suggested.append(self._row(r, cat, u, d))
        due.sort(key=lambda r: r["due"])
        suggested.sort(key=lambda r: r["suggestedDue"])
        return {"rows": due, "suggested": suggested}

    def _save(self, uids: list[str], changes: dict, notes_base: str | None = None) -> str | None:
        """Write changes (status / owner / notes / due) for each entry, and for any other copy of the same document
        that already carries a stamp: otherwise clearing a field here would only uncover the copy's value.
        Returns the note that was saved instead, when it had to be joined with one the page hadn't seen."""
        st = self._store()
        if not st or not changes:
            return None
        joined = None
        try:
            cat, user = self._catalog(st), self._user_cols(st)
            targets = set(uids)
            for uid in uids:
                for m in _members(cat.member.get(uid, {"uid": uid})):
                    if any((user.get(m) or {}).values()):
                        targets.add(m)
            if notes_base is not None and "notes" in changes:
                stored = combined(_members(cat.member.get(uids[0], {"uid": uids[0]})), user)["Notes"]
                if _plain(stored) not in (_plain(notes_base), _plain(changes["notes"])):
                    joined = changes["notes"] = _join(stored, changes["notes"])
            st.set_user_meta_many(sorted(targets), **changes)
        finally:
            st.close()
        return joined

    @staticmethod
    def _clean_changes(status=None, owner=None, notes=None, due=None) -> dict:
        """Only what is valid; a status or date the app doesn't know leaves the stored value alone."""
        out = {"status": status if status == "" or status in STATUS_CHOICES else None,
               "owner": owner.strip() if isinstance(owner, str) else None,
               "notes": notes.strip() if isinstance(notes, str) else None, "due": _iso_or_none(due)}
        return {k: v for k, v in out.items() if v is not None}

    @_writes
    def save_meta(self, uid: str, status: str | None, owner: str | None, notes: str | None, due: str | None = None,
                  notes_base: str | None = None):
        """None for any of them leaves the stored value alone; "" clears it. due is an ISO date. notes_base: the note the
        edit started from. If the stored one has changed since (in Excel, say), both are kept: {"notes": <joined>}."""
        joined = self._save([uid], self._clean_changes(status, owner, notes, due), notes_base)
        return True if joined is None else {"notes": joined}

    @_writes
    def save_meta_bulk(self, uids: list[str], changes: dict):
        """changes: any of {status, owner, due}; what is missing or None stays as it is on each entry."""
        self._save(list(uids), self._clean_changes(**{k: changes[k] for k in ("status", "owner", "due") if k in changes}))
        return True

    @_writes
    def dismiss_suggestion(self, uids: list[str], on: bool = True):
        """Turn down the dates suggested for these entries (on=False: bring them back). A different date, should the
        regulator change the title, is suggested again."""
        st = self._store()
        if not st:
            return True
        try:
            cat = self._catalog(st)
            dates = {}
            for uid in uids:
                r = cat.member.get(uid)
                if r:
                    dates.update(dict.fromkeys(_members(r), cat.suggested.get(r["uid"], "")))
            st.set_dismissed_due(list(dates), dates if on else None)
        finally:
            st.close()
        return True

    def share_text(self, uids: list[str]) -> str:
        """Entries as plain text for an email or a WhatsApp message. The team's notes and owner stay out of it."""
        st = self._store()
        if not st:
            return ""
        try:
            cat, user = self._catalog(st), self._user_cols(st)
        finally:
            st.close()
        blocks, seen = [], set()
        for uid in uids:
            r = cat.member.get(uid)
            if not r or r["uid"] in seen:
                continue
            seen.add(r["uid"])
            due = combined(_members(r), user)["Due"]
            day = f"{r['date'].day} {r['date']:%b %Y}" if r["date"] else ""
            kind = " ".join(x for x in (r["regulator"], r["doc_type"]) if x)
            lines = [r["title"], ", ".join(x for x in (kind, r["ref_no"], day) if x)]
            if due:
                d = date.fromisoformat(due)
                lines.append(f"Due: {d.day} {d:%b %Y}")
            lines.append(r.get("pdf_url") or r["url"])
            blocks.append([x for x in lines if x])
        if len(blocks) == 1:
            return "\n".join(blocks[0])
        return "\n\n".join("\n".join([f"{n}. {b[0]}", *b[1:]]) for n, b in enumerate(blocks, 1))

    def source_health(self):
        """How each source did when it was last checked. "partial": some of its pages failed, the rest was kept."""
        st = self._store()
        try:
            states = st.source_state() if st else {}
        finally:
            if st:
                st.close()
        out = {}
        for sid in self._by_id:
            s = states.get(sid) or {}
            ok, err = s.get("last_ok") or "", s.get("last_error_at") or ""
            failing = bool(err) and err > ok
            state = "partial" if s.get("partial") else "error" if failing else "ok" if ok else "never"
            out[sid] = {"state": state, "lastOk": ok,
                        "lastError": s.get("last_error") or "" if state in ("partial", "error") else "", "lastErrorAt": err,
                        "lastItem": s.get("last_item_date") or "", "count": s.get("last_count") or 0}
        return out

    # ---------- open things ----------
    def open_url(self, url: str):
        if url and url.startswith(("http://", "https://")):
            webbrowser.open(url)
        return True

    def open_pdf(self, uid: str):
        st = self._store()
        if not st:
            return False
        try:
            r = self._catalog(st).member.get(uid)
        finally:
            st.close()
        if not r:
            return False
        if r.get("local_pdf") and Path(r["local_pdf"]).exists():
            os.startfile(r["local_pdf"])  # noqa: S606 - user's own downloaded file
        elif r.get("pdf_url"):
            webbrowser.open(r["pdf_url"])
        return True

    def open_tracker(self):
        p = self._out() / TRACKER_NAME
        if not p.exists():
            return False
        try:
            p = rewrite_tracker(self._out()) or p  # fold in Status/Notes edited in the app
        except Exception:  # noqa: BLE001
            pass
        os.startfile(str(p))  # noqa: S606
        return True

    def open_folder(self):
        self._out().mkdir(parents=True, exist_ok=True)
        os.startfile(str(self._out()))  # noqa: S606
        return True

    # ---------- digest ----------
    def digest_preview(self, since_iso: str, until_iso: str, regulators: list[str] | None = None, only: str = "all"):
        """What make_digest would put in the PDF, as counts; with "error" when the dates can't be right."""
        none = {"total": 0, "key": 0, "deadlines": 0, "topics": []}
        try:
            since, until = _day(since_iso, "start", latest=date.today()), _day(until_iso, "end")
        except ValueError as e:
            return {**none, "error": str(e)}
        st = self._store()
        if not st:
            return none
        from .digest import preview
        from .tagger import ensure_rules
        try:
            rows, user_cols = st.all_rows(), self._user_cols(st)
        finally:
            st.close()
        return preview(rows, since, until, regulators or None, only, user_cols, ensure_rules(self._out()))

    def make_digest(self, since_iso: str, until_iso: str, title: str, subtitle: str, regulators: list[str],
                    only: str = "all", notes: bool = False):
        db = self._out() / "history.db"
        if not db.exists():
            return {"ok": False, "error": "Fetch updates first, then create a digest."}
        try:
            since, until = _day(since_iso, "start", latest=date.today()), _day(until_iso, "end")
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        name = f"Notified Digest {since:%d %b} - {until:%d %b %Y}.pdf"
        res = self._window.create_file_dialog(webview.FileDialog.SAVE, directory=str(self._out()), save_filename=name,
                                             file_types=("PDF (*.pdf)",))
        if not res:
            return {"ok": False, "cancelled": True}
        path = Path(res if isinstance(res, str) else res[0])
        if path.suffix.lower() != ".pdf":
            path = path.with_suffix(".pdf")
        try:
            from .digest import build_digest
            from .tagger import ensure_rules
            st = Store(db)
            try:
                rows, user_cols = st.all_rows(), self._user_cols(st)
            finally:
                st.close()
            with self._writing():
                out = build_digest(rows, since, until, path, title=title or "Regulatory Update", subtitle=subtitle or "",
                                   include_regulators=regulators or None, user_cols=user_cols, only=only, notes=bool(notes),
                                   rules_file=ensure_rules(self._out()))
            self._show_file(out)
            return {"ok": True, "path": str(out)}
        except PermissionError:
            log.exception("digest failed")
            return {"ok": False, "error": f"{path.name} can't be written. Close it if it is open in another program, or save it under another name."}
        except Exception as e:  # noqa: BLE001
            log.exception("digest failed")
            return {"ok": False, "error": f"{type(e).__name__}: {e}"}

    # ---------- app updates ----------
    def check_update(self):
        if not self._s.check_updates:
            return None
        self._release = updater.latest()
        r = self._release
        return {"version": r.version, "page": r.page, "canDownload": bool(r.exe_url)} if r else None

    def download_update(self):
        if not self._release:
            return {"ok": False}
        try:
            dest = updater.download(self._release, Path(os.environ.get("USERPROFILE", Path.home())) / "Downloads")
            subprocess.Popen(["explorer", "/select,", str(dest)])
            return {"ok": True, "path": str(dest)}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e)}

    # ---------- tray & schedule ----------
    def _last_auto(self) -> datetime | None:
        try:
            last = datetime.fromisoformat(self._s.last_auto_run)
        except ValueError:  # never ran, or a hand-edited settings file
            return None
        return last if last <= datetime.now() else None  # the clock was wrong then

    def _next_due(self) -> datetime | None:
        s = self._s
        return background.next_due(s.auto_check, s.auto_time, s.auto_weekday, self._last_auto())

    def _schedule_text(self) -> str:
        nd, now = self._next_due(), datetime.now()
        if not nd:
            return "Automatic checks are off"
        if nd > now:
            return f"Next check {nd:%a %d %b at %H:%M}"
        if not self._enabled():
            return "No sources are switched on"
        retry = self._attempts.next_try(self._s.auto_time, now)
        if self._running or retry <= now:
            return "Checking now" if self._running else "A check is due now"
        if self._attempts.used_up(self._s.auto_time, now):
            return f"Today's check didn't get through. Next try {retry:%a %d %b at %H:%M}"
        return f"The last check didn't get through. Trying again at {retry:%H:%M}"

    def _auto_failed(self, asked: bool):
        """No site answered (usually the PC has just woken and has no network yet), or the run broke."""
        now = datetime.now()
        if asked:
            self._notify("Couldn't check for updates", "None of the sites could be reached. Check the internet connection.")
            return
        self._attempts.failed(now)
        if self._attempts.used_up(self._s.auto_time, now) and self._attempts.tell_once():
            retry = self._attempts.next_try(self._s.auto_time, now)
            self._notify("Today's check didn't get through",
                         f"None of the sites could be reached. Notified will try again on {retry:%A at %H:%M}. "
                         "To check sooner, open Notified and fetch updates.")

    def _ensure_tray(self):
        if self._tray is None:
            try:
                self._tray = background.Tray(post=self._tray_action, status=self._schedule_text)
            except Exception:  # noqa: BLE001
                self._tray = None

    def _tray_action(self, action: str):
        if action == "show" and self._window:
            self._window.show()
            self._unminimise()
        elif action == "check":
            self._scheduled_fetch(asked=True)
        elif action == "quit":
            self._leave()

    def _unminimise(self):
        """restore() would also shrink a maximised window."""
        try:
            hwnd = ctypes.c_void_p(self._window.native.Handle.ToInt64())
            if ctypes.windll.user32.IsIconic(hwnd):
                ctypes.windll.user32.ShowWindow(hwnd, 9)   # SW_RESTORE: back to maximised if it was that before
        except AttributeError:   # not on Windows
            self._window.restore()

    def _heed_shutdown(self):
        """Closing the window may hide it or wait for a note to be saved, which Windows takes as "don't shut down".
        This runs after on_closing and lets Windows go ahead."""
        def closing(sender, args):
            if str(args.CloseReason) == "WindowsShutDown":
                args.Cancel = False
        try:
            self._window.native.FormClosing += closing
        except AttributeError:   # not on Windows
            pass

    def _scheduled_fetch(self, asked: bool = False):
        s, last = self._s, self._last_auto()
        since = (last.date() - timedelta(days=2)) if last else date.today() - timedelta(days=s.days if s.days > 0 else 7)
        if self.fetch(since.isoformat(), auto=True, asked=asked):
            self._emit("fetch:started", {"auto": True, "since": since.isoformat()})

    def _tick(self):
        """Start the scheduled check when it is due. The attempt is counted before anything can go wrong, so
        neither an error here nor one inside the run can hit every site again a minute later."""
        nd, now, at = self._next_due(), datetime.now(), self._s.auto_time
        if nd and nd <= now and not self._running and self._enabled() and self._attempts.next_try(at, now) <= now:
            self._attempts.start(at, now)
            self._scheduled_fetch()

    def scheduler_loop(self):
        while not self._quitting:
            try:
                self._tick()
                if self._tray:
                    self._tray.refresh()
            except Exception:  # noqa: BLE001
                log.exception("scheduler tick")
            for _ in range(60):
                if self._quitting:
                    return
                threading.Event().wait(1)

    def on_closing(self):
        """Window X: hide to tray when background checks are on, else quit."""
        if self._quitting:
            return True
        s = self._s
        if s.tray_on_close or s.auto_check != "off":
            self._ensure_tray()
            if self._tray:
                self._window.hide()
                if not getattr(self, "_hinted", False):
                    self._tray.notify("Notified is still running", "It keeps checking on schedule. Right-click the tray icon to quit.")
                    self._hinted = True
                return False  # cancel the close
        self._cancel = True
        if not self._leaving:
            threading.Thread(target=self._leave, daemon=True).start()
        return False   # _leave() closes it

    def _leave(self):
        """Quit, once the note being typed is saved. The page can't send it any more when the window has gone."""
        self._leaving = True
        try:
            self._window.hide()
            ask = threading.Thread(target=lambda: self._window.evaluate_js("flushDraft()"), daemon=True)
            ask.start()
            ask.join(2)   # a page that hangs must not keep the app open
        except Exception:  # noqa: BLE001 - no window (any more)
            log.exception("saving before closing")
        self._saved(time.monotonic())
        self.quit()

    def _saved(self, t: float, save_grace: float = 35.0):
        """Wait for what is being saved, and first 0.3 s for the page's call to arrive."""
        while time.monotonic() - t < 0.3 or self._saves and time.monotonic() - t < save_grace:
            time.sleep(0.02)

    def finish(self, grace: float = 5.0, save_grace: float = 35.0):
        """The window is gone: let what is being saved be saved, and a fetch finish what it is writing. The caller then
        ends the process outright, as Python would otherwise first wait for every source still being read, holding the
        instance lock. A fetch can be cut off safely (the history is transactional, the tracker is swapped in whole);
        somebody's note can't, so that gets longer than the 30 s the database may take to become free."""
        self._quitting = self._cancel = True
        t = time.monotonic()
        self._saved(t, save_grace)
        while self._running and time.monotonic() - t < grace:
            time.sleep(0.02)

    def quit(self):
        self._quitting = self._cancel = True
        if self._tray:
            self._tray.stop()
        if self._window:
            self._window.destroy()


def _screen() -> tuple[int, int] | None:
    """The main screen without the taskbar, in the units windows are sized in (at 125 % a 1366 px screen is 1093 wide)."""
    try:
        area = (ctypes.c_long * 4)()
        if not ctypes.windll.user32.SystemParametersInfoW(0x30, 0, area, 0):   # SPI_GETWORKAREA
            return None
        scale = ctypes.windll.user32.GetDpiForSystem() / 96
        return int((area[2] - area[0]) / scale), int((area[3] - area[1]) / scale)
    except (AttributeError, OSError):   # not on Windows, or before Windows 10
        return None


def _window_size(screen: tuple[int, int] | None) -> dict:
    """1240 x 820, or the whole screen when that is smaller, as on many laptops."""
    w, h = screen or (1240, 820)
    return {"width": min(1240, w), "height": min(820, h), "min_size": (min(980, w), min(640, h)), "maximized": w < 1240 or h < 820}


def main(start_hidden: bool = False):
    instance = background.single_instance(__version__, config_dir() / "running.txt", show=not start_hidden)
    if instance is None:
        return  # Notified is already open (or in the tray) and has been asked to show itself
    if not background.old_copy_gone():
        return
    try:  # own taskbar identity so Windows shows Notified's icon
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Notified.Desktop")
    except Exception:  # noqa: BLE001
        pass
    api = Api()
    try:  # keep "start with Windows" pointing at this copy (e.g. after downloading an update elsewhere)
        if background.autostart_enabled():
            background.set_autostart(True)
    except Exception:  # noqa: BLE001
        pass
    bg = THEMES.get(api._s.palette, THEMES["ink"])[api._is_dark()]   # so that the window doesn't flash in another colour
    win = webview.create_window("Notified", url=str(resource("web/index.html")), js_api=api,
                                **_window_size(_screen()), background_color=bg, hidden=start_hidden, text_select=True)
    api._window = win
    win.events.closing += api.on_closing
    win.events.before_show += api._heed_shutdown
    win.events.shown += api._titlebar
    if start_hidden:
        api._ensure_tray()
    threading.Thread(target=api.scheduler_loop, daemon=True).start()
    threading.Thread(target=background.clear_unpacked, daemon=True).start()
    instance.listen(api._tray_action)
    webview.start(gui="edgechromium", icon=str(resource("assets/notified.ico")), private_mode=True)
    api.finish()
    logging.shutdown()
    os._exit(0)
