"""Find Recruitee and Breezy job boards in the Common Crawl URL index.

These ATSs publish a free JSON feed per company but no list of companies, so the
hourly collector (app/discovery_feed.py) can only sweep boards whose names it
knows. Common Crawl's public index lists the pages its crawler saw, so the board
names can be read from page addresses like jobs.smartrecruiters.com/<Company>/...
or <company>.recruitee.com (SmartRecruiters patterns are kept for a later
decision, but its API host's robots.txt turns automated readers away, so it
is not harvested by default). Nothing is fetched from the ATSs here; the collector
checks each board later and rests the ones that are gone.

Read-only on the index, one request at a time with a pause between requests
(the index asks users not to overload it). Writes one file per ATS:

    <out-dir>/harvest_<ats>.json   {"slugs": {slug: {"pages": n}}, "collections": [...], "made": iso}

Run it (weekly is plenty):
    python scripts/harvest_board_slugs.py                       # into ~/.job_tracker/discovery_cache
    python scripts/harvest_board_slugs.py --out-dir /tmp/h --max-pages 3   # a short sample
"""
import argparse
import json
import os
import re
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.discovery_feed import CACHE_DIR, HARVEST_ATS, valid_harvest_slug  # noqa: E402

INDEX = "https://index.commoncrawl.org"
USER_AGENT = "job-tracker-board-harvest/1.0 (personal job search; one request at a time)"
# Index URL patterns per ATS.
PATTERNS = {
    "smartrecruiters": ["jobs.smartrecruiters.com/*", "careers.smartrecruiters.com/*"],
    "recruitee": ["*.recruitee.com"],
    "breezy": ["*.breezy.hr"],
}
# Host labels and path segments that are the vendor's own pages, not a company board.
NOT_BOARDS = {
    "smartrecruiters": {"sr-jobs", "oneclick-ui", "ni", "job", "jobs", "search", "static", "assets", "api",
                        "app", "login", "signin", "privacy", "terms", "cookies", "robots.txt", "sitemap",
                        "sitemap.xml", "favicon.ico", "en", "public", "embed", "widget", "widgets"},
    "recruitee": {"www", "app", "api", "blog", "support", "help", "careers", "status", "docs", "cdn",
                  "assets", "static", "partners", "marketplace", "developers", "academy", "go", "mail"},
    "breezy": {"www", "app", "api", "blog", "support", "help", "assets", "static", "status", "docs",
               "marketing", "attachments", "cdn", "go", "mail", "developer", "developers"},
}


def slug_from_url(ats: str, url: str) -> Optional[str]:
    """The board's name in one indexed page address, or None for vendor pages."""
    try:
        parts = urlsplit(url if "://" in url else "https://" + url)
    except ValueError:
        return None
    host = (parts.hostname or "").lower()
    if ats == "smartrecruiters":
        if host not in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com"):
            return None
        segment = (parts.path.strip("/").split("/") or [""])[0]
        if not segment or segment.lower() in NOT_BOARDS[ats] or not valid_harvest_slug(ats, segment):
            return None
        return segment
    suffix = {"recruitee": ".recruitee.com", "breezy": ".breezy.hr"}[ats]
    if not host.endswith(suffix):
        return None
    label = host[: -len(suffix)]
    if "." in label or label in NOT_BOARDS[ats] or not valid_harvest_slug(ats, label):
        return None
    return label


def newest_collections(get_json: Callable[[str], object], count: int) -> List[str]:
    info = get_json(f"{INDEX}/collinfo.json")
    ids = [c.get("id") for c in info if isinstance(c, dict) and re.fullmatch(r"CC-MAIN-\d{4}-\d{2}", str(c.get("id")))]
    return ids[:count]


def harvest(ats: str, collections: Iterable[str], get_text: Callable[[str, dict], str],
            max_pages: int, pause: float, log=print) -> Counter:
    """Slug -> number of indexed pages that named it, over all patterns and collections."""
    found: Counter = Counter()
    for collection in collections:
        for pattern in PATTERNS[ats]:
            base = {"url": pattern, "output": "json", "fl": "url"}
            try:
                pages = int(json.loads(get_text(f"{INDEX}/{collection}-index",
                                                dict(base, showNumPages="true"))).get("pages", 0))
            except Exception as exc:
                log(f"  {ats} {collection} {pattern}: page count failed ({type(exc).__name__})")
                time.sleep(pause)
                continue
            time.sleep(pause)
            for page in range(min(pages, max_pages)):
                try:
                    text = get_text(f"{INDEX}/{collection}-index", dict(base, page=str(page)))
                except Exception as exc:
                    log(f"  {ats} {collection} {pattern} page {page}: failed ({type(exc).__name__})")
                    time.sleep(pause * 4)
                    continue
                for line in text.splitlines():
                    try:
                        slug = slug_from_url(ats, json.loads(line).get("url") or "")
                    except ValueError:
                        continue
                    if slug:
                        found[slug] += 1
                time.sleep(pause)
            log(f"  {ats} {collection} {pattern}: {min(pages, max_pages)} of {pages} pages read, "
                f"{len(found)} boards so far")
    return found


def write_harvest(out_dir: Path, ats: str, found: Counter, collections: List[str]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"harvest_{ats}.json"
    data = {"slugs": {s: {"pages": n} for s, n in sorted(found.items())},
            "collections": list(collections), "made": datetime.now(timezone.utc).isoformat()}
    fd, tmp = tempfile.mkstemp(dir=str(out_dir), prefix=f".harvest_{ats}", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle)
    os.replace(tmp, str(path))
    return path


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--ats", default=",".join(HARVEST_ATS))
    p.add_argument("--out-dir", default=str(CACHE_DIR))
    p.add_argument("--collections", type=int, default=2, help="newest Common Crawl crawls to read")
    p.add_argument("--max-pages", type=int, default=30, help="index pages per pattern and crawl")
    p.add_argument("--pause", type=float, default=2.0, help="seconds between index requests")
    args = p.parse_args(argv)

    import requests

    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT

    def get_text(url, params=None):
        for attempt in range(3):
            r = session.get(url, params=params, timeout=90)
            if r.status_code in (429, 503):
                time.sleep(args.pause * (5 + 10 * attempt))
                continue
            if r.status_code == 404:  # no captures for this pattern in this crawl
                return '{"pages": 0}' if params and params.get("showNumPages") else ""
            r.raise_for_status()
            return r.text
        raise RuntimeError(f"index busy (HTTP {r.status_code})")

    import urllib.robotparser

    robots = urllib.robotparser.RobotFileParser()
    robots.parse(get_text(f"{INDEX}/robots.txt").splitlines())
    if not robots.can_fetch(USER_AGENT, f"{INDEX}/CC-MAIN-2026-01-index?url=x"):
        print("index.commoncrawl.org robots.txt disallows the index API; nothing read")
        return 1
    collections = newest_collections(lambda u: json.loads(get_text(u)), args.collections)
    per_ats = len(collections) * sum(1 + args.max_pages for _ in PATTERNS[HARVEST_ATS[0]])
    print(f"crawls: {', '.join(collections)}; at most {2 + per_ats * len(HARVEST_ATS)} index requests, "
          f"{args.pause:g} s apart")
    print(f"crawls: {', '.join(collections)}")
    for ats in [a.strip() for a in args.ats.split(",") if a.strip() in HARVEST_ATS]:
        found = harvest(ats, collections, get_text, args.max_pages, args.pause)
        path = write_harvest(Path(args.out_dir).expanduser(), ats, found, collections)
        print(f"{ats}: {len(found)} boards -> {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
