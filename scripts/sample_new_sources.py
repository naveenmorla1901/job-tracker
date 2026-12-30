"""Read-only sample: how many fresh US DS/ML/AI roles the harvested boards hold.

Reads a few boards per ATS from a harvest folder (scripts/harvest_board_slugs.py
--out-dir), with the collector's own pacing, parsers and screens, and prints
counts. Writes nothing and touches no tracker state or database.

    python scripts/sample_new_sources.py --harvest-dir /tmp/h --boards 60

Before a vendor's boards are read, the first sampled board's robots.txt is
checked; a vendor whose rules disallow the feed path is skipped. Requests:
1 robots.txt + at most --boards feed reads per vendor, 1 s apart.

With --watch-dates it also reads up to --watch-boards Greenhouse, Ashby and
Lever boards the fast watcher watches (0.3 s apart per ATS) and counts
postings whose date did not parse.
"""
import argparse
import random
import urllib.robotparser
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import discovery_feed as d  # noqa: E402


def robots_allow(url: str, get=None) -> str:
    """'allowed', 'disallowed' or 'unreadable' for url, by its host's robots.txt (rules for *)."""
    import requests
    from urllib.parse import urlsplit

    parts = urlsplit(url)
    get = get or (lambda u: requests.get(u, headers=d.HEADERS, timeout=20))
    try:
        r = get(f"{parts.scheme}://{parts.netloc}/robots.txt")
    except Exception:
        return "unreadable"
    if r.status_code in (404, 410):
        return "allowed"  # no robots.txt: no rules
    if r.status_code != 200:
        return "unreadable"
    parser = urllib.robotparser.RobotFileParser()
    parser.parse(r.text.splitlines())
    return "allowed" if parser.can_fetch("*", url) else "disallowed"


def sample_harvest(harvest_dir: Path, boards: int, days: float, seed: int = 7, robots=robots_allow) -> None:
    http = d.Http()
    now = d.utcnow()
    covered = d.covered_boards()
    rng = random.Random(seed)
    for ats in d.HARVEST_ATS:
        slugs = [s for s in d.load_harvested(ats, harvest_dir)
                 if s.lower() not in covered.get(ats, set())]
        picked = rng.sample(slugs, min(boards, len(slugs)))
        if picked:
            verdict = robots(d.BOARD_URLS[ats].format(slug=quote(picked[0], safe="")))
            print(f"== {ats}: robots.txt {verdict}")
            if verdict != "allowed":
                print(f"   {ats} skipped")
                continue
        status_counts, dropped = Counter(), Counter()
        postings = kept = fresh1 = 0
        examples = []
        for slug in picked:
            status, data = http.get(d.BOARD_URLS[ats].format(slug=quote(slug, safe="")), group=ats)
            status_counts[status] += 1
            if status != 200:
                continue
            for p in d.PARSERS[ats](data, slug):
                postings += 1
                reason = d.drop_reason(p, now, days)
                if reason:
                    dropped[reason] += 1
                    continue
                kept += 1
                if p["posted"] and (now - p["posted"]).total_seconds() <= 86400:
                    fresh1 += 1
                if len(examples) < 4:
                    examples.append(f"{p['company'][:25]} | {p['title'][:45]} | {p['location'][:25]}")
        print(f"== {ats}: {len(slugs)} boards in list, {len(picked)} sampled, answers {dict(status_counts)}")
        print(f"   postings {postings}, kept (DS/ML/AI, US, <= {days:g} d) {kept}, of them <= 1 d {fresh1}")
        print(f"   dropped: {dict(dropped.most_common(5))}")
        for line in examples:
            print(f"   e.g. {line}")


def watch_dates(per_ats: int = 40) -> None:
    from app.alerts import AlertConfig
    from app.fast_watch import FastConfig, FastWatcher, fetch_board

    watcher = FastWatcher(FastConfig(AlertConfig({})), sender=lambda *a: None)
    last = defaultdict(float)
    jobs, undated, failed = Counter(), Counter(), Counter()
    taken = Counter()
    for board in watcher.boards:
        if board.ats not in ("greenhouse", "ashby", "lever") or taken[board.ats] >= per_ats:
            continue
        taken[board.ats] += 1
        wait = last[board.ats] + 0.3 - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        last[board.ats] = time.monotonic()
        try:
            for job in fetch_board(board):
                jobs[board.ats] += 1
                if job.get("posted") is None:
                    undated[board.ats] += 1
        except Exception:
            failed[board.ats] += 1
    print("== fast watcher boards: postings / no readable date / boards failed")
    for ats in sorted(jobs):
        print(f"   {ats}: {jobs[ats]} / {undated[ats]} / {failed[ats]}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--harvest-dir", type=Path)
    p.add_argument("--boards", type=int, default=60, help="boards sampled per ATS")
    p.add_argument("--days", type=float, default=3)
    p.add_argument("--watch-dates", action="store_true")
    p.add_argument("--watch-boards", type=int, default=40, help="boards per ATS for --watch-dates")
    args = p.parse_args(argv)
    if args.harvest_dir:
        sample_harvest(args.harvest_dir, args.boards, args.days)
    if args.watch_dates:
        watch_dates(args.watch_boards)
    return 0


if __name__ == "__main__":
    sys.exit(main())
