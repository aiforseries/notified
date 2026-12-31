"""Tests for notified.http (no network). Run: python tests/test_http.py"""
from __future__ import annotations

import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from curl_cffi.requests.exceptions import CertificateVerifyError, SSLError  # noqa: E402

from notified import http  # noqa: E402

URL = "https://example.org/list"


class Resp:
    def __init__(self, status=200, headers=None):
        self.status_code, self.headers = status, headers or {}


@contextmanager
def client(*answers):
    """Fake session giving these answers in turn (exceptions are raised); yields (verify flags used, waits)."""
    todo, flags, waits = list(answers), [], []

    class Session:
        def get(self, url, *, verify, **kw):
            flags.append(verify)
            a = todo.pop(0)
            if isinstance(a, Exception):
                raise a
            return a
    real, sleep = http.session, http.time.sleep
    http.session, http.time.sleep = Session, waits.append
    http._unverified.clear()
    try:
        yield flags, waits
    finally:
        http.session, http.time.sleep = real, sleep
        http._unverified.clear()


def test_certificate_fallback_is_per_host_and_remembered():
    with client(CertificateVerifyError("broken chain", 60), Resp(), Resp(), Resp()) as (flags, waits):
        assert http.get(URL).status_code == 200
        assert flags == [True, False] and not waits
        http.get(URL)
        http.get("https://other.example/")
        assert flags == [True, False, False, True]   # known site goes straight on, another one is verified


def test_other_tls_errors_never_drop_verification():
    e = SSLError("handshake failure", 35)
    with client(e, e, e) as (flags, _):
        try:
            http.get(URL)
        except SSLError:
            pass
        else:
            raise AssertionError("expected SSLError")
        assert flags == [True] * 3


def test_verify_true_is_strict():
    e = CertificateVerifyError("broken chain", 60)
    with client(e) as (flags, _):
        try:
            http.get(URL, verify=True, retries=0)
        except CertificateVerifyError:
            pass
        else:
            raise AssertionError("expected CertificateVerifyError")
        assert flags == [True]


def test_retry_after():
    with client(Resp(429, {"Retry-After": "7"}), Resp()) as (_, waits):
        assert http.get(URL).status_code == 200 and waits == [7.0]
    at = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=30))
    with client(Resp(503, {"Retry-After": at}), Resp()) as (_, waits):
        assert http.get(URL).status_code == 200 and 25 < waits[0] <= 30
    with client(Resp(429, {"Retry-After": "3600"})) as (_, waits):   # too long to sit through: give the 429 back
        assert http.get(URL).status_code == 429 and not waits


def test_backoff():
    with client(Resp(500), ConnectionError("reset"), Resp()) as (_, waits):
        assert http.get(URL).status_code == 200
        assert 1.1 < waits[0] < 1.9 and 2.2 < waits[1] < 3.8
    with client(Resp(500), Resp(500), Resp(502)) as (_, waits):
        assert http.get(URL).status_code == 502 and len(waits) == 2   # no wait after the last try
    with client(Resp(404)) as (_, waits):
        assert http.get(URL).status_code == 404 and not waits


def test_host_limit():
    now, peak, lock = [0], [0], threading.Lock()

    def send():
        with lock:
            now[0] += 1
            peak[0] = max(peak[0], now[0])
        time.sleep(0.02)
        with lock:
            now[0] -= 1
        return Resp()
    ts = [threading.Thread(target=http._request, args=("https://busy.example/", send, 0)) for _ in range(12)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert peak[0] == http.HOST_LIMIT, peak


def test_silent_site_is_tried_once_until_it_answers():
    down = [ConnectionError("no answer")] * 3
    try:
        with client(*down, *down, Resp(500), Resp(), Resp(), ConnectionError("one slip"), Resp()) as (flags, _):
            http.Fetch(lambda: False).join()
            for tries in (3, 4, 5, 6):   # three tries, then one for each request
                try:
                    http.get(URL)
                except ConnectionError:
                    assert len(flags) == tries
                else:
                    raise AssertionError("expected ConnectionError")
            assert http.get(URL).status_code == 200 and len(flags) == 8            # it answers: retried as ever
            assert http.get(URL).status_code == 200 and http.get(URL).status_code == 200 and len(flags) == 11
    finally:
        del http._local.fetch


def test_stop():
    stop = []
    try:
        with client(Resp(503), Resp()) as (flags, waits):
            f = http.Fetch(lambda: bool(stop) or bool(stop.append(1)))   # stopped after the first look
            f.join()
            for _ in range(2):   # in the wait before the second try, then at once
                try:
                    http.get(URL)
                except http.Stopped:
                    pass
                else:
                    raise AssertionError("expected Stopped")
            assert flags == [True] and not waits and f.stopped
    finally:
        del http._local.fetch


def test_time_limits():
    assert http._limits(40) == (20, 20) and http._limits(120) == (20, 100) and http._limits(15) == 15   # the sum is the whole limit


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
