"""System-tray icon, scheduled checks, Windows notifications and start-with-Windows."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable

from .paths import resource

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "Notified"
LEGACY_RUN_NAME = "RegWatch"

log = logging.getLogger("notified")


# ---------- schedule ----------
def fy_start(t: date) -> date:
    """1 April of the financial year `t` falls in."""
    return date(t.year if t.month >= 4 else t.year - 1, 4, 1)


def _slot_today(at: str, now: datetime) -> datetime:
    try:
        hh, mm = (int(x) for x in at.split(":"))
        return now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    except ValueError:
        return now.replace(hour=9, minute=0, second=0, microsecond=0)


def next_due(mode: str, at: str, weekday: int, last: datetime | None, now: datetime | None = None) -> datetime | None:
    """Next scheduled check. mode: off | daily | weekly. A missed slot (PC was off) is due immediately."""
    if mode not in ("daily", "weekly"):
        return None
    now = now or datetime.now()
    slot = _slot_today(at, now)
    if mode == "weekly":
        slot -= timedelta(days=(slot.weekday() - weekday) % 7)
    else:
        if slot > now:
            slot -= timedelta(days=1)
    # `slot` = most recent scheduled time at or before now
    if slot > now:
        slot -= timedelta(days=7 if mode == "weekly" else 1)
    if last is None or last > now or last < slot:  # a last run in the future: the clock was wrong then
        return slot  # overdue -> run now
    return slot + timedelta(days=7 if mode == "weekly" else 1)


def describe(mode: str, at: str, weekday: int) -> str:
    if mode == "daily":
        return f"Every day at {at}"
    if mode == "weekly":
        return f"Every {WEEKDAYS[weekday]} at {at}"
    return "Off"


class Attempts:
    """How often the due check has been tried. A check that fails (no network) is retried after 15 minutes, then
    less often, at most MAX_TRIES times a day. A "day" starts at the scheduled time, so a night offline doesn't use
    up the tries for the next morning. Kept on disk so that restarting the app doesn't start the count again."""
    MAX_TRIES = 4
    WAIT = (15, 45, 120)  # minutes after the 1st, 2nd, 3rd failure

    def __init__(self, path: Path):
        self._path = path
        self.day, self.count, self.last, self.told = "", 0, None, False
        try:
            d = json.loads(path.read_text(encoding="utf-8"))
            self.day, self.count, self.told = str(d["day"]), int(d["count"]), bool(d["told"])
            self.last = datetime.fromisoformat(d["last"])
        except (OSError, ValueError, KeyError, TypeError):  # no file, or damaged: start afresh
            self.day, self.count, self.last, self.told = "", 0, None, False

    def _save(self):
        try:
            self._path.write_text(json.dumps({"day": self.day, "count": self.count, "told": self.told,
                                              "last": self.last.isoformat() if self.last else ""}), encoding="utf-8")
        except OSError as e:
            log.warning("could not save %s: %s", self._path, e)

    @staticmethod
    def _day_start(at: str, now: datetime) -> datetime:
        slot = _slot_today(at, now)
        return slot if slot <= now else slot - timedelta(days=1)

    def _tries(self, at: str, now: datetime) -> int:
        return self.count if self.day == self._day_start(at, now).date().isoformat() else 0

    def used_up(self, at: str, now: datetime) -> bool:
        return self._tries(at, now) >= self.MAX_TRIES

    def next_try(self, at: str, now: datetime) -> datetime:
        """When a due check may next be tried; a time that is not after `now` means go ahead."""
        n = self._tries(at, now)
        if n == 0 or self.last is None:
            return now
        if n >= self.MAX_TRIES:
            return self._day_start(at, now) + timedelta(days=1)
        return min(self.last, now) + timedelta(minutes=self.WAIT[n - 1])  # min: the clock may have been set back

    def start(self, at: str, now: datetime):
        n, day = self._tries(at, now), self._day_start(at, now).date().isoformat()
        if day != self.day:
            self.told = False
        self.day, self.count, self.last = day, n + 1, now
        self._save()

    def failed(self, now: datetime):
        self.last = now  # wait from the end of a run that spent minutes timing out
        self._save()

    def tell_once(self) -> bool:
        """True the first time it is asked in a day."""
        first, self.told = not self.told, True
        self._save()
        return first

    def clear(self):
        self.day, self.count, self.last, self.told = "", 0, None, False
        self._save()


# ---------- one instance ----------
class SingleInstance:
    """Two copies (the start-up tray icon and a double-click) would run two schedulers on one history. The first
    holds a named mutex; a later one signals it to show its window, or, when the later one is a newer version, to
    quit and make room. `k32` / `last_error` stand in for kernel32 in tests. Off Windows nothing is locked."""
    MUTEX, SHOW, QUIT = r"Local\Notified.Instance", r"Local\Notified.Show", r"Local\Notified.Quit"
    ALREADY_EXISTS, INFINITE, ACQUIRED = 183, 0xFFFFFFFF, (0x0, 0x80)  # 0x80: the owner ended without releasing it

    def __init__(self, k32=None, last_error: Callable[[], int] = lambda: 0):
        self._k32, self._last_error, self._events = k32, last_error, []

    def acquire(self, version: str, note: Path, show: bool) -> bool:
        k = self._k32
        if k is None:
            return True
        self._mutex = k.CreateMutexW(None, True, self.MUTEX)  # held until the process ends
        exists = self._last_error() == self.ALREADY_EXISTS
        self._events = [k.CreateEventW(None, False, False, n) for n in (self.SHOW, self.QUIT)]
        if not self._mutex or not all(self._events):
            log.warning("single-instance check unavailable")  # better two copies than none
            self._events = []
            return True
        if exists:
            try:
                running = note.read_text(encoding="utf-8")
            except OSError:
                running = version
            newer = _version(version) > _version(running)
            if newer:
                k.SetEvent(self._events[1])
            if not newer or k.WaitForSingleObject(self._mutex, 15000) not in self.ACQUIRED:
                if show:
                    k.AllowSetForegroundWindow(0xFFFFFFFF)  # let the running copy come to the front
                    k.SetEvent(self._events[0])
                return False
            k.ResetEvent(self._events[1])  # if the old copy ended without reading it, it would now make this one quit
        try:
            note.write_text(version, encoding="utf-8")
        except OSError:
            pass
        return True

    def listen(self, post: Callable[[str], None]) -> None:
        """Pass on what later copies ask for: post("show") or post("quit")."""
        if self._events:
            threading.Thread(target=self._wait, args=(post,), daemon=True).start()

    def _wait(self, post: Callable[[str], None]) -> None:
        import ctypes
        handles = (ctypes.c_void_p * 2)(*self._events)
        while True:
            n = self._k32.WaitForMultipleObjects(2, handles, False, self.INFINITE)
            if n not in (0, 1):
                return
            try:
                post(("show", "quit")[n])
            except Exception:  # noqa: BLE001 - e.g. the window is closing
                log.exception("second launch")
            if n == 1:
                return


def _version(s: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", s)[:3])


def single_instance(version: str, note: Path, show: bool) -> SingleInstance | None:
    """None when another copy is already running and this one should simply end."""
    inst = SingleInstance()
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes as w
            k = ctypes.WinDLL("kernel32", use_last_error=True)
            k.CreateMutexW.restype = k.CreateEventW.restype = w.HANDLE
            k.CreateMutexW.argtypes = (w.LPVOID, w.BOOL, w.LPCWSTR)
            k.CreateEventW.argtypes = (w.LPVOID, w.BOOL, w.BOOL, w.LPCWSTR)
            k.SetEvent.argtypes = k.ResetEvent.argtypes = (w.HANDLE,)
            k.WaitForSingleObject.argtypes = (w.HANDLE, w.DWORD)
            k.WaitForMultipleObjects.argtypes = (w.DWORD, w.LPVOID, w.BOOL, w.DWORD)
            k.WaitForSingleObject.restype = k.WaitForMultipleObjects.restype = w.DWORD
            k.AllowSetForegroundWindow = ctypes.WinDLL("user32").AllowSetForegroundWindow
            k.AllowSetForegroundWindow.argtypes = (w.DWORD,)
            inst = SingleInstance(k, ctypes.get_last_error)
            return inst if inst.acquire(version, note, show) else None
        except Exception:  # noqa: BLE001 - never keep the app from starting
            log.exception("single-instance check failed")
    return inst


# ---------- the exe's unpacked files ----------
def clear_unpacked(mine: Path | None = None, now: float | None = None) -> None:
    """The exe unpacks itself into a folder of its own (see build.ps1) and removes it when it ends, but not when Windows
    shuts down under it. Remove what such runs left. A folder still in use can't be renamed, and is left alone."""
    mine = mine or (Path(sys._MEIPASS) if hasattr(sys, "_MEIPASS") else None)
    if not mine or mine.parent.name != "Notified-runtime":
        return
    for d in mine.parent.glob("_MEI*"):
        try:
            if d != mine and (now or time.time()) - d.stat().st_mtime > 86400:
                old = d if d.suffix == ".old" else d.rename(d.with_name(d.name + ".old"))
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            continue


# ---------- a copy from before v0.6 ----------
def _windows() -> list[tuple[int, str, str]]:
    """(pid, title, class) of every top-level window, hidden ones included. Windows only."""
    import ctypes
    from ctypes import wintypes as w
    u32, out = ctypes.WinDLL("user32"), []
    proto = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    u32.EnumWindows.argtypes = (proto, w.LPARAM)
    u32.GetWindowTextW.argtypes = u32.GetClassNameW.argtypes = (w.HWND, w.LPWSTR, ctypes.c_int)
    u32.GetWindowThreadProcessId.argtypes = (w.HWND, ctypes.POINTER(w.DWORD))

    def each(hwnd, _):
        pid, title, cls = w.DWORD(), ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(64)
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        u32.GetWindowTextW(hwnd, title, 64)
        u32.GetClassNameW(hwnd, cls, 64)
        out.append((pid.value, title.value, cls.value))
        return True
    u32.EnumWindows(proto(each), 0)
    return out


def _ask_to_quit() -> bool:
    import ctypes
    text = ("An older version of Notified is still running next to the clock, and both would work on the same register.\n\n"
            "Right-click its icon there (it may be behind the small arrow), choose Quit, then click Retry.")
    return ctypes.windll.user32.MessageBoxW(None, text, "Notified", 0x5 | 0x30 | 0x10000 | 0x40000) == 4  # Retry/Cancel, on top


def old_copy_gone(windows: Callable[[], list] = _windows, ask: Callable[[], bool] = _ask_to_quit) -> bool:
    """Versions before 0.6 hold no mutex, but a copy in the tray keeps its (hidden) window. Ask for it to be quit
    before the register is opened; False when the user would rather not. Call once the mutex is ours: then no other
    window of that name can belong to a newer copy. A folder window called "Notified" has another class."""
    if sys.platform != "win32" and windows is _windows:
        return True
    try:
        while any(pid != os.getpid() and title in ("Notified", "RegWatch") and cls.startswith("WindowsForms")
                  for pid, title, cls in windows()):
            if not ask():
                return False
    except Exception:  # noqa: BLE001 - never keep the app from starting
        log.exception("looking for an older copy failed")
    return True


# ---------- start with Windows ----------
def launch_command() -> str:
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --tray'
    pyw = sys.executable.replace("python.exe", "pythonw.exe")
    return f'"{pyw}" -m notified --tray'


def set_autostart(enabled: bool) -> None:
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        try:
            winreg.DeleteValue(k, LEGACY_RUN_NAME)  # entry written by RegWatch (pre-0.4)
        except FileNotFoundError:
            pass
        if enabled:
            winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(k, RUN_NAME)
            except FileNotFoundError:
                pass


def autostart_enabled() -> bool:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            for name in (RUN_NAME, LEGACY_RUN_NAME):
                try:
                    winreg.QueryValueEx(k, name)
                    return True
                except OSError:
                    continue
            return False
    except OSError:
        return False


# ---------- tray ----------
class Tray:
    """pystray icon running on its own thread. Menu actions are posted back via `post(action)`
    so all UI work happens on the Tk thread."""

    def __init__(self, post: Callable[[str], None], status: Callable[[], str]):
        import pystray
        from PIL import Image

        self._post = post
        img = Image.open(resource("assets/notified.png"))
        menu = pystray.Menu(
            pystray.MenuItem("Open Notified", lambda: post("show"), default=True),
            pystray.MenuItem("Check now", lambda: post("check")),
            pystray.MenuItem(lambda item: status(), None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda: post("quit")),
        )
        self.icon = pystray.Icon("Notified", img, "Notified", menu)
        if sys.platform == "win32":   # "may Windows shut down?" pystray answers 0, no, to all it doesn't know
            getattr(self.icon, "_message_handlers", {})[0x0011] = lambda w, l: 1   # WM_QUERYENDSESSION
        self.icon.run_detached()

    def notify(self, title: str, msg: str) -> None:
        if len(msg) > 250:  # Windows takes 255 characters at most; pystray raises on more and nothing is shown
            msg = msg[:249].rstrip() + "…"

        def show():
            for _ in range(100):   # a new icon takes a moment to appear, and Windows drops what is sent before that
                if self.icon.visible:
                    break
                time.sleep(0.05)
            try:
                self.icon.notify(msg, title[:63])
            except Exception:  # noqa: BLE001 - notifications are best-effort
                pass
        threading.Thread(target=show, daemon=True).start()

    def refresh(self) -> None:
        try:
            self.icon.update_menu()
        except Exception:  # noqa: BLE001
            pass

    def stop(self) -> None:
        try:
            self.icon.stop()
        except Exception:  # noqa: BLE001
            pass
