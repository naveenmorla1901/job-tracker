"""
Jobs that changedetection.io saw on Workday boards the tracker can't scrape.

changedetection.io runs beside the tracker on the Oracle server
(``/home/ubuntu/apps/changedetection``). Each Workday watch posts to a board's
CXS search endpoint (``/wday/cxs/<tenant>/<site>/jobs``) a few times a day and
keeps the newest 20 postings, reduced by a jq filter to
``[{title, externalPath, postedOn, locationsText}]``. The watch's title is the
tracker's scraper name (``abercrombie``, ``abbott`` ...).

This module reads the latest snapshot of every Workday watch through
changedetection's local REST API and adds the DS / ML / AI postings the tracker
doesn't already have to the ``jobs`` table. Rows it adds carry
``raw_data["found_by"] = "changedetection"``; the site shows those with a
"Change detection" tag, and ``/api/jobs/latest?source=changedetection`` lists
only them. A later scrape of the same job keeps the tag (see ``upsert_job``).

It never touches a row the tracker already has, never marks anything inactive
and never calls Workday itself: changedetection does the fetching.

Run it:
    python scripts/import_changedetection.py --dry-run   # read and print, write nothing
    python scripts/import_changedetection.py             # add the new jobs
    python scripts/import_changedetection.py --errors    # why watches are failing

Settings (environment, or ``~/.job_tracker/changedetection.env``):
    CHANGEDETECTION_API_KEY   the app's API key (Settings > API in changedetection)
    CHANGEDETECTION_URL       default http://127.0.0.1:5000
"""
import json
import logging
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from app.job_sources import FOUND_BY_KEY, SOURCE_CHANGEDETECTION
from app.role_families import classify_family
from app.scrapers.workday_utils import _workday_job_id, posted_age_days

logger = logging.getLogger("job_tracker.changedetection")


DEFAULT_URL = "http://127.0.0.1:5000"
DEFAULT_DAYS = 7
CONFIG_FILE = Path.home() / ".job_tracker" / "changedetection.env"

ROOT = Path(__file__).resolve().parent.parent
SCRAPERS_DIR = ROOT / "app" / "scrapers"

CXS_RE = re.compile(
    r"^https://(?P<host>[^/]+\.myworkdayjobs\.com|[^/]+\.myworkdaysite\.com)"
    r"/wday/cxs/(?P<tenant>[^/]+)/(?P<site>[^/?#]+)/jobs/?(?:[?#].*)?$",
    re.I,
)
_BASE_URL_RE = re.compile(r"""^BASE_URL\s*=\s*["']([^"']+)["']""", re.M)

# Buckets for watches whose last check failed, in the order they are tested.
ERROR_BUCKETS = (
    ("blocked by Workday (429 / security check)",
     re.compile(r"\b429\b|security check|access denied|too many requests|blocked", re.I)),
    ("filter found nothing", re.compile(r"filter|\bjq\b", re.I)),
    ("board gone (404 / 410)", re.compile(r"\b(404|410)\b|not found", re.I)),
    ("bad request (400 / 422)", re.compile(r"\b(400|422)\b|unprocessable|bad request", re.I)),
    ("server error (5xx)", re.compile(r"\b5\d\d\b", re.I)),
    ("timeout or connection", re.compile(r"timed? ?out|timeout|connection|resolve|ssl|reset", re.I)),
    ("not JSON / empty reply", re.compile(r"json|empty", re.I)),
)
OTHER_BUCKET = "other"


# ---------------------------------------------------------------------------
# Pure helpers (no database, no network)
# ---------------------------------------------------------------------------
def read_env_file(path: Path) -> Dict[str, str]:
    values = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_settings(config_file: Path = CONFIG_FILE) -> Tuple[str, Optional[str]]:
    """(api_url, api_key) from the environment, then the env file."""
    file_values = read_env_file(config_file)
    url = os.environ.get("CHANGEDETECTION_URL") or file_values.get("CHANGEDETECTION_URL") or DEFAULT_URL
    key = os.environ.get("CHANGEDETECTION_API_KEY") or file_values.get("CHANGEDETECTION_API_KEY")
    return url.rstrip("/"), key or None


def parse_cxs_url(url: str) -> Optional[dict]:
    """host / tenant / site of a Workday CXS job-list URL, or None."""
    match = CXS_RE.match((url or "").strip())
    return match.groupdict() if match else None


def scraper_base_url(slug: str, scrapers_dir: Path = SCRAPERS_DIR) -> Optional[str]:
    """BASE_URL the tracker's own scraper uses, so job links match its rows."""
    if not slug or not re.fullmatch(r"[A-Za-z0-9_]+", slug):
        return None
    path = scrapers_dir / f"{slug}.py"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    match = _BASE_URL_RE.search(text)
    return match.group(1).rstrip("/") if match else None


def board_base_url(watch_url: str, slug: str = "", scrapers_dir: Path = SCRAPERS_DIR) -> Optional[str]:
    """Where a posting's externalPath is appended to make its link."""
    parts = parse_cxs_url(watch_url)
    if not parts:
        return None
    own = scraper_base_url(slug, scrapers_dir)
    if own and parts["host"].lower() in own.lower():
        return own
    return f"https://{parts['host']}/en-US/{parts['site']}"


def parse_snapshot(text: str) -> List[dict]:
    """Postings from a watch snapshot (the jq filter's JSON), or [] if unreadable.

    Accepts the filtered list, a list of lists (jq returning several results)
    and the raw CXS response (``{"jobPostings": [...]}``).
    """
    if not text or not text.strip():
        return []
    try:
        data = json.loads(text)
    except ValueError:
        start = text.find("[")
        if start < 0:
            return []
        try:
            data = json.loads(text[start:])
        except ValueError:
            return []
    if isinstance(data, dict):
        data = data.get("jobPostings") or []
    postings = []

    def _walk(value):
        if isinstance(value, list):
            for item in value:
                _walk(item)
        elif isinstance(value, dict) and value.get("title") and value.get("externalPath"):
            postings.append(value)

    _walk(data)
    return postings


def posting_to_job(posting: dict, base_url: str, seen_at: datetime) -> Optional[dict]:
    """A job dict shaped like the scrapers' output, or None without an id."""
    job_id = _workday_job_id(posting)
    if not job_id:
        return None
    age = posted_age_days(posting.get("postedOn"))
    posted = (seen_at - timedelta(days=age)).strftime("%Y-%m-%d") if age is not None else None
    return {
        "job_id": str(job_id),
        "job_title": str(posting.get("title") or "").strip(),
        "location": str(posting.get("locationsText") or "N/A").strip(),
        "job_url": base_url + str(posting.get("externalPath") or ""),
        "date_posted": posted,
        "posted_age_days": age,
        "employment_type": "N/A",
        "description": "",
    }


def select_jobs(postings: Iterable[dict], base_url: str, seen_at: datetime,
                days: int = DEFAULT_DAYS) -> List[dict]:
    """Postings worth adding: a DS / ML / AI title, posted within `days`."""
    jobs, seen_ids = [], set()
    for posting in postings:
        job = posting_to_job(posting, base_url, seen_at)
        if not job or job["job_id"] in seen_ids:
            continue
        if not classify_family(job["job_title"]):
            continue
        age = job["posted_age_days"]
        if age is None or age > days:
            continue
        seen_ids.add(job["job_id"])
        jobs.append(job)
    return jobs


def error_bucket(message: Optional[str]) -> str:
    text = str(message or "")
    for name, pattern in ERROR_BUCKETS:
        if pattern.search(text):
            return name
    return OTHER_BUCKET


def summarize_errors(watches: Dict[str, dict]) -> Dict[str, List[str]]:
    """Failing Workday watches grouped by cause: {bucket: [watch titles]}."""
    groups: Dict[str, List[str]] = {}
    for uuid, watch in watches.items():
        if not watch.get("last_error") or not parse_cxs_url(watch.get("url", "")):
            continue
        groups.setdefault(error_bucket(watch["last_error"]), []).append(watch.get("title") or uuid)
    return dict(sorted(groups.items(), key=lambda kv: -len(kv[1])))


def _epoch_to_naive_utc(value) -> Optional[datetime]:
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    return datetime.fromtimestamp(seconds, tz=timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------------------
# changedetection.io REST API
# ---------------------------------------------------------------------------
class ChangeDetectionClient:
    def __init__(self, base_url: str, api_key: str, session=None, timeout: float = 30):
        import requests  # local: keep the pure helpers importable anywhere

        self.base_url = base_url.rstrip("/")
        self.session = session or requests.Session()
        self.headers = {"x-api-key": api_key}
        self.timeout = timeout

    def _get(self, path: str):
        response = self.session.get(f"{self.base_url}/api/v1/{path}", headers=self.headers,
                                    timeout=self.timeout)
        response.raise_for_status()
        return response

    def watches(self) -> Dict[str, dict]:
        return self._get("watch").json()

    def latest_snapshot(self, uuid: str) -> str:
        return self._get(f"watch/{uuid}/history/latest").text


@dataclass
class Candidate:
    company: str
    slug: str
    watch_uuid: str
    job: dict


@dataclass
class ReadResult:
    watches: int = 0
    workday_watches: int = 0
    paused: int = 0
    no_snapshot: int = 0
    unreadable: int = 0
    postings: int = 0
    candidates: List[Candidate] = field(default_factory=list)
    problems: List[str] = field(default_factory=list)


def company_for_slug(slug: str) -> str:
    """The display name the scheduler writes for this scraper."""
    try:
        from app.scheduler.jobs import _company_for_scraper
    except Exception as exc:  # pragma: no cover - only when the scheduler can't import
        logger.warning("Scheduler names unavailable (%s); using the watch title", exc)
        return slug.capitalize()
    return _company_for_scraper(slug)


def read_candidates(client, days: int = DEFAULT_DAYS, company_name=company_for_slug,
                    now: Optional[datetime] = None) -> ReadResult:
    """Read every Workday watch's latest snapshot and pick the jobs to add."""
    now = now or datetime.utcnow()
    result = ReadResult()
    watches = client.watches()
    result.watches = len(watches)
    for uuid, watch in watches.items():
        url = watch.get("url", "")
        slug = str(watch.get("title") or "").strip()
        if not parse_cxs_url(url):
            continue
        result.workday_watches += 1
        if watch.get("paused"):
            result.paused += 1
            continue
        base_url = board_base_url(url, slug)
        try:
            text = client.latest_snapshot(uuid)
        except Exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            if status == 404:
                result.no_snapshot += 1
            else:
                result.problems.append(f"{slug or uuid}: snapshot read failed ({exc})")
            continue
        postings = parse_snapshot(text)
        if not postings:
            result.unreadable += 1
            continue
        result.postings += len(postings)
        seen_at = _epoch_to_naive_utc(watch.get("last_changed")) or now
        if seen_at > now:
            seen_at = now
        company = company_name(slug) if slug else parts_company(url)
        for job in select_jobs(postings, base_url, seen_at, days):
            job[FOUND_BY_KEY] = SOURCE_CHANGEDETECTION
            job["changedetection_watch"] = uuid
            result.candidates.append(Candidate(company, slug, uuid, job))
    return result


def parts_company(url: str) -> str:
    parts = parse_cxs_url(url) or {}
    return (parts.get("tenant") or "Workday").capitalize()


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
def find_existing(db, job: dict, company: str):
    """The tracker's row for this posting, if it has one (any of three ways)."""
    from sqlalchemy import or_

    from app.company_aliases import COMPANY_ALIASES
    from app.db.models import Job

    names = [company, *COMPANY_ALIASES.get(company, ())]
    row = db.query(Job).filter(Job.job_id == job["job_id"], Job.company.in_(names)).first()
    if row is not None:
        return row
    url = job.get("job_url") or ""
    conditions = [Job.job_url == url]
    if url.startswith("https://") and "/en-US/" in url:
        conditions.append(Job.job_url == url.replace("/en-US/", "/", 1))
    row = db.query(Job).filter(or_(*conditions)).first()
    if row is not None:
        return row
    return db.query(Job).filter(
        Job.company.in_(names),
        Job.job_title == job["job_title"],
        Job.location == job["location"],
        Job.is_active == True,  # noqa: E712
    ).first()


def add_candidates(db, candidates: Iterable[Candidate], dry_run: bool = False,
                   now: Optional[datetime] = None) -> Counter:
    """Insert the candidates the tracker doesn't have. Returns counts."""
    from app.db.models import Job
    from app.job_window import resolve_date_posted

    now = now or datetime.utcnow()
    counts = Counter()
    for candidate in candidates:
        job = candidate.job
        if find_existing(db, job, candidate.company) is not None:
            counts["already in tracker"] += 1
            continue
        counts["added"] += 1
        if dry_run:
            continue
        raw = {k: v for k, v in job.items() if k != "posted_age_days"}
        db.add(Job(
            job_id=job["job_id"],
            job_title=job["job_title"][:255],
            location=job["location"],
            job_url=job["job_url"][:1024],
            company=candidate.company,
            date_posted=resolve_date_posted(job.get("date_posted"), None, now),
            employment_type=job.get("employment_type") or "N/A",
            description=job.get("description") or "",
            first_seen=now,
            last_updated=now,
            is_active=True,
            raw_data=raw,
        ))
        try:
            db.commit()
        except Exception as exc:  # a scrape wrote the same job a moment ago
            db.rollback()
            counts["added"] -= 1
            counts["skipped (write failed)"] += 1
            logger.warning("Could not add %s %s: %s", candidate.company, job["job_id"], exc)
    return counts
