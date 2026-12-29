"""Tests for tools/health.py (no network). Run: python tests/test_health.py"""
from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "tools")]

import health  # noqa: E402

from notified.sources.base import Source  # noqa: E402


def source(id_, age=None, fail_first=0, problem=False):
    class S(Source):
        id, name, group, regulator, homepage = id_, id_, "G", "SEBI", "https://example.org"
        calls = 0

        def fetch(self, since):
            self.calls += 1
            if self.calls <= fail_first:
                raise RuntimeError("HTTP 502")
            if problem:
                self.problem("page 2", "gone")
            d = date.today() - timedelta(days=age) if age is not None else None
            return [self.item(title="x", date=d, url="u")] if d and d >= since else []
    return S()


def run(*srcs):
    return {r.id: r for r in health.check_all(list(srcs), 30, 400, retry_wait=0)}


def test_states():
    got = run(source("busy", 5), source("quiet", 90), source("empty"), source("nfra_orders"), source("flaky", 5, 1),
              source("down", 5, 9), source("half", 5, problem=True))
    assert {k: r.status for k, r in got.items()} == {
        "busy": "ok", "quiet": "quiet", "empty": "suspicious", "nfra_orders": "quiet", "flaky": "ok", "down": "fail",
        "half": "partial"}
    assert got["quiet"].newest == (date.today() - timedelta(days=90)).isoformat()
    assert "502" in got["down"].detail and got["half"].detail == "page 2: gone"


def test_days_in_a_row():
    d = date(2026, 12, 29)

    def day(offset, status, previous):
        r = [health.Result("s", "s", "g", "h", status)]
        health.count_days(r, previous, d + timedelta(days=offset))
        return {"date": (d + timedelta(days=offset)).isoformat(), "results": [vars(r[0])]}
    first = day(0, "fail", None)
    assert first["results"][0]["days"] == 1
    assert day(0, "fail", first)["results"][0]["days"] == 1        # a second run on the same day
    second = day(1, "suspicious", first)
    assert (second["results"][0]["days"], second["results"][0]["since"]) == (2, "2026-12-29")
    assert day(2, "fail", day(1, "ok", first))["results"][0]["days"] == 1   # recovered in between
    assert day(9, "fail", second)["results"][0]["days"] == 1        # the check itself was not running


def test_report_lists_bad_sources():
    rs = list(run(source("busy", 5), source("empty")).values())
    health.count_days(rs, None, date.today())
    text = health.report(rs, [], 30, date.today())
    assert "**0 failing**, 0 partly read, 1 suspicious, 1 with new items, 0 quiet." in text
    assert "| empty (`empty`) | suspicious | 1 |" in text


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
