"""Source health check: fetch every source and say which are working, quiet, suspicious or failing.

  ok          items in the last --days
  quiet       nothing in --days, but older items are still read: the regulator just hasn't published
  suspicious  the listing answered but held nothing for --long-days: more likely a broken adapter than a silent regulator
  partial     some parts of the source could not be read
  fail        the source raised an error, twice

Usage: python tools/health.py [--days 30] [--report health.md] [--json health.json] [--previous last/health.json]
With --previous (an earlier day's --json) consecutive bad days are counted. Exit code 1 if any source has been bad for
--min-days in a row (default 1, i.e. today is enough). Used by .github/workflows/health.yml (daily, --min-days 2)."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from notified.sources import all_sources  # noqa: E402

# These sites refuse connections from outside India (seen from GitHub's runners: resets, 403s, timeouts),
# though they work normally from Indian networks. The cloud check reports them as "not checked" instead of
# failing; run this script locally (or rely on the app's Sources view) to check them.
INDIA_ONLY_PREFIXES = ("cbic_", "dgft_", "epfo_", "esic_")
# Checked by hand against the regulator's own page; an empty result is right until the regulator publishes again.
KNOWN_QUIET = {
    "nfra_orders": "NFRA's own page lists nothing after 31 Jan 2025 (looked 29 Dec 2026)",
    "nfra_consultation": "NFRA's own page lists nothing after 17 Sep 2024 (looked 29 Dec 2026)",
    "icai_exposure_drafts": "lists only drafts open for comment on ICAI's directory; empty when none is open",
}
BAD = ("fail", "partial", "suspicious")
RETRY_WAIT = 45     # seconds before failed sources get their second try
MAX_GAP_DAYS = 3    # an earlier report older than this says nothing about "in a row"


@dataclass
class Result:
    id: str
    name: str
    group: str
    homepage: str
    status: str
    count: int = 0
    newest: str = ""      # date of the newest item seen, in either window
    detail: str = ""
    seconds: float = 0.0
    days: int = 0         # consecutive days in a BAD state, today included
    since: str = field(default="")   # first of those days


def _newest(items) -> str:
    ds = [i.date for i in items if i.date and i.date <= date.today()]
    return max(ds).isoformat() if ds else ""


def check(src, days: int, long_days: int) -> Result:
    t = time.time()
    res = Result(src.id, src.name, src.group, src.homepage, "ok")
    try:
        items = src.fetch(date.today() - timedelta(days=days))
        res.count, res.newest = len(items), _newest(items)
        if not items:
            older = src.fetch(date.today() - timedelta(days=long_days))
            res.newest = _newest(older)
            if older:
                res.status = "quiet"
            elif src.id in KNOWN_QUIET:
                res.status, res.detail = "quiet", KNOWN_QUIET[src.id]
            else:
                res.status, res.detail = "suspicious", f"listing read, but no items in {long_days} days"
        if src.problems:
            res.status, res.detail = "partial", "; ".join(dict.fromkeys(src.problems))[:300]
    except Exception as e:  # noqa: BLE001 - we want every failure in the report
        res.status, res.detail = "fail", f"{type(e).__name__}: {str(e)[:180]}"
    res.seconds = round(time.time() - t, 1)
    return res


def check_all(sources, days: int, long_days: int, retry_wait: float = RETRY_WAIT) -> list[Result]:
    with ThreadPoolExecutor(max_workers=6) as ex:
        results = {r.id: r for r in ex.map(lambda s: check(s, days, long_days), sources)}
        again = [s for s in sources if results[s.id].status in ("fail", "partial")]
        if again:   # most failures are a site having a bad minute
            time.sleep(retry_wait)
            for s in again:
                s.problems = []
            results.update((r.id, r) for r in ex.map(lambda s: check(s, days, long_days), again))
    order = ("fail", "partial", "suspicious", "quiet", "ok")
    return sorted(results.values(), key=lambda r: (order.index(r.status), r.group, r.name))


def count_days(results: list[Result], previous: dict | None, today: date) -> None:
    """Fill in how many days in a row each bad source has been bad. A second report on one day doesn't add a day."""
    prev, prev_day = {}, None
    if previous:
        prev_day = date.fromisoformat(previous["date"])
        if 0 <= (today - prev_day).days <= MAX_GAP_DAYS:
            prev = {r["id"]: r for r in previous["results"]}
    for r in results:
        if r.status not in BAD:
            continue
        p = prev.get(r.id)
        if p and p["status"] in BAD:
            r.days, r.since = p["days"] + (today > prev_day), p["since"]
        else:
            r.days, r.since = 1, today.isoformat()


def report(results: list[Result], skipped, days: int, today: date) -> str:
    def n(*st):
        return sum(r.status in st for r in results)

    lines = [f"Checked {len(results)} sources on {today:%d %b %Y} (items since {today - timedelta(days=days):%d %b %Y}).", "",
             f"**{n('fail')} failing**, {n('partial')} partly read, {n('suspicious')} suspicious, "
             f"{n('ok')} with new items, {n('quiet')} quiet."]
    if skipped:
        lines += ["", f"Not checked from here ({len(skipped)}): these sites only answer Indian networks. "
                      "Run `python tools/health.py` from India to check them: "
                      + ", ".join(f"`{s.id}`" for s in skipped)]
    bad = [r for r in results if r.status in BAD]
    if bad:
        lines += ["", "| Source | State | Days in a row | Detail | Listing |", "|---|---|---|---|---|"]
        for r in bad:
            detail = r.detail.replace("|", "/").replace("\n", " ")
            lines.append(f"| {r.name} (`{r.id}`) | {r.status} | {r.days} | {detail} | {r.homepage} |")
    lines += ["", "<details><summary>All sources</summary>", "", "| Source | State | Items | Newest seen | Seconds |",
              "|---|---|---|---|---|"]
    lines += [f"| {r.name} | {r.status} | {r.count} | {r.newest or '-'} | {r.seconds:.1f} |" for r in results]
    quiet = [r for r in results if r.status == "quiet" and r.detail]
    if quiet:
        lines += ["", *(f"- {r.name}: {r.detail}" for r in quiet)]
    return "\n".join([*lines, "", "</details>"])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--long-days", type=int, default=400, help="nothing in this many days is suspicious")
    ap.add_argument("--report", default="health.md")
    ap.add_argument("--json", default="", help="also write the results here, for a later --previous")
    ap.add_argument("--previous", default="", help="an earlier --json file (ignored if missing)")
    ap.add_argument("--min-days", type=int, default=1, help="exit 1 only for sources bad this many days in a row")
    ap.add_argument("--only", default="", help="comma-separated source ids")
    ap.add_argument("--outside-india", action="store_true",
                    help="running outside India (e.g. GitHub Actions): skip sites that block foreign traffic")
    a = ap.parse_args()
    sources = [s for s in all_sources() if not a.only or s.id in a.only.split(",")]
    skipped = [s for s in sources if a.outside_india and s.id.startswith(INDIA_ONLY_PREFIXES)]
    sources = [s for s in sources if s not in skipped]
    today = date.today()

    results = check_all(sources, a.days, a.long_days)
    previous = None
    if a.previous and Path(a.previous).exists():
        try:
            previous = json.loads(Path(a.previous).read_text(encoding="utf-8"))
        except ValueError:
            print(f"ignoring unreadable {a.previous}")
    count_days(results, previous, today)
    text = report(results, skipped, a.days, today)
    Path(a.report).write_text(text, encoding="utf-8")
    if a.json:
        Path(a.json).write_text(json.dumps({"date": today.isoformat(), "results": [asdict(r) for r in results]}, indent=1),
                                encoding="utf-8")

    bad = [r for r in results if r.status in BAD]
    lasting = sorted(r.id for r in bad if r.days >= a.min_days)
    before = sorted(r["id"] for r in (previous or {}).get("results", []) if r["days"] >= a.min_days)
    print("\n".join(text.splitlines()[:3]))
    for r in bad:
        print(f"{r.status.upper()} {r.id} (day {r.days}): {r.detail}")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"state={'lasting' if lasting else 'new' if bad else 'ok'}\nchanged={str(lasting != before).lower()}\n")
    return 1 if lasting else 0


if __name__ == "__main__":
    sys.exit(main())
