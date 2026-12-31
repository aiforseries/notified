"""Watchlist: the words a user wants to hear about ("SA 600", a client's name, "GSTR-9C").

A term matches as whole words, ignoring case, in the title, the reference or the text of a saved PDF. Between the
words of a term any short punctuation is accepted, so "SA 600" also finds "SA-600"."""
from __future__ import annotations

import logging
import re
import sqlite3
from pathlib import Path

log = logging.getLogger("notified")

MAX_TERMS, MAX_LEN = 500, 120  # room for a firm's client list
# Split on spaces and ASCII / typographic punctuation only: \w would cut Hindi words at their vowel signs.
_WORD = re.compile(r"[^\s\x00-/:-@\[-`{-~‐-―‘’“”]+")


def clean_terms(terms) -> tuple[list[str], list[str]]:
    """(terms to use, terms that can't be: too long, nothing but punctuation, or over the limit). Blanks and repeats
    (ignoring case) just go; the user's order is kept."""
    out, dropped, seen = [], [], set()
    for t in terms or []:
        t = " ".join(str(t).split())
        if not t or t.casefold() in seen:
            continue
        seen.add(t.casefold())
        (out if _WORD.search(t) and len(t) <= MAX_LEN and len(out) < MAX_TERMS else dropped).append(t)
    return out, dropped


def pattern(term: str) -> re.Pattern:
    return re.compile(r"(?<!\w)" + r"\W{1,3}".join(re.escape(w) for w in _WORD.findall(term)) + r"(?!\w)", re.I)


def in_text(terms: list[str], text: str) -> list[str]:
    return [t for t in terms if pattern(t).search(text)]


def in_pdfs(terms: list[str], db: Path) -> dict[str, set[str]]:
    """{term: uids whose indexed PDF text contains it}. Full-text search narrows the field; it matches word stems
    ("auditing" for "audit"), so each hit is checked against the real text."""
    out: dict[str, set[str]] = {t: set() for t in terms}
    if not terms or not db.exists():
        return out
    con = sqlite3.connect(db, timeout=30)
    try:
        for t in terms:
            rx = pattern(t)
            phrase = '"' + " ".join(_WORD.findall(t)) + '"'
            for uid, body in con.execute("SELECT t.uid, t.body FROM pdf_fts JOIN pdf_text t ON t.rowid = pdf_fts.rowid "
                                         "WHERE pdf_fts MATCH ?", (phrase,)):
                if rx.search(body):
                    out[t].add(uid)
    except sqlite3.Error as e:  # nothing indexed yet, or an unreadable index: titles still match
        log.debug("watchlist PDF search: %s", e)
    finally:
        con.close()
    return out


def match_rows(rows: list[dict], terms: list[str], db: Path) -> dict[str, list[str]]:
    """{row uid: matched terms, in watchlist order} for rows from the register (merged rows count every copy)."""
    if not terms:
        return {}
    # Trying 500 patterns on 5,000 titles takes seconds. A title can only match if it has the term's longest word, so
    # look those up first and try the few patterns that are left.
    by_word: dict[str, list[tuple[int, re.Pattern]]] = {}
    for n, t in enumerate(terms):
        by_word.setdefault(max(re.findall(r"\w+", t.lower()), key=len, default=""), []).append((n, pattern(t)))
    pdf: dict[str, set[int]] = {}
    for n, uids in enumerate(in_pdfs(terms, db).values()):
        for u in uids:
            pdf.setdefault(u, set()).add(n)
    out = {}
    for r in rows:
        text = " | ".join([r.get("title") or "", r.get("ref_no") or "", *(a.get("ref_no") or "" for a in r.get("also", []))])
        hit = {n for w in {"", *re.findall(r"\w+", text.lower())} & by_word.keys() for n, rx in by_word[w] if rx.search(text)}
        hit = hit.union(*(pdf.get(u, ()) for u in r.get("member_uids") or [r["uid"]]))
        if hit:
            out[r["uid"]] = [terms[n] for n in sorted(hit)]
    return out
