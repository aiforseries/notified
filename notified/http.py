"""Shared HTTP client (curl_cffi with a standard browser TLS profile, which many
.gov.in servers expect). Adapters must only read openly published listings; a site
that actively blocks automated clients is left disabled rather than worked around."""
from __future__ import annotations

import logging
import random
import threading
import time
import warnings
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Callable
from urllib.parse import urljoin, urlsplit

import requests as _plain
from curl_cffi import requests as _cr
from curl_cffi.requests.exceptions import CertificateVerifyError, SSLError

warnings.filterwarnings("ignore")
log = logging.getLogger("notified.http")

DEFAULT_TIMEOUT = 40
CONNECT_TIMEOUT = 20         # of that, to be let in at all; a lost first packet is sent again after 1, 3, 7 and 15 seconds
BACKOFF = 1.5                # seconds before the first retry; doubles each time, with jitter
MAX_RETRY_AFTER = 60         # a site asking for a longer pause than this is left alone until the next run
HOST_LIMIT = 3               # requests in flight per site, however many sources share it
HOST_LIMITS = {"www.cert-in.org.in": 1}   # drops parallel requests
UNVERIFIED_FOR = 6 * 3600    # how long to remember that a site's certificate doesn't verify

_local = threading.local()
_lock = threading.Lock()
_slots: dict[str, threading.BoundedSemaphore] = {}
_unverified: dict[str, float] = {}   # host -> when its certificate last failed to verify


class Stopped(Exception):
    """The fetch was stopped by the user."""


class Fetch:
    """What the threads of one fetch share: whether to stop, and which sites don't answer. A site that is down would
    otherwise be tried three times over for each page and month of each source on it, for up to 25 minutes."""

    def __init__(self, cancel: Callable[[], bool]):
        self._cancel, self.stopped = cancel, False
        self.silent: set[str] = set()   # hosts that failed every try; asked once per request until they answer again

    def join(self):
        """The calling thread works for this fetch from now on."""
        _local.fetch = self

    def check(self):
        if self._cancel():
            self.stopped = True
            raise Stopped("stopped")


def session() -> _cr.Session:
    """One session per thread (sources are fetched in parallel)."""
    s = getattr(_local, "s", None)
    if s is None:
        s = _local.s = _cr.Session(impersonate="chrome")
        s.headers.update({"Accept-Language": "en-IN,en;q=0.9"})
    return s


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def _slot(host: str) -> threading.BoundedSemaphore:
    with _lock:
        return _slots.setdefault(host, threading.BoundedSemaphore(HOST_LIMITS.get(host, HOST_LIMIT)))


def _is_cert_error(e: Exception) -> bool:
    """Only certificate problems (curl 60: chain/name/expiry, 77: unusable local CA file), never other TLS errors."""
    return isinstance(e, CertificateVerifyError) or (isinstance(e, SSLError) and getattr(e, "code", None) in (60, 77))


def _checked(host: str, send, verify: bool | None):
    """Verify the certificate first; go without only for a site whose certificate can't be verified (many .gov.in
    sites ship broken chains). Pass verify=True where an unverified answer must never be accepted."""
    if verify is not None:
        return send(verify)
    if time.time() - _unverified.get(host, float("-inf")) < UNVERIFIED_FOR:
        return send(False)
    try:
        return send(True)
    except SSLError as e:
        if not _is_cert_error(e):
            raise
        log.warning("%s: certificate could not be verified, continuing without verification (%s)", host, str(e)[:160])
        _unverified[host] = time.time()
        return send(False)


def _retry_after(r) -> float | None:
    """Seconds asked for by a Retry-After header (a number or an HTTP date), or None."""
    v = (r.headers.get("Retry-After") or "").strip()
    if not v:
        return None
    if v.isdigit():
        return float(v)
    try:
        at = parsedate_to_datetime(v)
    except (TypeError, ValueError):
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    return max(0.0, (at - datetime.now(timezone.utc)).total_seconds())


def _request(url: str, send, retries: int):
    """Send with retries on network errors, 5xx and 429. The last answer is returned whatever its status."""
    host, fetch = _host(url), getattr(_local, "fetch", None)
    for attempt in range(retries + 1):
        wait = BACKOFF * 2 ** attempt * random.uniform(0.75, 1.25)
        try:
            with _slot(host):   # not held while waiting
                if fetch:
                    fetch.check()
                r = send()
        except Stopped:
            raise
        except Exception as e:  # noqa: BLE001
            if fetch and attempt and attempt >= retries:
                fetch.silent.add(host)
            if attempt >= retries or fetch and host in fetch.silent:
                raise
            log.debug("%s: %s, retrying in %.1fs", host, type(e).__name__, wait)
        else:
            if fetch:
                fetch.silent.discard(host)
            if attempt >= retries or not (r.status_code == 429 or r.status_code >= 500):
                return r
            asked = _retry_after(r)
            if asked is not None:
                if asked > MAX_RETRY_AFTER:
                    return r
                wait = max(wait, asked)
        while fetch and wait > 0.5:
            fetch.check()
            time.sleep(0.5)
            wait -= 0.5
        time.sleep(wait)
    raise AssertionError("unreachable")


def _limits(timeout: int):
    """curl_cffi takes (to connect, for the rest) and adds the two up for the whole request."""
    return (CONNECT_TIMEOUT, timeout - CONNECT_TIMEOUT) if timeout > CONNECT_TIMEOUT else timeout


def get(url: str, *, params=None, headers=None, timeout: int = DEFAULT_TIMEOUT, retries: int = 2,
        verify: bool | None = None):
    """GET with retries. verify: None = verify, falling back per site on certificate errors; True/False = as said."""
    def send(v):
        return session().get(url, params=params, headers=headers, timeout=_limits(timeout), verify=v, allow_redirects=True)
    return _request(url, lambda: _checked(_host(url), send, verify), retries)


def post(url: str, *, data=None, json=None, headers=None, timeout: int = DEFAULT_TIMEOUT, retries: int = 2,
         verify: bool | None = None):
    def send(v):
        return session().post(url, data=data, json=json, headers=headers, timeout=_limits(timeout), verify=v)
    return _request(url, lambda: _checked(_host(url), send, verify), retries)


def plain_get(url: str, *, headers=None, timeout: int = DEFAULT_TIMEOUT, retries: int = 2):
    """GET with the ordinary `requests` client, for sites that serve it but not the browser profile. Always verified."""
    return _request(url, lambda: _plain.get(url, headers=headers, timeout=(min(CONNECT_TIMEOUT, timeout), timeout)), retries)


def text(r) -> str:
    """Decode a response body: UTF-8 first, then Windows-1252 (common on older .gov.in pages)."""
    raw = r.content
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def soup(url: str, **kw):
    from bs4 import BeautifulSoup
    r = get(url, **kw)
    r.raise_for_status()
    return BeautifulSoup(text(r), "lxml"), r


def absolute(base: str, href: str) -> str:
    return urljoin(base, (href or "").strip())
