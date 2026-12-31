"""Status / Owner / Due / Notes can be edited in two places: the Excel tracker and the app. The database is the truth.

What each tracker cell held when the app last read or wrote the file is remembered per sheet (Store.tracker_seen), so a
cell that differs from that was edited in Excel, and is copied into the database; a cell that doesn't is left alone,
however recently the file was saved. If the app changed the same value meanwhile, the later edit wins."""
from __future__ import annotations

import logging
import threading
from datetime import datetime
from pathlib import Path

from .excel import STATUS_CHOICES, USER_COLS, is_iso, norm, read_sheets, signature
from .store import META_COLS, Store

log = logging.getLogger("notified")
TO_REVIEW, ACTION = STATUS_CHOICES[:2]
_lock = threading.Lock()
_unreadable: dict[str, str] = {}  # path -> signature of a version that could not be read (don't retry on every search)


def merged(store: Store, tracker: Path) -> dict[str, dict[str, str]]:
    """{uid: {Status, Owner, Notes, Due}}, all strings, after taking in anything edited in the tracker since last time.
    The file is only opened when it has changed, so this is cheap to call often."""
    sync_all(store, tracker)
    return {u: {c: m[c] for c in USER_COLS} for u, m in store.user_meta().items()}


def combined(uids: list[str], user: dict[str, dict]) -> dict[str, str]:
    """The values of one document reported by several sources (main entry first): the first real value of each column
    (action needed before any other status), and every distinct note. For display; settle() decides for good."""
    vals = [user[u] for u in uids if user.get(u)]
    out = {c: next((v[c] for v in vals if v.get(c) and v[c] != TO_REVIEW), "") for c in USER_COLS}
    if any(v.get("Status") == ACTION for v in vals):
        out["Status"] = ACTION
    if not out["Status"] and any(v.get("Status") == TO_REVIEW for v in vals):
        out["Status"] = TO_REVIEW
    out["Notes"] = _join_all([v.get("Notes") or "" for v in vals])
    return out


def settle(uids: list[str], meta: dict[str, dict], stamps: dict[str, dict]) -> tuple[dict[str, str], str]:
    """(values, time of the last edit) for entries now known to be one document: the later stamp counts, except that
    action needed is never closed by it. What is dropped goes to Notes, as it is about to be overwritten."""
    out, dropped = combined(uids, meta), []
    for c in ("Status", "Owner", "Due"):
        vals = [meta[u][c] for u in sorted((u for u in uids if u in meta), key=lambda u: stamps[u][c])]
        if any(v and v != TO_REVIEW for v in vals):
            out[c], lost = _pick(c, [v for v in vals if v])
            dropped += [f"{c} on another copy: {v}" for v in lost]
    out["Notes"] = _join_all([out["Notes"], *dropped])
    return out, max(t for u in uids for t in stamps.get(u, {}).values())


def _pick(c: str, vals: list[str]) -> tuple[str, list[str]]:
    """(the value that counts, the other real ones) of a column's values, latest last."""
    real = [v for v in vals if v and v != TO_REVIEW]
    best = ACTION if c == "Status" and ACTION in real else real[-1] if real else vals[-1] if vals else ""
    return best, [v for v in dict.fromkeys(real) if v != best]


def sync_all(store: Store, tracker: Path) -> bool:
    """Take in edits from the tracker and from copies of it. False if the tracker itself couldn't be read."""
    for name in store.tracker_files():
        if name != tracker.name:
            try:
                sync(store, tracker.with_name(name))
            except OSError:
                pass
    return sync(store, tracker)


def sync(store: Store, path: Path) -> bool:
    """Copy edits made in one tracker file into the database. False if the file is there but can't be read."""
    if not path.exists():
        return True
    sig = signature(path)
    if _seen_sig(store, path) == sig:
        return True
    with _lock:
        for _ in range(3):  # again if Excel saves it while we are reading
            sig = signature(path)
            seen = _seen_sig(store, path)
            if seen == sig:
                return True  # another thread took it in while we waited
            if _unreadable.get(str(path)) == sig:
                return False
            mtime = path.stat().st_mtime if path.exists() else 0.0
            try:
                sheets = read_sheets(path)
            except OSError as e:  # in use or offline: may well work next time
                log.warning("tracker not readable now: %s", e)
                return False
            except Exception as e:  # noqa: BLE001 - damaged, password-protected or not a tracker
                log.warning("tracker unreadable: %s: %s", type(e).__name__, e)
                if signature(path) == sig:
                    _unreadable[str(path)] = sig
                    return False
                continue
            if signature(path) == sig and _apply(store, path.name, sheets, sig, mtime, seen):
                return True
    return False


def _seen_sig(store: Store, path: Path) -> str:
    f = store.tracker_file(path.name)
    return f["sig"] if f else ""


def _apply(store: Store, name: str, sheets: dict, sig: str, mtime: float, seen_sig: str) -> bool:
    db = store.db
    db.commit()
    db.execute("BEGIN IMMEDIATE")
    try:
        last = store.tracker_file(name)
        if (last["sig"] if last else "") != seen_sig:  # another process got here first: look again
            db.rollback()
            return False
        # an older version of the file put back (from a backup, say) is not a set of new edits
        put_back = bool(last and mtime < last["mtime"] - 2)
        seen = {} if put_back else store.tracker_seen(name)
        meta, stamps = store.user_meta(), store.meta_stamps()
        when = datetime.fromtimestamp(mtime)
        # by document, not by row: a later fetch may have merged rows that this file still shows apart
        docs: dict[tuple[str, ...], dict[str, list[tuple[str, dict]]]] = {}
        for sheet, rows in sheets.items():  # the latest-fetch sheet comes last: it wins if both were edited
            for uid, vals in rows.items():
                before = seen.get((sheet, uid))
                if last is None or (any(vals.values()) if before is None else
                                    any(v != norm(before[c]) for c, v in vals.items())):
                    docs.setdefault(tuple(sorted(store.group(uid))), {})
        for group in docs:
            docs[group] = {u: [(s, sheets[s][u]) for s in sheets if u in sheets[s]] for u in group}
        for group, found in docs.items():
            now = combined(list(group), meta)
            at = next((stamps[u] for u in group if u in stamps), {})
            if last is None:
                changes = _first_sight(now, [v for rows in found.values() for _, v in rows], at, when)
            else:
                changes = _changes(now, found, seen, at, when)
            if changes.get("Due") and not is_iso(changes["Due"]):  # words typed where a date belongs: keep them
                changes["Notes"] = _join(changes.get("Notes", now["Notes"]), f"Due: {changes['Due']}")
                changes["Due"] = ""
            if changes:
                row = {META_COLS[c]: v for c, v in changes.items()}
                for m in group:
                    store.put_meta(m, row, when.isoformat())
        store.set_tracker_seen(name, sheets, sig, mtime)
        db.commit()
        return True
    except BaseException:
        db.rollback()
        raise


def _later(at: str | None, when: datetime) -> bool:
    return bool(at) and datetime.fromisoformat(at) > when


def _changes(now: dict[str, str], found: dict[str, list[tuple[str, dict]]], seen: dict, at: dict[str, str],
             when: datetime) -> dict[str, str]:
    """What one document's rows in the tracker change. found: {uid: [(sheet, cells)]}; rows without a record (pasted
    in, or an older file put back) only fill what is blank or older in the app."""
    out: dict[str, str] = {}
    lost: list[str] = []
    for c in now:
        edits, fills, before = {}, [], set()
        for uid, rows in found.items():
            for sheet, vals in rows:
                if c not in vals:
                    continue
                if (sheet, uid) not in seen:
                    fills.append(vals[c])
                    continue
                old = norm(seen[sheet, uid][c])
                before.add(old)
                if vals[c] != old:
                    edits.setdefault(uid, []).append(vals[c])
        if edits:
            if norm(now[c]) not in before and _later(at.get(c), when):
                log.info("%s: %r from the tracker dropped, changed in the app since", c, edits)
                continue
            typed = [v for vals in edits.values() for v in vals]
            if c == "Notes":  # the rows not edited still count, if this file shows the document as several
                rest = [rows[-1][1].get(c, "") for u, rows in found.items() if rows and u not in edits]
                out[c] = _join_all([typed[-1]] if len(edits) == 1 and len(set(typed)) == 1 else typed)
                out[c] = _join_all([out[c], *rest])
            elif len(edits) == 1 and not typed[-1]:
                out[c] = ""
            else:
                out[c], dropped = _pick(c, typed) if len(edits) > 1 else (typed[-1], [v for v in typed if v != typed[-1]])
                lost += [f"{c} also typed: {v}" for v in dict.fromkeys(dropped) if v and v != TO_REVIEW]
        elif any(fills):
            mine, theirs = now[c], _pick(c, [v for v in fills if v])[0]
            if c == "Notes":
                theirs = _join_all(fills)
                new = mine or theirs if _later(at.get(c), when) else _join(mine, theirs)
            else:
                new = mine if _later(at.get(c), when) or (theirs == TO_REVIEW and mine) else theirs
            if new != mine:
                out[c] = new
                if c != "Notes" and mine and mine != TO_REVIEW:
                    lost.append(f"{c} set in the app: {mine}")
    if lost:
        out["Notes"] = _join_all([out.get("Notes", now["Notes"]), *lost])
    return out


def _first_sight(now: dict[str, str], rows: list[dict], at: dict[str, str], when: datetime) -> dict[str, str]:
    """The same for a tracker seen for the first time, normally one left by v0.5, which let the app's or the file's
    values count, whichever was saved later. That also lost stamps: any save in Excel made the file the later one. So
    start from what v0.5 showed, never close an entry it showed as open, and put values passed over in Notes."""
    cells = {c: [r[c] for r in rows if c in r] for c in now}
    shown = {c: next((v for v in reversed(vals) if v), "") for c, vals in cells.items()}  # the last sheet counted
    real = {c: [v for v in dict.fromkeys(vals) if v and v != TO_REVIEW] for c, vals in cells.items()}
    later = {c: _later(at.get(c), when) for c in now}
    new, lost = dict(now), []

    mine = now["Status"]
    if cells["Status"] and not later["Status"]:
        opened = shown["Status"] in ("", TO_REVIEW)
        new["Status"] = ACTION if opened and ACTION in (mine, *real["Status"]) else shown["Status"]
    # an owner blank in the file: removed there if the file did have the app's stamp, else it never got that far
    had_stamp = mine not in ("", TO_REVIEW) and (new["Status"] != mine or shown["Status"] == mine)
    for c in ("Owner", "Due"):
        if cells[c] and not later[c] and (shown[c] or had_stamp):
            new[c] = shown[c]
    for c in ("Status", "Owner", "Due"):
        if not later[c] or new[c] in ("", TO_REVIEW):  # else the app's value simply replaced the file's
            lost += [f"{c} in the tracker: {v}" for v in real[c] if v != new[c] and v != now[c]]
        if now[c] not in ("", TO_REVIEW, new[c]):
            lost.append(f"{c} set in the app: {now[c]}")
    new["Notes"] = _join_all([now["Notes"], *cells["Notes"], *lost])
    return {c: v for c, v in new.items() if v != now[c]}


def _join_all(notes: list[str]) -> str:
    out = ""
    for n in notes:
        out = _join(out, n)
    return out


def _join(a: str, b: str) -> str:
    """Both notes, unless one already contains the other."""
    if not b or b in a:
        return a
    return b if a in b else f"{a} | {b}"
