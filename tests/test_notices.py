"""Tests for notices.json, the kinds of notice and the interest rate. Run: python tests/test_notices.py"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # never touch the real settings

from notified import compliance  # noqa: E402

RAW = (ROOT / "notified" / "notices.json").read_text(encoding="utf-8")
DATA = json.loads(RAW)
KINDS = DATA["kinds"]
BY_ID = {k["id"]: k for k in KINDS}
TEXT = ("id", "name", "short", "area", "about", "tip", "opening", "date_is", "reply_form", "note")
MAY_BE_EMPTY = {"event": str, "portal": str, "law": str, "source": str, "extra": dict, "forms": list, "sections": list, "words": list, "points": list}
KEYS = {*TEXT, *MAY_BE_EMPTY, "reply_days", "reply_unit", "figures", "interest", "papers", "closing", "confidence"}


def said(k: dict) -> list[str]:
    """Everything of a kind that a person reads."""
    return [*(k[f] for f in TEXT[1:]), *k["points"], *k["closing"], *(x for p in k["papers"] for x in (p["name"], p.get("why", "")) if x)]


def test_every_kind_has_the_agreed_shape():
    date.fromisoformat(DATA["checked"])
    assert set(DATA) == {"checked", "kinds", "interest"}
    for k in KINDS:
        i = k["id"]
        assert set(k) == KEYS, (i, set(k) ^ KEYS)
        assert re.fullmatch(r"[a-z0-9_]+", i)
        assert all(isinstance(k[f], str) and k[f].strip() == k[f] and k[f] for f in TEXT), i
        assert all(isinstance(k[f], t) for f, t in MAY_BE_EMPTY.items()), i
        assert all(isinstance(x, str) and x.strip() for f in ("forms", "sections", "words", "points", "closing") for x in k[f]), i
        assert k["area"] in ("GST", "Income tax", "TDS", "Other"), i
        assert k["figures"] in ("compare", "demand", "none") and type(k["interest"]) is bool, i
        assert k["confidence"] in ("sure", "check"), i
        assert k["reply_days"] is None or type(k["reply_days"]) is int and 0 < k["reply_days"] <= 90, i
        assert k["reply_unit"] in ("days", "working days"), i


def test_the_kinds_that_were_asked_for_are_there():
    forms = {f: k for k in KINDS for f in k["forms"]}
    replies = {"ASMT-10": "ASMT-11", "DRC-01": "DRC-06", "DRC-01A": "DRC-01A Part B", "DRC-01B": "DRC-01B Part B", "DRC-01C": "DRC-01C Part B", "REG-17": "REG-18",
               "REG-03": "REG-04", "RFD-08": "RFD-09"}
    assert all(forms[f]["reply_form"] == r for f, r in replies.items())
    assert {"GSTR-3A", "ADT-01"} <= set(forms)
    sections = {s for k in KINDS for s in k["sections"]}
    assert {"143(2)", "142(1)", "148", "148A", "139(9)", "143(1)(a)", "133(6)", "245", "270A", "200A"} <= sections
    assert BY_ID["other"]["event"] == "" and not BY_ID["other"]["forms"]


def test_nothing_is_claimed_by_two_kinds():
    assert len(BY_ID) == len(KINDS)
    for f in ("name", "short"):
        assert len({k[f].casefold() for k in KINDS}) == len(KINDS), f
    for f in ("forms", "sections", "words"):
        every = [x.casefold() for k in KINDS for x in k[f]]
        assert len(set(every)) == len(every), (f, sorted(x for x in every if every.count(x) > 1))


def test_events_are_in_the_rules_and_their_questions_are_answered():
    events = compliance.book().events
    for k in KINDS:
        if not k["event"]:
            assert k["id"] == "other" and not k["extra"], k["id"]
            continue
        e = events[k["event"]]
        asked = {x["key"]: x for x in e.get("extra") or ()}
        assert set(k["extra"]) == set(asked), k["id"]
        assert all(type(v) is bool for q, v in k["extra"].items() if asked[q]["type"] == "yesno"), k["id"]
        fits = [f for f in e["forms"] if all(k["extra"].get(q) == v for q, v in (f.get("when") or {}).items())]
        assert len(fits) == 1, k["id"]   # one notice, one reply date
        # where 1.0 counts the days itself, both files must count alike
        assert not fits[0]["days"] or fits[0]["days"] == k["reply_days"], k["id"]


def test_sources_and_portals_are_https():
    for k in KINDS:
        for f in ("source", "portal"):
            u = urlsplit(k[f])
            assert u.scheme == "https" and "." in u.netloc and " " not in k[f] or k["id"] == "other" and not k[f], (k["id"], f)
        assert k["law"] or k["id"] == "other"
        if k["confidence"] == "check":
            assert re.search(r"\bConfirm\b", k["note"]), k["id"]


def test_papers_are_a_short_list_a_client_can_follow():
    for k in KINDS:
        names = [p["name"] for p in k["papers"]]
        assert 3 <= len(names) <= 7 and len(set(names)) == len(names), k["id"]
        for p in k["papers"]:
            assert set(p) in ({"name", "source"}, {"name", "source", "why"}) and p["source"] in ("client", "office"), k["id"]
            assert len(p["name"]) <= 60 and not p["name"].endswith("."), p["name"]
            assert re.findall(r"\{.*?\}", p["name"]) in ([], ["{period}"]), p["name"]
        assert len(k["points"]) <= 3, k["id"]


def test_the_words_are_plain():
    assert not re.search("[\u2013\u2014]", RAW)   # no dashes
    for k in KINDS:
        for x in said(k):
            assert "  " not in x and not re.search(r"\b(?:herein|thereof|aforesaid|pursuant|kindly|utili[sz]e|assessee)\b", x, re.I), (k["id"], x)
        for f in ("about", "tip", "opening", "note"):
            assert re.fullmatch(r"[A-Z0-9].*\.", k[f]), (k["id"], f)
        assert len(k["name"]) <= 70 and len(k["short"]) <= 24, k["id"]
        for f in ("about", "tip"):   # one sentence each
            assert not re.search(r"\. [A-Z]", k[f]) and len(k[f]) <= 130, (k["id"], f)
        assert all(re.fullmatch(r"[A-Z].*\.", c) for c in k["closing"]) and k["closing"], k["id"]
        assert "{" not in k["opening"] + "".join(k["points"] + k["closing"]), k["id"]


def test_the_interest_rate_says_where_it_comes_from():
    i = DATA["interest"]["gst50_1"]
    assert (i["rate"], i["per"], i["days"]) == (18, "year", 365) and i["confidence"] == "sure"
    date.fromisoformat(i["checked"])
    assert "50(1)" in i["law"] and "cash" in i["note"]   # what it leaves out is said
    assert all(u.startswith("https://") for u in (i["source"], *i["also"]))
    # late tax is the only thing this rate is for: not income tax, and not wrongly used credit
    assert {k["id"] for k in KINDS if k["interest"]} == {"gst_asmt_10", "gst_drc_01", "gst_drc_01a", "gst_drc_01b"}
    assert all(k["figures"] != "none" for k in KINDS if k["interest"])


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("ok ", t.__name__)
    print(f"{len(tests)} passed")
