"""
New DS / ML / AI postings from sources the company scrapers don't cover.

Three sources, all public and read-only:

* ``ats_sweep``: every public Greenhouse, Lever and Ashby job board in the
  upstreamit slug list (github.com/ElliotGbaum/upstreamit, refreshed nightly,
  about 34,000 boards), except boards a tracker scraper already reads.
  Boards that have shown a DS / ML / AI title are "hot" and checked every run;
  the rest are checked in turn, oldest first, so each one comes round every
  ``cold_hours``. Boards that answer 404 rest for a week.
* ``hn``: Hacker News "Ask HN: Who is hiring?" comments from the current month
  and YC companies' job posts, through the Algolia HN API.
* ``workable``: Workable's cross-company job search (jobs.workable.com), which
  covers every employer on Workable without a list of boards.

Rows it adds carry ``raw_data["found_by"]`` = the source name, so the site can
tag them and ``/api/jobs/latest?source=...`` can list them. Like the
changedetection importer it never touches a row the tracker already has and
never marks anything inactive.

    python scripts/import_discovery.py --dry-run --measure   # counts, writes nothing
    python scripts/import_discovery.py                       # add the new jobs

State (which boards are hot, when each was checked) lives in
``~/.job_tracker/discovery_state.json``; slug lists are cached a day in
``~/.job_tracker/discovery_cache/``.
"""
import html
import json
import logging
import os
import re
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Set, Tuple
from urllib.parse import quote, unquote

from app.job_dedupe import url_key
from app.job_sources import (
    FOUND_BY_KEY,
    SOURCE_ATS_SWEEP,
    SOURCE_HN,
    SOURCE_OPEN_FEED,
    SOURCE_WORKABLE,
)
from app.job_signals import NON_US, classify_location
from app.role_families import DEFAULT_FAMILIES, classify_family

logger = logging.getLogger("job_tracker.discovery")

ROOT = Path(__file__).resolve().parent.parent
SCRAPERS_DIR = ROOT / "app" / "scrapers"
HOME = Path(os.environ.get("JOB_TRACKER_HOME") or (Path.home() / ".job_tracker"))
STATE_FILE = HOME / "discovery_state.json"
CACHE_DIR = HOME / "discovery_cache"

SLUG_BASE = "https://raw.githubusercontent.com/ElliotGbaum/upstreamit/main/data/slugs/"
SWEEP_ATS = ("greenhouse", "lever", "ashby")
# Boards with no public slug list: scripts/harvest_board_slugs.py finds their
# names in the Common Crawl URL index and writes CACHE_DIR/harvest_<ats>.json.
# With no such file an ATS is simply not swept. SmartRecruiters is left out:
# api.smartrecruiters.com's robots.txt turned an automated reader away (Dec 30).
HARVEST_ATS = ("recruitee", "breezy")
ALL_SWEEP_ATS = SWEEP_ATS + HARVEST_ATS

BOARD_URLS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
    "lever": "https://api.lever.co/v0/postings/{slug}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
    # first 100 postings, newest first
    "smartrecruiters": "https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100",
    "recruitee": "https://{slug}.recruitee.com/api/offers/",
    "breezy": "https://{slug}.breezy.hr/json",
}
HN_API = "https://hn.algolia.com/api/v1/search_by_date"
# github.com/Riley-Dorrington/job-board-data: ~1M ATS postings, refreshed daily.
# Only platforms whose first_seen dates hold up (checked Dec 24, 2026: every
# Workable row was "first seen" in the last 3 days and no iCIMS row was, so
# both are left out) and that no other source here reads. Workday is left out
# because the tracker's own Workday scrapers store those jobs under other links.
OPEN_FEED_BASE = "https://raw.githubusercontent.com/Riley-Dorrington/job-board-data/main/data/chunks"
OPEN_FEED_ATS = ("Paylocity", "BambooHR")
OPEN_FEED_EVERY_HOURS = 20
WORKABLE_SEARCH = "https://jobs.workable.com/api/v1/jobs"
WORKABLE_QUERIES = ("data scientist", "machine learning", "ai engineer", "llm", "mlops",
                    "applied scientist")

HEADERS = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/131.0 Safari/537.36",
}

DEFAULT_DAYS = 3          # board postings: how old a posting may be
HN_DAYS = 14              # HN comments: the monthly thread stays useful longer
HOT_DAYS = 21             # a board stays hot this long after its last DS/ML/AI title
HOT_HOURS = 3             # a hot board is read again once it is this old
DEAD_DAYS = 30            # a 404 board rests this long; each repeat 404 doubles it
DEAD_MAX_DAYS = 180
DEFAULT_COLD_HOURS = 12   # every cold board comes round at least this often
DEFAULT_MAX_COLD = 8000   # cold boards per run; the run's time limit usually stops first
DEFAULT_WORKERS = 6

# Seconds between two requests to the same ATS. Dec 26 full count on Oracle:
# 8 parallel workers with no spacing got 14,682 Greenhouse and 1,486 Ashby
# refusals (429). One request per ATS at a time, this far apart, and each 429
# doubles the gap (up to MAX_PACE_SECONDS) for the rest of the run.
PACE_SECONDS = {"greenhouse": 0.8, "lever": 0.5, "ashby": 0.8, "workable": 3.0, "hn": 0.5,
                "smartrecruiters": 1.0, "recruitee": 1.0, "breezy": 1.0}
MAX_PACE_SECONDS = 10.0

COLUMBUS_RE = re.compile(r"\bcolumbus\b|dublin,?\s*oh|\bohio\b|,\s*oh\b|westerville|"
                         r"new albany|worthington|grove city|hilliard", re.I)
# Same idea as the job-feed's title_exclude: hands-on DS / ML / AI roles only,
# not leadership, product, marketing or entry-level posts that mention AI.
TITLE_EXCLUDE_RE = re.compile(
    r"\b(intern|internship|junior|jr|entry[\s-]level|early career|new grad|graduate|co-op|student|"
    r"director|vice president|vp|svp|evp|head of|chief|principal|staff|manager|"
    r"professor|faculty|postdoc|clearance|ts/sci|polygraph|sales|account exec\w*|recruit\w*|"
    r"designer|marketing|seo|content|coordinator|product (manager|lead|owner)|"
    r"program manager|project manager|analyst|enablement|transformation|strategy|strategist|"
    r"evangelist|go-to-market|growth lead)\b", re.I)
REMOTE_RE = re.compile(r"\bremote\b|anywhere|work from home|\bwfh\b|distributed", re.I)


# ---------------------------------------------------------------------------
# Small helpers (pure)
# ---------------------------------------------------------------------------
def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def parse_when(value) -> Optional[datetime]:
    """Naive UTC datetime from an ISO string, epoch seconds or epoch ms."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        seconds = value / 1000.0 if value > 1e11 else float(value)
        try:
            return datetime.fromtimestamp(seconds, tz=timezone.utc).replace(tzinfo=None)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if text.isdigit():
        return parse_when(int(text))
    # Recruitee: "2026-12-29 14:05:11 UTC"
    text = re.sub(r"\s*(UTC|GMT)$", "+00:00", text)
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        try:
            from dateutil.parser import isoparse
            parsed = isoparse(text)
        except Exception:
            return None
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def strip_html(text: str) -> str:
    text = re.sub(r"(?i)<br\s*/?>|</p>|<p>", "\n", text or "")
    text = re.sub(r"<[^>]+>", " ", text)
    text = html.unescape(text)
    return re.sub(r"[ \t]+", " ", text).strip()


def pretty_slug(slug: str) -> str:
    words = re.split(r"[-_.\s]+", slug or "")
    return " ".join(w.capitalize() for w in words if w) or slug


def is_columbus_or_remote(location: str) -> Tuple[bool, bool]:
    loc = location or ""
    return bool(COLUMBUS_RE.search(loc)), bool(REMOTE_RE.search(loc))


# ---------------------------------------------------------------------------
# Which boards the tracker already reads
# ---------------------------------------------------------------------------
_BOARD_REF_RE = {
    "greenhouse": re.compile(
        r"(?:boards(?:-api)?\.greenhouse\.io/(?:v1/boards/)?|job-boards\.greenhouse\.io/|"
        r"greenhouse\.io/embed/job_board\?for=|greenhouse_board\(\s*['\"]|"
        r"(?:board_token|GREENHOUSE_BOARD|BOARD_TOKEN|board)\s*=\s*['\"])([A-Za-z0-9_.-]+)"),
    "lever": re.compile(r"(?:jobs\.lever\.co/|api\.lever\.co/v0/postings/)([A-Za-z0-9_.-]+)"),
    "ashby": re.compile(
        r"(?:jobs\.ashbyhq\.com/|posting-api/job-board/|ashby_board\(\s*['\"])([A-Za-z0-9_.%-]+)"),
    "smartrecruiters": re.compile(
        r"(?:api\.smartrecruiters\.com/v1/companies/|(?:jobs|careers)\.smartrecruiters\.com/)([A-Za-z0-9_-]+)"),
    "recruitee": re.compile(r"([a-z0-9-]+)\.recruitee\.com"),
    "breezy": re.compile(r"([a-z0-9-]+)\.breezy\.hr"),
}


# ats_boards helpers: fetch_greenhouse_jobs("stripe", roles, days)
_FETCH_CALL_RE = re.compile(
    r"fetch_(greenhouse|lever|ashby|smartrecruiters|breezy)_jobs\(\s*['\"]([^'\"]+)['\"]")


def covered_boards(scrapers_dir: Path = SCRAPERS_DIR) -> Dict[str, Set[str]]:
    """Board slugs a tracker scraper already reads, per ATS (lower case).

    Scraper module names count too: ``stripe.py`` covers a ``stripe`` board on
    any ATS, which errs towards skipping a board rather than doubling it.
    """
    covered = {ats: set() for ats in set(ALL_SWEEP_ATS) | set(_BOARD_REF_RE)}
    modules = set()
    for path in Path(scrapers_dir).glob("*.py"):
        name = path.stem
        if name.startswith("_"):
            continue
        modules.add(name.lower())
        modules.add(re.sub(r"_careers$", "", name.lower()))
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for ats, pattern in _BOARD_REF_RE.items():
            for slug in pattern.findall(text):
                covered[ats].add(unquote(slug).lower().strip("."))
        for ats, slug in _FETCH_CALL_RE.findall(text):
            covered[ats].add(unquote(slug).lower().strip())
    for ats in SWEEP_ATS:
        covered[ats] |= modules
    return covered


# ---------------------------------------------------------------------------
# Parsers: one board's JSON -> postings (dicts with a fixed shape)
# ---------------------------------------------------------------------------
def _posting(source, ats, job_id, title, company, location, url, posted, remote=False,
             country="", description="", board=""):
    return {
        "source": source, "ats": ats, "job_id": str(job_id), "title": (title or "").strip(),
        "company": (company or "").strip(), "location": (location or "").strip(),
        "url": (url or "").strip(), "posted": posted, "remote": bool(remote),
        "country": (country or "").strip(), "description": description or "", "board": board,
    }


def parse_greenhouse(data, slug: str) -> List[dict]:
    out = []
    for job in (data or {}).get("jobs") or []:
        if not isinstance(job, dict) or not job.get("id"):
            continue
        loc = (job.get("location") or {}).get("name") if isinstance(job.get("location"), dict) else ""
        offices = [o.get("location") or o.get("name") for o in job.get("offices") or [] if isinstance(o, dict)]
        location = loc or "; ".join(x for x in offices if x)
        # first_published is when the posting went live; updated_at moves on every edit.
        posted = parse_when(job.get("first_published"))
        out.append(_posting(SOURCE_ATS_SWEEP, "greenhouse", f"gh-{job['id']}", job.get("title"),
                            job.get("company_name") or pretty_slug(slug), location,
                            job.get("absolute_url"), posted, board=slug))
    return out


def parse_lever(data, slug: str) -> List[dict]:
    out = []
    for job in data if isinstance(data, list) else []:
        if not isinstance(job, dict) or not job.get("id"):
            continue
        cats = job.get("categories") or {}
        locs = cats.get("allLocations") or ([cats.get("location")] if cats.get("location") else [])
        location = "; ".join(str(x) for x in locs if x)
        remote = str(job.get("workplaceType") or "").lower() == "remote"
        if remote and "remote" not in location.lower():
            location = (location + " (Remote)").strip()
        out.append(_posting(SOURCE_ATS_SWEEP, "lever", f"lever-{job['id']}", job.get("text"),
                            pretty_slug(slug), location, job.get("hostedUrl"),
                            parse_when(job.get("createdAt")), remote=remote,
                            country=job.get("country") or "", board=slug))
    return out


def parse_ashby(data, slug: str) -> List[dict]:
    out = []
    for job in (data or {}).get("jobs") or []:
        if not isinstance(job, dict) or not job.get("id"):
            continue
        if job.get("isListed") is False:
            continue
        places = [job.get("location")] + [s.get("location") for s in job.get("secondaryLocations") or []
                                          if isinstance(s, dict)]
        location = "; ".join(str(x) for x in places if x)
        remote = bool(job.get("isRemote")) or str(job.get("workplaceType") or "").lower() == "remote"
        if remote and "remote" not in location.lower():
            location = (location + " (Remote)").strip()
        country = (((job.get("address") or {}).get("postalAddress") or {}).get("addressCountry") or "")
        out.append(_posting(SOURCE_ATS_SWEEP, "ashby", f"ashby-{job['id']}", job.get("title"),
                            pretty_slug(slug), location, job.get("jobUrl"),
                            parse_when(job.get("publishedAt")), remote=remote,
                            country=country, board=slug))
    return out


def parse_smartrecruiters(data, slug: str) -> List[dict]:
    out = []
    for job in (data or {}).get("content") or []:
        if not isinstance(job, dict) or not job.get("id"):
            continue
        loc = job.get("location") if isinstance(job.get("location"), dict) else {}
        location = loc.get("fullLocation") or ", ".join(
            str(x) for x in (loc.get("city"), loc.get("region")) if x)
        remote = bool(loc.get("remote"))
        if remote and "remote" not in location.lower():
            location = (location + " (Remote)").strip()
        company = (job.get("company") or {}).get("name") if isinstance(job.get("company"), dict) else ""
        out.append(_posting(SOURCE_ATS_SWEEP, "smartrecruiters", f"sr-{job['id']}", job.get("name"),
                            company or pretty_slug(slug), location,
                            f"https://jobs.smartrecruiters.com/{slug}/{job['id']}",
                            parse_when(job.get("releasedDate")), remote=remote,
                            country=loc.get("country") or "", board=slug))
    return out


def parse_recruitee(data, slug: str) -> List[dict]:
    out = []
    for job in (data or {}).get("offers") or []:
        if not isinstance(job, dict) or not job.get("id"):
            continue
        if job.get("status") not in (None, "published"):
            continue
        location = job.get("location") or ", ".join(
            str(x) for x in (job.get("city"), job.get("state_name") or job.get("state_code")) if x)
        remote = bool(job.get("remote"))
        if remote and "remote" not in location.lower():
            location = (location + " (Remote)").strip()
        out.append(_posting(SOURCE_ATS_SWEEP, "recruitee", f"recruitee-{job['id']}", job.get("title"),
                            job.get("company_name") or pretty_slug(slug), location,
                            job.get("careers_url") or f"https://{slug}.recruitee.com/o/{job.get('slug') or job['id']}",
                            parse_when(job.get("published_at") or job.get("created_at")), remote=remote,
                            country=job.get("country_code") or job.get("country") or "", board=slug))
    return out


def parse_breezy(data, slug: str) -> List[dict]:
    out = []
    for job in data if isinstance(data, list) else []:
        if not isinstance(job, dict) or not job.get("id"):
            continue
        loc = job.get("location") if isinstance(job.get("location"), dict) else {}
        country = loc.get("country") if isinstance(loc.get("country"), dict) else {}
        location = loc.get("name") or ", ".join(
            str(x) for x in (loc.get("city"), (loc.get("state") or {}).get("name")
                             if isinstance(loc.get("state"), dict) else loc.get("state")) if x)
        remote = bool(loc.get("is_remote"))
        if remote and "remote" not in location.lower():
            location = (location + " (Remote)").strip()
        company = (job.get("company") or {}).get("name") if isinstance(job.get("company"), dict) else ""
        out.append(_posting(SOURCE_ATS_SWEEP, "breezy", f"breezy-{job['id']}", job.get("name"),
                            company or pretty_slug(slug), location,
                            job.get("url") or f"https://{slug}.breezy.hr/p/{job['id']}",
                            parse_when(job.get("published_date")), remote=remote,
                            country=country.get("id") or country.get("name") or "", board=slug))
    return out


PARSERS = {"greenhouse": parse_greenhouse, "lever": parse_lever, "ashby": parse_ashby,
           "smartrecruiters": parse_smartrecruiters, "recruitee": parse_recruitee, "breezy": parse_breezy}


def _first(d: dict, *keys):
    for key in keys:
        value = d.get(key)
        if value not in (None, "", [], {}):
            return value
    return None


def _workable_location(job: dict) -> str:
    def one(loc):
        if isinstance(loc, str):
            return loc
        if isinstance(loc, dict):
            parts = [loc.get("city"), loc.get("subregion") or loc.get("region") or loc.get("state"),
                     loc.get("countryName") or loc.get("country")]
            return ", ".join(str(p) for p in parts if p)
        return ""
    locs = job.get("locations")
    if isinstance(locs, list) and locs:
        text = "; ".join(x for x in (one(l) for l in locs) if x)
    else:
        text = one(job.get("location"))
    workplace = str(job.get("workplace") or job.get("workplaceType") or "").lower()
    if (workplace == "remote" or job.get("remote") is True) and "remote" not in text.lower():
        text = (text + " (Remote)").strip()
    return text


def parse_workable_search(data) -> List[dict]:
    """jobs.workable.com search results. Field names are read loosely."""
    out = []
    jobs = data.get("jobs") if isinstance(data, dict) else data
    for job in jobs if isinstance(jobs, list) else []:
        if not isinstance(job, dict):
            continue
        job_id = _first(job, "id", "shortcode", "code")
        title = _first(job, "title", "name")
        if not job_id or not title:
            continue
        company = job.get("company")
        if isinstance(company, dict):
            company = _first(company, "title", "name") or ""
        url = _first(job, "url", "applyUrl", "shareUrl", "application_url")
        if not url and job.get("shortcode"):
            url = f"https://apply.workable.com/j/{job['shortcode']}"
        posted = parse_when(_first(job, "created", "published", "publishedAt", "created_at",
                                   "datePosted", "updated"))
        location = _workable_location(job)
        out.append(_posting(SOURCE_WORKABLE, "workable", f"wk-{job_id}", title, company or "",
                            location, url, posted, remote="remote" in location.lower(),
                            description=strip_html(str(_first(job, "description", "summary") or ""))))
    return out


def workable_next_token(data) -> Optional[str]:
    if not isinstance(data, dict):
        return None
    token = _first(data, "nextPageToken", "next_page_token", "nextPage", "next")
    return str(token) if token else None


# Hacker News -----------------------------------------------------------------
_HN_SPLIT_RE = re.compile(r"\s+\|\s+|\s+\u2022\s+|\s+-\s+(?=[A-Z])")


def parse_hn_comment(hit: dict, story_id) -> Optional[dict]:
    """A top-level "Who is hiring" comment -> one posting, or None.

    The convention is a first line like ``Acme | ML Engineer | Remote (US) |
    Full-time``. The company is the first part; the title is the first part
    after it that reads as a DS / ML / AI role.
    """
    if not isinstance(hit, dict):
        return None
    if str(hit.get("parent_id")) != str(story_id):
        return None
    text = strip_html(hit.get("comment_text") or "")
    if not text:
        return None
    header = text.split("\n", 1)[0].strip()[:400]
    parts = [p.strip(" ,;") for p in _HN_SPLIT_RE.split(header) if p.strip(" ,;")]
    if len(parts) < 2:
        return None
    company = re.sub(r"\s*\(.*?\)\s*$", "", parts[0]).strip()[:120]
    role_parts = [p for p in parts[1:] if classify_family(p)]
    if not role_parts:
        return None
    title = role_parts[0][:255]
    location = "; ".join(p for p in parts[1:] if p not in role_parts and (
        classify_location(p) != "unclear" or REMOTE_RE.search(p) or "onsite" in p.lower()))[:255]
    item = hit.get("objectID") or hit.get("story_id")
    return _posting(SOURCE_HN, "hn", f"hn-{item}", title, company, location or header[:255],
                    f"https://news.ycombinator.com/item?id={item}",
                    parse_when(hit.get("created_at_i") or hit.get("created_at")),
                    remote=bool(REMOTE_RE.search(header)), description=text[:20000])


_HN_JOB_TITLE_RE = re.compile(r"^(?P<company>.+?)\s*(?:\((?:YC|S|W|F)[^)]*\))?\s+(?:is\s+)?hiring\b[:\s-]*(?P<role>.*)$",
                              re.I)


def parse_hn_job_story(hit: dict) -> Optional[dict]:
    """A YC company's HN job post ("Acme (YC W24) is hiring ML engineers")."""
    if not isinstance(hit, dict):
        return None
    title = (hit.get("title") or "").strip()
    match = _HN_JOB_TITLE_RE.match(title)
    if not match:
        return None
    role = match.group("role").strip() or title
    if not classify_family(role):
        return None
    item = hit.get("objectID")
    url = hit.get("url") or f"https://news.ycombinator.com/item?id={item}"
    return _posting(SOURCE_HN, "hn-job", f"hn-{item}", role[:255],
                    match.group("company").strip()[:120], "", url,
                    parse_when(hit.get("created_at_i") or hit.get("created_at")),
                    remote=bool(REMOTE_RE.search(title)))


def pick_hiring_story(hits: Iterable[dict]) -> Optional[dict]:
    """The newest "Ask HN: Who is hiring?" story among whoishiring's posts."""
    stories = [h for h in hits or [] if isinstance(h, dict)
               and re.match(r"ask hn: who is hiring\?", (h.get("title") or ""), re.I)]
    stories.sort(key=lambda h: h.get("created_at_i") or 0, reverse=True)
    return stories[0] if stories else None


# ---------------------------------------------------------------------------
# Selection
# ---------------------------------------------------------------------------
def drop_reason(posting: dict, now: datetime, days: float) -> Optional[str]:
    """Why a posting is left out, or None to keep it."""
    title = posting.get("title") or ""
    if not any(f in DEFAULT_FAMILIES for f in classify_family(title)):
        return "not DS/ML/AI"
    if TITLE_EXCLUDE_RE.search(title):
        return "senior leadership, entry level or non-technical title"
    country = (posting.get("country") or "").upper()
    if country and country not in ("US", "USA", "UNITED STATES", "UNITED STATES OF AMERICA"):
        return "outside US"
    location = (posting.get("location") or "").strip()
    region = classify_location(location)
    if region == NON_US:
        return "outside US"
    if (region != "us" and location and not posting.get("remote") and not REMOTE_RE.search(location)
            and not re.search(r"not specified|n/?a|multiple|various|locations", location, re.I)):
        return "location not recognised as US"
    posted = posting.get("posted")
    if posted is None:
        return "no posting date"
    if posted > now + timedelta(hours=6):
        posted = now
    if now - posted > timedelta(days=days):
        return "too old"
    return None


def posting_to_job(posting: dict) -> dict:
    """The tracker's job dict for a kept posting."""
    posted = posting.get("posted")
    return {
        "job_id": posting["job_id"],
        "job_title": posting["title"][:255],
        "location": posting.get("location") or "N/A",
        "job_url": posting.get("url") or "",
        "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
        "employment_type": "N/A",
        "description": posting.get("description") or "",
        FOUND_BY_KEY: posting["source"],
        "discovery_ats": posting.get("ats"),
        "discovery_board": posting.get("board") or "",
        "posted_at": posted.strftime("%Y-%m-%d %H:%M:%S") if posted else None,
    }


# ---------------------------------------------------------------------------
# Board state
# ---------------------------------------------------------------------------
class SweepState:
    """When each board was checked, whether it is hot, and dead boards.

    Stored as ``{"boards": {"greenhouse:stripe": {"checked": ts, "hot": ts,
    "dead_until": ts, "gone": n}}}`` with epoch seconds, so the file stays small.
    ``gone`` counts 404s in a row; the rest after the n-th is DEAD_DAYS * 2**(n-1),
    at most DEAD_MAX_DAYS.
    """

    def __init__(self, data: Optional[dict] = None):
        self.boards: Dict[str, dict] = dict((data or {}).get("boards") or {})
        self.meta: Dict[str, float] = dict((data or {}).get("meta") or {})
        # State written by the first version rested a 404 board 7 days and kept
        # no count: give those boards the full first rest.
        for entry in self.boards.values():
            if entry.get("dead_until") and not entry.get("gone"):
                entry["gone"] = 1
                entry["dead_until"] = max(entry["dead_until"], entry.get("checked", 0) + DEAD_DAYS * 86400)

    def mark_gone(self, key: str, now_ts: float) -> None:
        entry = self.entry(key)
        entry["gone"] = int(entry.get("gone", 0)) + 1
        days = min(DEAD_DAYS * 2 ** (entry["gone"] - 1), DEAD_MAX_DAYS)
        entry["dead_until"] = now_ts + days * 86400
        entry["checked"] = now_ts

    def mark_alive(self, key: str, now_ts: float) -> None:
        entry = self.entry(key)
        entry["checked"] = now_ts
        entry.pop("dead_until", None)
        entry.pop("gone", None)

    @classmethod
    def load(cls, path: Path = STATE_FILE) -> "SweepState":
        try:
            return cls(json.loads(Path(path).read_text(encoding="utf-8")))
        except (OSError, ValueError):
            return cls()

    def save(self, path: Path = STATE_FILE) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"boards": self.boards, "meta": self.meta}, separators=(",", ":")), encoding="utf-8")
        os.replace(tmp, path)

    def entry(self, key: str) -> dict:
        return self.boards.setdefault(key, {})

    def is_hot(self, key: str, now_ts: float) -> bool:
        hot = self.boards.get(key, {}).get("hot")
        return bool(hot and now_ts - hot < HOT_DAYS * 86400)

    def is_dead(self, key: str, now_ts: float) -> bool:
        return self.boards.get(key, {}).get("dead_until", 0) > now_ts

    def last_checked(self, key: str) -> float:
        return self.boards.get(key, {}).get("checked", 0)


def plan_boards(slugs: Dict[str, Iterable[str]], covered: Dict[str, Set[str]], state: SweepState,
                now_ts: float, cold_hours: float = DEFAULT_COLD_HOURS,
                max_cold: int = DEFAULT_MAX_COLD, full: bool = False,
                hot_hours: float = HOT_HOURS) -> Tuple[List[Tuple[str, str]], Counter]:
    """Boards to check this run as (ats, slug), hot ones first, and why others wait."""
    hot, cold, why = [], [], Counter()
    for ats in ALL_SWEEP_ATS:
        skip = covered.get(ats, set())
        for slug in slugs.get(ats, ()):
            key = f"{ats}:{slug}"
            if slug.lower() in skip or unquote(slug).lower() in skip:
                why["covered by a tracker scraper"] += 1
                continue
            if not full and state.is_dead(key, now_ts):
                why["resting (board gone)"] += 1
                continue
            age = now_ts - state.last_checked(key)
            if state.is_hot(key, now_ts):
                if full or age >= hot_hours * 3600:
                    hot.append((ats, slug))
                else:
                    why["checked recently"] += 1
            elif full or age >= cold_hours * 3600:
                cold.append((ats, slug))
            else:
                why["checked recently"] += 1

    def interleave(items):
        # oldest check first; boards with the same age (never checked) take
        # turns across the ATSs, so the per-ATS pacing keeps all three busy
        order, rank = Counter(), {}
        for item in items:
            rank[item] = order[item[0]]
            order[item[0]] += 1
        return sorted(items, key=lambda a_s: (state.last_checked(f"{a_s[0]}:{a_s[1]}"), rank[a_s]))

    hot, cold = interleave(hot), interleave(cold)
    if not full and len(cold) > max_cold:
        why["waiting for a later run"] += len(cold) - max_cold
        cold = cold[:max_cold]
    why["hot boards due"] += len(hot)
    return hot + cold, why


def load_slug_list(ats: str, fetch_json: Callable[[str], object], cache_dir: Path = CACHE_DIR,
                   max_age_hours: float = 24) -> List[str]:
    """Active board slugs for one ATS from the upstreamit list (cached a day)."""
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = cache_dir / f"{ats}.json"
    fresh = path.exists() and time.time() - path.stat().st_mtime < max_age_hours * 3600
    data = None
    if not fresh:
        try:
            data = fetch_json(SLUG_BASE + ats + ".json")
        except Exception as exc:
            logger.warning("slug list %s not reachable: %s", ats, exc)
        if isinstance(data, dict) and data.get("slugs"):
            path.write_text(json.dumps(data), encoding="utf-8")
    if data is None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
    slugs = data.get("slugs") or {}
    return sorted(s for s, meta in slugs.items()
                  if re.fullmatch(r"[A-Za-z0-9_.%' &-]{1,100}", s) and not (meta or {}).get("dead"))


_SUBDOMAIN_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_SR_SLUG_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}")


def valid_harvest_slug(ats: str, slug: str) -> bool:
    """Slugs that are safe to put in that ATS's URL (a host label, or one path segment)."""
    if ats == "smartrecruiters":
        return bool(_SR_SLUG_RE.fullmatch(slug or ""))
    return bool(_SUBDOMAIN_RE.fullmatch(slug or ""))


def load_harvested(ats: str, cache_dir: Path = CACHE_DIR) -> List[str]:
    """Board slugs from CACHE_DIR/harvest_<ats>.json (scripts/harvest_board_slugs.py); [] if none."""
    try:
        data = json.loads((Path(cache_dir) / f"harvest_{ats}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    slugs = data.get("slugs") if isinstance(data, dict) else None
    return sorted(s for s in (slugs or {}) if isinstance(s, str) and valid_harvest_slug(ats, s))


# ---------------------------------------------------------------------------
# Running the sources
# ---------------------------------------------------------------------------
@dataclass
class SourceStats:
    checked: int = 0
    errors: Counter = field(default_factory=Counter)
    postings: int = 0
    dropped: Counter = field(default_factory=Counter)
    kept: int = 0
    within_24h: int = 0
    columbus: int = 0
    remote: int = 0


@dataclass
class Candidate:
    company: str
    job: dict
    posting: dict


@dataclass
class DiscoveryResult:
    stats: Dict[str, SourceStats] = field(default_factory=lambda: defaultdict(SourceStats))
    candidates: List[Candidate] = field(default_factory=list)
    plan_notes: Counter = field(default_factory=Counter)
    problems: List[str] = field(default_factory=list)


class Http:
    """A requests session with retries off and per-ATS pacing.

    Requests in one ``group`` (an ATS, "hn", "workable") are spaced at least
    ``pace[group]`` seconds apart across all threads. A 429 rests the group for
    Retry-After (60 s to 15 min) and doubles its gap; a call made while the
    group rests waits for it when ``wait_until`` allows, else returns 429.
    """

    def __init__(self, timeout: float = 20, session=None, pace: Optional[Dict[str, float]] = None,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.time):
        import requests

        self.session = session or requests.Session()
        self.session.headers.update(HEADERS)
        self.timeout = timeout
        self.pace: Dict[str, float] = dict(PACE_SECONDS if pace is None else pace)
        for group in list(self.pace):
            env = os.environ.get(f"DISCOVERY_PACE_{group.upper()}")
            if env:
                try:
                    self.pace[group] = max(0.0, float(env))
                except ValueError:
                    pass
        self.blocked: Dict[str, float] = {}
        self.next_slot: Dict[str, float] = {}
        self.refusals: Counter = Counter()
        self.lock = threading.Lock()
        self.sleep = sleep
        self.clock = clock

    def _reserve(self, group: str, wait_until: Optional[float]) -> Optional[float]:
        """Seconds to wait before sending, or None when that would pass wait_until."""
        with self.lock:
            now = self.clock()
            resting = self.blocked.get(group, 0) > now
            if resting and wait_until is None:
                return None
            start = max(now, self.blocked.get(group, 0), self.next_slot.get(group, 0))
            if wait_until is not None and start > wait_until:
                return None
            self.next_slot[group] = start + self.pace.get(group, 0.0)
            return start - now

    def get(self, url: str, params=None, group: str = "", wait_until: Optional[float] = None):
        delay = self._reserve(group, wait_until)
        if delay is None:
            return 429, None
        if delay > 0:
            self.sleep(delay)
        response = self.session.get(url, params=params, timeout=self.timeout)
        if response.status_code == 429:
            retry = response.headers.get("Retry-After")
            wait = float(retry) if retry and retry.isdigit() else 120.0
            with self.lock:
                self.refusals[group] += 1
                self.blocked[group] = self.clock() + min(max(wait, 60.0), 900.0)
                if group in self.pace:
                    self.pace[group] = min(max(self.pace[group], 0.25) * 2, MAX_PACE_SECONDS)
            return 429, None
        if response.status_code != 200:
            return response.status_code, None
        try:
            return 200, response.json()
        except ValueError:
            return -1, None


def _keep(result: DiscoveryResult, source: str, posting: dict, now: datetime, days: float):
    stats = result.stats[source]
    stats.postings += 1
    reason = drop_reason(posting, now, days)
    if reason:
        stats.dropped[reason] += 1
        return False
    stats.kept += 1
    if now - posting["posted"] <= timedelta(hours=24):
        stats.within_24h += 1
    columbus, remote = is_columbus_or_remote(posting.get("location"))
    stats.columbus += columbus
    stats.remote += remote or posting.get("remote", False)
    result.candidates.append(Candidate(posting.get("company") or "Unknown", posting_to_job(posting), posting))
    return True


def run_sweep(http: Http, result: DiscoveryResult, state: SweepState, now: datetime,
              days: float = DEFAULT_DAYS, workers: int = DEFAULT_WORKERS,
              cold_hours: float = DEFAULT_COLD_HOURS, max_cold: int = DEFAULT_MAX_COLD,
              full: bool = False, limit: Optional[int] = None,
              scrapers_dir: Path = SCRAPERS_DIR, cache_dir: Path = CACHE_DIR,
              deadline: Optional[float] = None) -> None:
    def fetch_json(url):
        status, data = http.get(url, group="github")
        if status != 200:
            raise RuntimeError(f"HTTP {status}")
        return data

    slugs = {ats: load_slug_list(ats, fetch_json, cache_dir) for ats in SWEEP_ATS}
    for ats, items in slugs.items():
        if not items:
            result.problems.append(f"{ats}: no slug list (network or cache)")
    for ats in HARVEST_ATS:
        slugs[ats] = load_harvested(ats, cache_dir)
        result.plan_notes[f"{ats} boards in harvested list"] = len(slugs[ats])
    now_ts = now.replace(tzinfo=timezone.utc).timestamp()
    boards, notes = plan_boards(slugs, covered_boards(scrapers_dir), state, now_ts,
                                cold_hours=cold_hours, max_cold=max_cold, full=full)
    if limit:
        boards = boards[:limit]
    result.plan_notes.update(notes)
    result.plan_notes["boards to check"] = len(boards)

    def one(ats_slug):
        ats, slug = ats_slug
        url = BOARD_URLS[ats].format(slug=quote(slug, safe=""))
        status, data = "time", None
        for _ in range(2):  # a board refused with 429 gets one more try after the rest
            if deadline and time.time() > deadline:
                return ats, slug, "time", None
            try:
                status, data = http.get(url, group=ats, wait_until=deadline)
            except Exception as exc:
                return ats, slug, type(exc).__name__, None
            if status != 429:
                break
        return ats, slug, status, data

    stats = result.stats[SOURCE_ATS_SWEEP]
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = [pool.submit(one, b) for b in boards]
        for future in as_completed(futures):
            ats, slug, status, data = future.result()
            key = f"{ats}:{slug}"
            if status == "time":
                stats.errors["stopped (run time limit)"] += 1
                continue
            if status == 429:
                stats.errors[f"{ats} 429, left for a later run"] += 1
                continue
            if status in (404, 410):
                stats.errors[f"{ats} board gone"] += 1
                state.mark_gone(key, now_ts)
                continue
            if status != 200:
                stats.errors[f"{ats} {status}"] += 1
                continue
            stats.checked += 1
            state.mark_alive(key, now_ts)
            entry = state.entry(key)
            postings = PARSERS[ats](data, slug)
            if any(f in DEFAULT_FAMILIES for p in postings for f in classify_family(p["title"])):
                entry["hot"] = now_ts
            for posting in postings:
                _keep(result, SOURCE_ATS_SWEEP, posting, now, days)
    for ats in ALL_SWEEP_ATS:
        if http.refusals.get(ats):
            result.problems.append(f"{ats}: {http.refusals[ats]} refusals (429); gap now {http.pace.get(ats, 0):.1f} s")


def run_hn(http: Http, result: DiscoveryResult, now: datetime, days: float = HN_DAYS) -> None:
    stats = result.stats[SOURCE_HN]
    status, data = http.get(HN_API, params={"tags": "story,author_whoishiring", "hitsPerPage": 10}, group="hn")
    story = pick_hiring_story((data or {}).get("hits")) if status == 200 else None
    since = int((now - timedelta(days=days)).replace(tzinfo=timezone.utc).timestamp())
    if story is None:
        stats.errors[f"no 'Who is hiring' story (HTTP {status})"] += 1
    else:
        story_id = story.get("objectID")
        page = 0
        while page < 10:
            status, data = http.get(HN_API, group="hn", params={
                "tags": f"comment,story_{story_id}", "hitsPerPage": 1000, "page": page,
                "numericFilters": f"created_at_i>{since}"})
            if status != 200:
                stats.errors[f"comments HTTP {status}"] += 1
                break
            hits = (data or {}).get("hits") or []
            stats.checked += len(hits)
            for hit in hits:
                posting = parse_hn_comment(hit, story_id)
                if posting:
                    _keep(result, SOURCE_HN, posting, now, days)
            page += 1
            if page >= int((data or {}).get("nbPages") or 0):
                break
    status, data = http.get(HN_API, group="hn", params={
        "tags": "job", "hitsPerPage": 200, "numericFilters": f"created_at_i>{since}"})
    if status != 200:
        stats.errors[f"job posts HTTP {status}"] += 1
        return
    for hit in (data or {}).get("hits") or []:
        stats.checked += 1
        posting = parse_hn_job_story(hit)
        if posting:
            _keep(result, SOURCE_HN, posting, now, days)


def run_workable(http: Http, result: DiscoveryResult, now: datetime, days: float = DEFAULT_DAYS,
                 queries: Iterable[str] = WORKABLE_QUERIES, max_pages: int = 5) -> None:
    stats = result.stats[SOURCE_WORKABLE]
    seen = set()
    for query in queries:
        token = None
        for _ in range(max_pages):
            params = {"query": query, "location": "United States"}
            if token:
                params["pageToken"] = token
            status, data = http.get(WORKABLE_SEARCH, params=params, group="workable")
            if status != 200:
                stats.errors[f"HTTP {status}"] += 1
                break
            stats.checked += 1
            postings = parse_workable_search(data)
            if not postings and isinstance(data, dict):
                result.problems.append("workable: no jobs read; reply keys " + ",".join(sorted(data)[:12]))
            for posting in postings:
                if posting["job_id"] in seen:
                    continue
                seen.add(posting["job_id"])
                _keep(result, SOURCE_WORKABLE, posting, now, days)
            token = workable_next_token(data)
            if not token:
                break


def parse_open_feed_row(row: dict) -> Optional[dict]:
    if not isinstance(row, dict) or row.get("ats") not in OPEN_FEED_ATS:
        return None
    url = row.get("url") or ""
    if not url.startswith("https://"):
        return None
    first_seen = parse_when(row.get("first_seen"))
    updated = parse_when(row.get("updated_at"))
    posted = min(d for d in (first_seen, updated) if d) if (first_seen or updated) else None
    location = row.get("location") or ""
    remote = bool(row.get("remote")) or str(row.get("workplaceType") or "").lower() == "remote"
    if remote and "remote" not in location.lower():
        location = (location + " (Remote)").strip()
    job_id = re.sub(r"[^A-Za-z0-9]+", "-", url.split("://", 1)[1])[-200:]
    return _posting(SOURCE_OPEN_FEED, str(row["ats"]).lower(), f"feed-{job_id}", row.get("title"),
                    row.get("company"), location, url, posted, remote=remote)


def run_open_feed(http: Http, result: DiscoveryResult, state: SweepState, now: datetime,
                  days: float = DEFAULT_DAYS, force: bool = False,
                  every_hours: float = OPEN_FEED_EVERY_HOURS) -> None:
    """Paylocity and BambooHR postings from the daily feed (about 50 MB, so once a day)."""
    import gzip
    import io

    stats = result.stats[SOURCE_OPEN_FEED]
    now_ts = now.replace(tzinfo=timezone.utc).timestamp()
    if not force and now_ts - state.meta.get("open_feed", 0) < every_hours * 3600:
        stats.errors["read less than a day ago"] += 1
        return
    status, manifest = http.get(OPEN_FEED_BASE + "/jobs_manifest.json", group="github")
    if status != 200 or not isinstance(manifest, dict):
        stats.errors[f"manifest HTTP {status}"] += 1
        return
    for name in manifest.get("chunks") or []:
        if not re.fullmatch(r"[A-Za-z0-9_.-]+\.json\.gz", str(name)):
            continue
        try:
            response = http.session.get(f"{OPEN_FEED_BASE}/{name}", timeout=120)
            rows = json.load(gzip.GzipFile(fileobj=io.BytesIO(response.content)))
        except Exception as exc:
            stats.errors[f"chunk failed ({type(exc).__name__})"] += 1
            continue
        stats.checked += 1
        for row in rows if isinstance(rows, list) else []:
            posting = parse_open_feed_row(row)
            if posting:
                _keep(result, SOURCE_OPEN_FEED, posting, now, days)
    if stats.checked:
        state.meta["open_feed"] = now_ts


def dedupe_candidates(candidates: List[Candidate]) -> List[Candidate]:
    """One candidate per link and per company + title + location."""
    out, urls, keys = [], set(), set()
    for c in candidates:
        url = url_key(c.job.get("job_url")) or ""
        key = (c.company.lower(), c.job["job_title"].lower(), c.job["location"].lower())
        if (url and url in urls) or key in keys:
            continue
        urls.add(url)
        keys.add(key)
        out.append(c)
    return out


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
def find_existing(db, job: dict, company: str):
    """The tracker's row for this posting: same link, same id, or same company + title."""
    from sqlalchemy import func, or_

    from app.db.models import Job

    url = (job.get("job_url") or "").strip()
    variants = {url, url.rstrip("/")}
    if "job-boards.greenhouse.io" in url:
        variants.add(url.replace("job-boards.greenhouse.io", "boards.greenhouse.io"))
    if "boards.greenhouse.io" in url and "job-boards." not in url:
        variants.add(url.replace("boards.greenhouse.io", "job-boards.greenhouse.io"))
    variants.discard("")
    if variants:
        row = db.query(Job).filter(or_(*[Job.job_url == v for v in variants])).first()
        if row is not None:
            return row
    row = db.query(Job).filter(Job.job_id == job["job_id"], Job.company == company).first()
    if row is not None:
        return row
    return db.query(Job).filter(
        func.lower(Job.company) == company.lower(),
        func.lower(Job.job_title) == job["job_title"].lower(),
        Job.is_active == True,  # noqa: E712
    ).first()


def add_candidates(db, candidates: Iterable[Candidate], dry_run: bool = False,
                   now: Optional[datetime] = None, on_new: Optional[Callable[[Candidate], None]] = None) -> Counter:
    """Insert the candidates the tracker doesn't have. Returns counts."""
    from app.db.models import Job
    from app.job_window import resolve_date_posted

    now = now or utcnow()
    counts = Counter()
    for candidate in candidates:
        job = candidate.job
        if find_existing(db, job, candidate.company) is not None:
            counts["already in tracker"] += 1
            continue
        counts["added"] += 1
        if on_new:
            on_new(candidate)
        if dry_run:
            continue
        db.add(Job(
            job_id=job["job_id"][:255],
            job_title=job["job_title"][:255],
            location=(job["location"] or "N/A")[:255],
            job_url=job["job_url"][:1024],
            company=candidate.company[:255],
            date_posted=resolve_date_posted(job.get("date_posted"), None, now),
            employment_type=job.get("employment_type") or "N/A",
            description=job.get("description") or "",
            first_seen=now,
            last_updated=now,
            is_active=True,
            raw_data=dict(job),
        ))
        try:
            db.commit()
        except Exception as exc:  # a scrape wrote the same job a moment ago
            db.rollback()
            counts["added"] -= 1
            counts["skipped (write failed)"] += 1
            logger.warning("Could not add %s %s: %s", candidate.company, job["job_id"], exc)
    return counts


FRESH_JOBS_HEADER = ["Date added", "Posted", "Company", "Title", "Location", "Type", "Work mode",
                     "Sponsorship signal", "Fit score", "AI fit", "Source", "Job URL", "Status", "Notes"]


def fresh_jobs_row(candidate: Candidate, now: datetime) -> List[str]:
    """The same columns as the job-feed's Fresh Jobs tab."""
    p = candidate.posting
    columbus, remote = is_columbus_or_remote(p.get("location"))
    mode = "Remote" if (remote or p.get("remote")) else ""
    return [now.strftime("%Y-%m-%d"), p["posted"].strftime("%Y-%m-%d") if p.get("posted") else "",
            candidate.company, p["title"], p.get("location") or "", "", mode, "", "", "",
            f"{p['source']}/{p.get('ats')}", p.get("url") or "", "",
            "Columbus area" if columbus else ""]
