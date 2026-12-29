"""Tests for notified.digest. Run: python tests/test_digest.py"""
from __future__ import annotations

import re
import sys
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from notified.digest import ACTION, DEADLINE_TAG, build_digest, long_date, preview, select  # noqa: E402

TODAY = date.today()
SINCE, UNTIL = TODAY - timedelta(days=30), TODAY


def row(uid, title, days_ago=1, tags=(), regulator="SEBI", **kw):
    d = None if days_ago is None else TODAY - timedelta(days=days_ago)
    return dict(uid=uid, source_id="x", regulator=regulator, title=title, date=d, url=f"https://example.org/{uid}", doc_type="Circular",
                ref_no="", pdf_url="", tags=list(tags), first_seen=None, local_pdf="", member_uids=[uid]) | kw


def user(status="", due="", owner="", notes=""):
    return {"Status": status, "Owner": owner, "Notes": notes, "Due": due}


def ahead(n):
    return (TODAY + timedelta(days=n)).isoformat()


ROWS = [
    row("plain", "Investor charter for merchant bankers", 2, ["SEBI / Listing"]),
    row("key", "Listing Obligations Amendment Regulations", 3, ["SEBI / Listing", "Key change"]),
    row("ext", "Extension of time for filing GSTR-9C", 4, [DEADLINE_TAG, "GST"], "CBIC"),
    row("far", "Revised disclosure format", 1, ["SEBI / Listing"]),
    row("near", "Know your customer periodic updation", 9, ["Banking / NBFC / FEMA"], "RBI"),
    row("junk", "Webinar for students", 1, ["Events & CPE"], "ICAI"),
    row("old", "Published before the period", 45, ["GST"], "CBIC"),
]
USERS = {"far": user(ACTION, ahead(40), "Meera", "Check with listed clients"), "near": user("To review", ahead(5)),
         "plain": user("Not relevant", ahead(2))}


def uids(rows):
    return [r["uid"] for r in rows]


def pdf_text(**kw) -> str:
    from pypdf import PdfReader
    with tempfile.TemporaryDirectory() as tmp:
        out = build_digest(ROWS, SINCE, UNTIL, Path(tmp) / "sub" / "d.pdf", user_cols=USERS, **kw)
        return re.sub(r"\s+", " ", " ".join(p.extract_text() for p in PdfReader(out).pages))


def test_choices():
    assert set(uids(select(ROWS, SINCE, UNTIL)["items"])) == {"plain", "key", "ext", "far", "near"}  # no events, none out of period
    assert set(uids(select(ROWS, SINCE, UNTIL, only="key", user_cols=USERS)["items"])) == {"key", "ext", "far", "near"}
    assert uids(select(ROWS, SINCE, UNTIL, only="action", user_cols=USERS)["items"]) == ["far"]
    assert uids(select(ROWS, SINCE, UNTIL, ["CBIC"], user_cols=USERS)["items"]) == ["ext"]


def test_not_relevant_is_left_out():
    assert set(uids(select(ROWS, SINCE, UNTIL, user_cols=USERS)["items"])) == {"key", "ext", "far", "near"}


def test_notes_only_when_asked():
    text, users = pdf_text(), {"key": user("", "", "Ravi", "Fee dispute with client")}
    assert "Meera" not in text and "Check with listed clients" not in text and "Flagged by your team" in text
    assert select(ROWS, SINCE, UNTIL, user_cols=users)["flagged"] == []  # a hidden note must not flag the entry either
    assert uids(select(ROWS, SINCE, UNTIL, user_cols=users, notes=True)["flagged"]) == ["key"]
    assert "Meera" not in pdf_text(only="action")
    assert users["key"]["Notes"]  # the caller's data is untouched


def test_deadlines_by_due_date():
    # dated ones first, soonest first; a due date on an entry marked Not relevant is nobody's deadline
    assert uids(select(ROWS, SINCE, UNTIL, user_cols=USERS)["deadlines"]) == ["near", "far", "ext"]


def test_preview_agrees_with_pdf_selection():
    for only in ("all", "key", "action"):
        c, p = select(ROWS, SINCE, UNTIL, None, only, USERS), preview(ROWS, SINCE, UNTIL, None, only, USERS)
        assert p["total"] == len(c["items"]) == sum(t["count"] for t in p["topics"])
        assert [t["name"] for t in p["topics"]] == c["order"]
    assert preview(ROWS, SINCE, UNTIL, None, "all", USERS) == {"total": 4, "key": 1, "deadlines": 3, "topics": [
        {"name": "GST", "count": 1}, {"name": "SEBI / Listing", "count": 2}, {"name": "Banking / NBFC / FEMA", "count": 1}]}
    assert preview([], SINCE, UNTIL, [], "all", {}) == {"total": 0, "key": 0, "deadlines": 0, "topics": []}


def test_input_is_not_changed():
    before = [dict(r) for r in ROWS]
    select(ROWS, SINCE, UNTIL, user_cols=USERS)
    assert ROWS == before


def test_merged_entry_and_bad_values():
    r = row("a", "Merged notice", member_uids=["a", "b"])
    c = select([r], SINCE, UNTIL, user_cols={"a": user("", "", "Ravi"), "b": user(ACTION, ahead(3))}, notes=True)
    assert c["items"][0]["user"] == {"Status": ACTION, "Owner": "Ravi", "Notes": "", "Due": ahead(3)}
    for bad in ("soon", None, "31-01-2027"):  # typed by hand in Excel, or an older tracker without the column
        assert select([r], SINCE, UNTIL, user_cols={"a": {"Status": ACTION, "Due": bad}})["items"][0]["due"] is None
    assert select([r], SINCE, UNTIL, user_cols={"a": {"Status": ACTION}})["items"][0]["due"] is None


def test_undated_entry_uses_first_seen():
    r = row("u", "Undated", None, first_seen=datetime.now())
    assert preview([r], SINCE, UNTIL)["total"] == 1


def test_pdf():
    text = pdf_text(notes=True)
    assert "By due date" in text and "Other notices that change a deadline" in text and "Flagged by your team" in text
    assert "Due " + long_date(TODAY + timedelta(days=5)) in text  # on the entry in its own section
    assert "The next due date is " + long_date(TODAY + timedelta(days=5)) in text
    assert "Note from Meera: Check with listed clients" in text and "Webinar" not in text
    action = pdf_text(only="action", notes=True)
    assert "1 update marked for action" in action and "Note from Meera" in action and "Flagged by your team" not in action
    assert "GSTR-9C" not in action
    assert "key changes and deadline notices" in pdf_text(only="key")
    assert "No updates marked for action" in pdf_text(only="action", include_regulators=["CBIC"])


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
