"""Tests for notified.dates. Run: python tests/test_dates.py"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from notified.dates import find_date, parse_date  # noqa: E402


def test_formats_seen_on_regulator_sites():
    for text, want in {
        "28-10-2026": date(2026, 10, 28), "07/05/2025": date(2025, 5, 7), "1.12.2026": date(2026, 12, 1),
        "2026-10-28T05:30:00+05:30": date(2026, 10, 28), "Sep 28, 2026": date(2026, 9, 28),
        "12 September, 2026": date(2026, 9, 12), "02nd July, 2026": date(2026, 7, 2), "30-Nov-2026": date(2026, 11, 30),
        "05-Jan-26": date(2026, 1, 5), "31st Jan. 2027": date(2027, 1, 31), "5th of January 2027": date(2027, 1, 5),
        "January 31 2027": date(2027, 1, 31), "Sept. 5, 2026": date(2026, 9, 5), "SEPTEMBER 5, 2026": date(2026, 9, 5),
        "Tue, 29 Dec 2026 10:00:00 +0000": date(2026, 12, 29), "Posted On: 12 DEC 2026 5:30PM by PIB Delhi": date(2026, 12, 12),
    }.items():
        assert parse_date(text) == want, (text, parse_date(text))


def test_no_date():
    for text in (None, "", "Archives", "May 2026", "No. 45/2026-27", "Notification No. 45/2026", "31/02/2026", "FY 2026-27",
                 "SA 600 (Revised)", "3.1.21"):
        assert parse_date(text) is None, (text, parse_date(text))


def test_find_date_in_titles():
    for text, want in {
        "Circular Dated 28.09.2026 regarding interest": date(2026, 9, 28),
        "Circular No. 256/02/2026-GST dated 5 March 2026": date(2026, 3, 5),    # the number is not a date
        "Circular No. 14/02/2026-GST dated 5 March 2026": date(2026, 3, 5),     # even when it could be one
        "Circular No. 14/02/2026-GST": None,
        "Amended upto 31/02/2026, notified 1/3/2026": date(2026, 3, 1),          # an impossible date is skipped
        "Compliance Handbook 2026 for members": None,
    }.items():
        assert find_date(text) == want, (text, find_date(text))


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
