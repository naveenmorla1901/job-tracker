"""
Fast lane: notice a new DS / ML / AI posting within minutes, not hours.

The full scraper cycle runs a few times each weekday morning, so a posting
that lands in the afternoon waits until the next day. This watcher polls only
the boards that publish a free public job feed (Greenhouse, Lever, Ashby,
SmartRecruiters) with one request per board, every few minutes, and for each
new posting that passes the title, location and sponsorship screens it:

1. queues the link at row 2 of the "New Jobs" sheet through the Apps Script
   connector the Job Apply Extension already uses (that script skips links that
   are already queued or applied),
2. sends one alert on the configured channel with the apply link and an
   outreach pack (``app/outreach.py``), tagged so a local launcher can start a
   short apply run,
3. optionally hands the job to a Clay webhook table to find named contacts.

It never applies, never messages anyone and never writes to the database; the
regular cycle stores the job later and skips alerting it again because the
fast watcher's handled keys are shared with ``app/alerts.py``.

The first read of a board only records what is there (no alerts), so turning
it on, or adding a board, does not replay the backlog.

Run it:
    python -m app.fast_watch --list-boards
    python -m app.fast_watch --check
    python -m app.fast_watch --once --dry-run      # one pass, print, send nothing
    python -m app.fast_watch --loop                # the service (job-tracker-fastwatch.service)

Settings: the same ``~/.job_tracker/alerts.env`` file as the alerts (see
docs/fast_watch.md). Nothing secret lives in this repository.
"""
import argparse
import ast
import html
import json
import logging
import os
import re
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Tuple

import requests

from app import outreach
from app.alerts import CONFIG_DIR, AlertConfig, build_sender
from app.job_signals import SPONSORSHIP_INCLUDED, SPONSORSHIP_NOT_INCLUDED, detect_sponsorship

logger = logging.getLogger("job_tracker.fast_watch")

ROOT = Path(__file__).resolve().parent.parent
SCRAPERS_DIR = ROOT / "app" / "scrapers"
SCHEDULER_FILE = ROOT / "app" / "scheduler" / "jobs.py"
DEFAULT_STATE_FILE = CONFIG_DIR / "fast_watch_state.json"
DEFAULT_EVENTS_FILE = CONFIG_DIR / "fast_watch_events.jsonl"

ATS_TYPES = ("greenhouse", "ashby", "lever", "smartrecruiters")
_BOARD_CALL_RE = re.compile(
    r"fetch_(greenhouse|ashby|lever|smartrecruiters)_jobs\(\s*[\"']([^\"']+)[\"']"
)
# Workday career sites the regular scrapers read (their CXS job search API).
_WORKDAY_RE = re.compile(
    r"https://([A-Za-z0-9.-]+\.myworkdayjobs\.com)/wday/cxs/([^/\"'\s]+)/([^/\"'\s?]+)/jobs"
)
WORKDAY_PAGE = 20
HEADERS = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
}
HTTP_TIMEOUT = 25
SEEN_RETENTION = timedelta(days=60)
FAST_TAG = "fastjob"
MAX_ALERT_TRIES = 3


# ---------------------------------------------------------------------------
# Boards
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Board:
    ats: str
    board: str
    company: str
    scraper: str = ""

    @property
    def key(self) -> str:
        return f"{self.ats}:{self.board}"


def load_company_names(path: Path = SCHEDULER_FILE) -> Dict[str, str]:
    """COMPANY_NAMES from the scheduler, read without importing it (no DB, no pool)."""
    try:
        tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    except (OSError, SyntaxError):
        return {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "COMPANY_NAMES" for t in node.targets
        ):
            try:
                return dict(ast.literal_eval(node.value))
            except ValueError:
                return {}
    return {}


def discover_boards(scrapers_dir: Path = SCRAPERS_DIR,
                    company_names: Optional[Dict[str, str]] = None) -> List[Board]:
    """Every scraper that reads a public-feed board, as (ats, board, company).

    Company names follow the scheduler's COMPANY_NAMES so alert keys match the
    rows the regular cycle writes.
    """
    names = load_company_names() if company_names is None else company_names
    boards: Dict[str, Board] = {}
    for path in sorted(Path(scrapers_dir).glob("*.py")):
        if path.name.startswith("_") or path.stem in ("ats_boards", "base"):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for ats, board in _BOARD_CALL_RE.findall(text):
            item = Board(ats, board, names.get(path.stem, path.stem.capitalize()), path.stem)
            boards.setdefault(item.key, item)
    return list(boards.values())


def discover_workday_boards(scrapers_dir: Path = SCRAPERS_DIR,
                            company_names: Optional[Dict[str, str]] = None) -> List[Board]:
    """Workday sites the scrapers read, as Board("workday", "host/tenant/site", company, scraper)."""
    names = load_company_names() if company_names is None else company_names
    boards: Dict[str, Board] = {}
    for path in sorted(Path(scrapers_dir).glob("*.py")):
        if path.name.startswith("_"):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        for host, tenant, site in _WORKDAY_RE.findall(text):
            item = Board("workday", f"{host}/{tenant}/{site}", names.get(path.stem, path.stem.capitalize()), path.stem)
            boards.setdefault(item.key, item)
    return list(boards.values())


def select_workday_boards(boards: List[Board], wanted: List[str]) -> List[Board]:
    """Keep the Workday sites named in FAST_WATCH_WORKDAY: scraper names, tenants or company names; "all" keeps all."""
    if not wanted:
        return []
    wanted_l = {w.lower() for w in wanted}
    if "all" in wanted_l:
        return list(boards)
    return [b for b in boards
            if b.scraper.lower() in wanted_l or b.board.split("/")[1].lower() in wanted_l
            or b.company.lower() in wanted_l]


_POSTED_ON_RE = re.compile(r"posted\s+(today|yesterday|(\d+)\+?\s+days?\s+ago)", re.I)


def parse_posted_on(value: Optional[str], now: datetime) -> Optional[datetime]:
    """Workday's "Posted Today" / "Posted Yesterday" / "Posted 3 Days Ago" / "Posted 30+ Days Ago"."""
    m = _POSTED_ON_RE.search(value or "")
    if not m:
        return None
    word = m.group(1).lower()
    if word == "today":
        return now
    if word == "yesterday":
        return now - timedelta(days=1)
    days = int(m.group(2))
    return now - timedelta(days=days + (1 if "+" in m.group(0) else 0))


def parse_extra_boards(value: str) -> List[Board]:
    """``ats:board[:Company Name]`` entries, comma separated, for boards with no scraper."""
    boards = []
    for part in [p.strip() for p in (value or "").split(",") if p.strip()]:
        pieces = [p.strip() for p in part.split(":", 2)]
        if len(pieces) < 2 or pieces[0].lower() not in ATS_TYPES or not pieces[1]:
            logger.warning("Ignoring FAST_WATCH_EXTRA_BOARDS entry %r (want ats:board[:Company])", part)
            continue
        company = pieces[2] if len(pieces) == 3 and pieces[2] else pieces[1].capitalize()
        boards.append(Board(pieces[0].lower(), pieces[1], company))
    return boards


# ---------------------------------------------------------------------------
# Fetching one board (list endpoint only; one request)
# ---------------------------------------------------------------------------
def _parse_time(value) -> Optional[datetime]:
    if value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        # Python 3.8 (the Oracle server) only reads 3 or 6 decimal places and "+00:00",
        # so "…:22.12+00:00" or "…+0000" gave no date and skipped the posting-age screen.
        try:
            from dateutil.parser import isoparse
            parsed = isoparse(str(value))
        except Exception:
            return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def html_to_text(value: Optional[str]) -> str:
    text = html.unescape(value or "")
    text = re.sub(r"<(br|/p|/li|/h\d|/div)[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"[ \t\r\f\v]+", " ", text).strip()


def _job(job_id, title, location, url, posted, description=None) -> dict:
    return {
        "job_id": str(job_id),
        "job_title": (title or "").strip(),
        "location": location or "N/A",
        "job_url": url,
        "posted": posted,
        "description": description,
    }


def fetch_board(board: Board, session=requests, workday_search: Iterable[str] = ("data scientist", "machine learning"),
                now: Optional[datetime] = None) -> List[dict]:
    if board.ats == "workday":
        host, tenant, site = board.board.split("/", 2)
        now = now or datetime.now(timezone.utc)
        jobs: Dict[str, dict] = {}
        for query in workday_search:
            r = session.post(f"https://{host}/wday/cxs/{tenant}/{site}/jobs",
                             json={"appliedFacets": {}, "limit": WORKDAY_PAGE, "offset": 0, "searchText": query},
                             headers=dict(HEADERS, **{"Content-Type": "application/json"}), timeout=HTTP_TIMEOUT)
            r.raise_for_status()
            for p in r.json().get("jobPostings") or []:
                path = p.get("externalPath") or ""
                if not path:
                    continue
                # the req id after the last "_" of the path (bulletFields can hold a location instead)
                tail = path.rsplit("/", 1)[-1]
                job_id = tail.rsplit("_", 1)[-1] if "_" in tail else path
                job = _job(job_id, p.get("title"), p.get("locationsText"), f"https://{host}/en-US/{site}{path}",
                           parse_posted_on(p.get("postedOn"), now))
                job["path"] = path
                jobs.setdefault(str(job_id), job)
        return list(jobs.values())
    if board.ats == "greenhouse":
        r = session.get(f"https://boards-api.greenhouse.io/v1/boards/{board.board}/jobs",
                        headers=HEADERS, timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        return [
            _job(j.get("id"), j.get("title"), (j.get("location") or {}).get("name"),
                 j.get("absolute_url"), _parse_time(j.get("first_published") or j.get("updated_at")))
            for j in r.json().get("jobs", [])
        ]
    if board.ats == "ashby":
        r = session.get(f"https://api.ashbyhq.com/posting-api/job-board/{board.board}",
                        headers=HEADERS, timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        return [
            _job(j.get("id"), j.get("title"), j.get("location"), j.get("jobUrl"),
                 _parse_time(j.get("publishedAt")), j.get("descriptionPlain") or "")
            for j in r.json().get("jobs", []) if j.get("isListed", True)
        ]
    if board.ats == "lever":
        r = session.get(f"https://api.lever.co/v0/postings/{board.board}?mode=json",
                        headers=HEADERS, timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        jobs = []
        for j in r.json():
            cats = j.get("categories") or {}
            location = cats.get("location") or ", ".join(cats.get("allLocations") or [])
            jobs.append(_job(j.get("id"), j.get("text"), location,
                             j.get("hostedUrl") or j.get("applyUrl"), _parse_time(j.get("createdAt")),
                             j.get("descriptionPlain") or html_to_text(j.get("description"))
                             + "\n" + html_to_text(j.get("additionalPlain") or j.get("additional"))))
        return jobs
    if board.ats == "smartrecruiters":
        jobs, offset = [], 0
        while offset < 1000:
            r = session.get(f"https://api.smartrecruiters.com/v1/companies/{board.board}/postings",
                            params={"limit": 100, "offset": offset}, headers=HEADERS, timeout=HTTP_TIMEOUT)
            r.raise_for_status()
            payload = r.json()
            page = payload.get("content", [])
            for p in page:
                loc = p.get("location") or {}
                location = loc.get("fullLocation") or ", ".join(
                    x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x)
                jobs.append(_job(p.get("id"), p.get("name"), location,
                                 f"https://jobs.smartrecruiters.com/{board.board}/{p.get('id')}",
                                 _parse_time(p.get("releasedDate"))))
            offset += len(page)
            if not page or offset >= payload.get("totalFound", 0):
                break
        return jobs
    raise ValueError(f"unsupported board type {board.ats}")


def fetch_description(board: Board, job: dict, session=requests) -> str:
    """Posting text for boards whose list feed has none (one request per new job)."""
    if job.get("description"):
        return job["description"]
    if board.ats == "greenhouse":
        r = session.get(f"https://boards-api.greenhouse.io/v1/boards/{board.board}/jobs/{job['job_id']}",
                        headers=HEADERS, timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        return html_to_text(r.json().get("content"))
    if board.ats == "workday" and job.get("path"):
        host, tenant, site = board.board.split("/", 2)
        r = session.get(f"https://{host}/wday/cxs/{tenant}/{site}{job['path']}", headers=HEADERS, timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        return html_to_text((r.json().get("jobPostingInfo") or {}).get("jobDescription"))
    if board.ats == "smartrecruiters":
        r = session.get(f"https://api.smartrecruiters.com/v1/companies/{board.board}/postings/{job['job_id']}",
                        headers=HEADERS, timeout=HTTP_TIMEOUT)
        r.raise_for_status()
        sections = (r.json().get("jobAd") or {}).get("sections") or {}
        return html_to_text(" ".join(s.get("text", "") for s in sections.values() if isinstance(s, dict)))
    return ""


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------
class FastConfig:
    def __init__(self, alert: AlertConfig):
        self.alert = alert
        get = alert.get
        self.interval_minutes = max(2.0, float(get("FAST_WATCH_INTERVAL_MINUTES", "10")))
        self.hours = _parse_hours(get("FAST_WATCH_HOURS", "7-22"))
        self.days = _parse_days(get("FAST_WATCH_DAYS", "mon-sun"))
        self.timezone = get("FAST_WATCH_TZ", "America/New_York")
        self.workers = max(1, int(get("FAST_WATCH_WORKERS", "8")))
        self.max_age_hours = float(get("FAST_WATCH_MAX_POSTED_AGE_HOURS", "48"))
        self.fail_alert_after = max(1, int(get("FAST_WATCH_FAIL_ALERT_AFTER", "6")))
        self.skip_ruled_out = get("FAST_WATCH_SKIP_NO_SPONSOR", "true").lower() in ("1", "true", "yes")
        self.only_ats = [a for a in _split(get("FAST_WATCH_ATS")) if a in ATS_TYPES] or list(ATS_TYPES)
        self.extra_boards = parse_extra_boards(get("FAST_WATCH_EXTRA_BOARDS"))
        self.exclude_boards = set(_split(get("FAST_WATCH_EXCLUDE_BOARDS")))
        self.sheet_url = get("SHEET_CONNECTOR_URL")
        self.sheet_key = get("SHEET_CONNECTOR_KEY")
        self.clay_url = get("CLAY_WEBHOOK_URL")
        self.clay_token = get("CLAY_WEBHOOK_TOKEN")
        self.clay_header = get("CLAY_WEBHOOK_AUTH_HEADER", "x-clay-webhook-auth")
        self.healthcheck_url = get("FAST_WATCH_HEALTHCHECK_URL")
        self.outreach_name = get("OUTREACH_NAME")
        self.outreach_pitch = get("OUTREACH_PITCH")
        self.note_limit = int(get("OUTREACH_NOTE_LIMIT", str(outreach.DEFAULT_NOTE_LIMIT)))
        self.outreach_tab = get("FAST_WATCH_OUTREACH_TAB", "true").lower() in ("1", "true", "yes")
        self.repost_days = float(get("FAST_WATCH_REPOST_DAYS", "30"))
        self.workday = _split(get("FAST_WATCH_WORKDAY"))
        self.workday_every = max(1, int(get("FAST_WATCH_WORKDAY_EVERY_PASSES", "4")))
        self.workday_search = _split(get("FAST_WATCH_WORKDAY_SEARCH", "data scientist,machine learning"))
        self.workday_workers = max(1, int(get("FAST_WATCH_WORKDAY_WORKERS", "2")))
        # Seconds between two board reads on the same ATS (all workers together). Greenhouse
        # refused the collector's unspaced reads with 429s on Dec 26, and this watcher reads
        # ~270 Greenhouse boards every pass from the same server.
        self.pace_seconds = max(0.0, float(get("FAST_WATCH_PACE_SECONDS", "0.3")))
        self.pause_after_429 = timedelta(minutes=float(get("FAST_WATCH_429_PAUSE_MINUTES", "120")))
        self.min_score = float(get("FAST_WATCH_MIN_SCORE", "0"))
        self.skip_excluded = get("FAST_WATCH_SKIP_EXCLUDED", "true").lower() in ("1", "true", "yes")
        self.daily_summary = get("FAST_WATCH_DAILY_SUMMARY", "true").lower() in ("1", "true", "yes")
        self.state_path = Path(get("FAST_WATCH_STATE") or DEFAULT_STATE_FILE).expanduser()
        self.events_path = Path(get("FAST_WATCH_EVENTS") or DEFAULT_EVENTS_FILE).expanduser()

        self.tz = load_zone(self.timezone)
        if self.tz is None:
            logger.error("Time zone %r could not be loaded; hours, days and the daily summary "
                         "are read in UTC (see --check)", self.timezone)

    def local(self, now_utc: datetime) -> datetime:
        if self.tz is None:
            return now_utc
        return now_utc.astimezone(self.tz)

    def in_window(self, now_utc: datetime) -> bool:
        local = self.local(now_utc)
        return local.weekday() in self.days and local.hour in self.hours


class Pacer:
    """Keeps requests to one ATS at least ``gap`` seconds apart across threads."""

    def __init__(self, gap: float, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep):
        self.gap = gap
        self.clock = clock
        self.sleep = sleep
        self._lock = threading.Lock()
        self._next: Dict[str, float] = {}

    def wait(self, group: str) -> None:
        if self.gap <= 0:
            return
        with self._lock:
            now = self.clock()
            start = max(now, self._next.get(group, 0.0))
            self._next[group] = start + self.gap
        if start > now:
            self.sleep(start - now)


def _split(value: Optional[str]) -> List[str]:
    return [p.strip() for p in (value or "").split(",") if p.strip()]


def load_zone(name: str):
    """The tzinfo for ``name``, or None.

    zoneinfo needs Python 3.9+ (the Oracle server runs 3.8), so pytz from
    requirements.txt is the fallback. Both handle daylight saving: an aware
    UTC time passed to ``astimezone`` comes back in the zone's local time.
    """
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(name)
    except Exception:
        pass
    try:
        import pytz
        return pytz.timezone(name)
    except Exception:
        return None


def _parse_hours(value: str) -> set:
    hours = set()
    for part in _split(value):
        if "-" in part:
            start, end = (int(x) for x in part.split("-", 1))
            hours.update(range(start, end + 1) if start <= end else list(range(start, 24)) + list(range(0, end + 1)))
        else:
            hours.add(int(part))
    return {h for h in hours if 0 <= h <= 23} or set(range(24))


_DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _parse_days(value: str) -> set:
    days = set()
    for part in _split(value.lower()):
        if "-" in part:
            start, end = (_DAY_NAMES.index(x[:3]) for x in part.split("-", 1))
            days.update(range(start, end + 1) if start <= end else list(range(start, 7)) + list(range(0, end + 1)))
        elif part[:3] in _DAY_NAMES:
            days.add(_DAY_NAMES.index(part[:3]))
    return days or set(range(7))


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
def load_state(path: Path) -> dict:
    try:
        state = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    state.setdefault("boards", {})
    state.setdefault("handled", {})
    state.setdefault("last_pass", None)
    return state


def save_state(path: Path, state: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".fast_watch", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=1, sort_keys=True)
    os.replace(tmp, str(path))


def handled_keys(path: Optional[Path] = None) -> set:
    """``company|job_id`` keys the fast watcher already alerted (read by app/alerts.py)."""
    try:
        state = load_state(Path(path or DEFAULT_STATE_FILE).expanduser())
    except Exception:
        return set()
    return set(state.get("handled", {}))


def _append_event(path: Path, event: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, default=str) + "\n")
    except OSError as exc:
        logger.error("Could not write fast-watch event log: %s", exc)


# ---------------------------------------------------------------------------
# Hand-offs
# ---------------------------------------------------------------------------
def call_connector(action: str, fields: dict, connector_url: str, key: str, session=requests) -> dict:
    """Call the Apps Script sheet connector (job-apply-extension sheet/connector.gs).

    Apps Script answers a POST with a redirect to the result, so follow it with
    a GET (following it as a POST would drop the body). The key stays in the
    body, not in the URL.
    """
    payload = dict(fields)
    payload.update({"key": key, "action": action})
    body = json.dumps(payload)
    r = session.post(connector_url, data=body, headers={"Content-Type": "text/plain"},
                     timeout=HTTP_TIMEOUT, allow_redirects=False)
    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("Location"):
        r = session.get(r.headers["Location"], timeout=HTTP_TIMEOUT)
    r.raise_for_status()
    try:
        answer = r.json()
    except ValueError:
        raise RuntimeError(f"sheet connector answered non-JSON (HTTP {r.status_code})")
    if not answer.get("ok"):
        raise RuntimeError(f"sheet connector refused: {answer.get('error')}")
    return answer


_LINK_RE = re.compile(r"https?://\S+")


def connector_error(exc: Exception) -> str:
    """An error from the sheet connector with any link taken out (the connector link is private)."""
    return _LINK_RE.sub("<link>", str(exc))


def queue_to_sheet(url: str, notes: str, connector_url: str, key: str, session=requests,
                   company: str = "", title: str = "") -> dict:
    """Add the link at row 2 of "New Jobs" (the connector skips links already queued or applied,
    and with company and title also a repost of a job already in "Applied Jobs")."""
    return call_connector("queue", {"url": url, "notes": notes, "company": company, "title": title},
                          connector_url, key, session)


def log_outreach(row: dict, connector_url: str, key: str, session=requests) -> dict:
    """Add the outreach drafts for a job to the sheet's "Outreach" tab (one row per job link)."""
    return call_connector("outreach", row, connector_url, key, session)


_TITLE_NOISE_RE = re.compile(r"[^a-z0-9]+")


def repost_key(job: dict) -> str:
    """Title and location, lower-cased without punctuation or req numbers: a job taken down and
    posted again under a new id has the same key."""
    title = outreach.short_title(job.get("job_title") or "").lower()
    location = (job.get("location") or "").lower()
    return _TITLE_NOISE_RE.sub(" ", f"{title}|{location}").strip()


def _posted_label(posted: Optional[datetime], now: datetime) -> str:
    if not posted:
        return "posted time unknown"
    minutes = int((now - posted).total_seconds() // 60)
    if minutes < 0:
        minutes = 0
    if minutes < 90:
        return f"posted {minutes} min ago"
    if minutes < 48 * 60:
        return f"posted {minutes // 60} h ago"
    return f"posted {posted.strftime('%Y-%m-%d')}"


_SPONSOR_LINE = {
    "included": "Sponsorship: posting offers it",
    "not_included": "Sponsorship: posting rules it out",
    "not_mentioned": "Sponsorship: not mentioned",
}


def format_alert(event: dict, now: datetime) -> Tuple[str, str]:
    skip = event["sponsorship"] == SPONSORSHIP_NOT_INCLUDED
    prefix = "Skip (no sponsorship): " if skip else "Low match: " if event.get("low_match") else "New job: "
    title = prefix + f"{event['job_title']} at {event['company']}"
    lines = [
        f"{event['location']} · {_posted_label(event.get('posted'), now)}",
        _SPONSOR_LINE.get(event["sponsorship"], ""),
    ]
    if event.get("sponsor_evidence"):
        lines.append(f"\"{event['sponsor_evidence']}\"")
    match = event.get("match") or {}
    if match.get("score"):
        lines.append(f"Match {match['score']}/100, priority {match.get('priority', match['score'])}"
                     + (f": {match['reason']}" if match.get("reason") else ""))
    lines.append(f"Queue: {event.get('queue_status', 'not queued')}")
    lines.append(event["job_url"])
    if not skip and event.get("pack"):
        lines.append("")
        lines.append(outreach.format_pack(event["pack"]))
    return title, "\n".join(line for line in lines if line is not None)


def priority(match_score: int, sponsorship: str, posted: Optional[datetime], now: datetime) -> int:
    """Profile match (0-100, app/matching.py) plus up to 10 for an offer to sponsor and 10 for freshness."""
    bonus = 10 if sponsorship == SPONSORSHIP_INCLUDED else 0
    if posted is not None:
        age = now - posted
        bonus += 10 if age <= timedelta(hours=2) else 5 if age <= timedelta(hours=24) else 0
    return int(match_score) + bonus


# ---------------------------------------------------------------------------
# One pass
# ---------------------------------------------------------------------------
class FastWatcher:
    def __init__(self, config: FastConfig, boards: Optional[List[Board]] = None,
                 sender: Optional[Callable] = None, session=requests,
                 now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
                 dry_run: bool = False):
        self.config = config
        self.session = session
        self.now = now
        self.dry_run = dry_run
        if boards is None:
            boards = (discover_boards() + config.extra_boards
                      + select_workday_boards(discover_workday_boards(), config.workday))
        self.boards = [b for b in boards
                       if (b.ats in config.only_ats or b.ats == "workday")
                       and b.key not in config.exclude_boards and b.board not in config.exclude_boards]
        self._sender = sender
        self.pacer = Pacer(config.pace_seconds)

    def alerts_on(self) -> bool:
        """False in sheet-only mode: no alert channel set, so New Jobs is the only output."""
        return self._sender is not None or self.config.alert.enabled

    # The alert channel is optional for a dry run.
    def sender(self):
        if self._sender is None and self.config.alert.enabled and not self.dry_run:
            self._sender = build_sender(self.config.alert)
        return self._sender

    def _send(self, title: str, text: str, job: dict) -> bool:
        if self.dry_run:
            print(f"--- {title}\n{text}\n")
            return True
        sender = self.sender()
        if sender is None:
            # Sheet-only mode: the log is the only place a problem or the daily summary goes.
            if title == "Job watcher problem":
                logger.warning("%s: %s", title, text)
            elif not job.get("job_url"):
                logger.info("%s: %s", title, text)
            else:
                logger.info("%s (%s)", title, job["job_url"])
            return False
        try:
            sender(title, text, [job])
            return True
        except Exception as exc:
            logger.error("Fast alert failed: %s", exc)
            return False

    def _due(self, state: dict, now: datetime) -> Tuple[List[Board], List[Board]]:
        """Boards to read this pass: not paused after a 429; Workday only every Nth pass."""
        workday_turn = state.get("passes", 0) % self.config.workday_every == 0
        feeds, workday = [], []
        for b in self.boards:
            paused = (state["boards"].get(b.key) or {}).get("paused_until")
            if paused and paused > now.isoformat():
                continue
            if b.ats == "workday":
                if workday_turn:
                    workday.append(b)
            else:
                feeds.append(b)
        return feeds, workday

    def _fetch_all(self, state: Optional[dict] = None,
                   now: Optional[datetime] = None) -> Dict[str, Tuple[Optional[List[dict]], Optional[str]]]:
        now = now or self.now()
        feeds, workday = self._due(state or {"boards": {}}, now)

        def one(board: Board):
            self.pacer.wait(board.ats)
            try:
                return board.key, (fetch_board(board, self.session, self.config.workday_search, now), None)
            except Exception as exc:
                return board.key, (None, f"{type(exc).__name__}: {exc}"[:200])

        results = {}
        if feeds:
            with ThreadPoolExecutor(max_workers=self.config.workers) as pool:
                results.update(pool.map(one, feeds))
        if workday:
            # Workday limits each client IP; keep this lane slow so the regular cycle keeps its budget.
            with ThreadPoolExecutor(max_workers=self.config.workday_workers) as pool:
                results.update(pool.map(one, workday))
        return results

    def _is_candidate(self, job: dict, now: datetime) -> bool:
        if not job.get("job_id") or not job.get("job_url"):
            return False
        if not self.config.alert.matches(job["job_title"], job["location"]):
            return False
        posted = job.get("posted")
        if posted and self.config.max_age_hours > 0:
            if now - posted > timedelta(hours=self.config.max_age_hours):
                return False
        return True

    def run_once(self) -> dict:
        now = self.now()
        state = load_state(self.config.state_path)
        results = self._fetch_all(state, now)
        summary = {"boards": len(self.boards), "failed": 0, "new": 0, "alerted": 0,
                   "queued": 0, "skipped_no_sponsor": 0, "skipped_low_match": 0, "baselined": 0, "reposts": 0,
                   "outreach_logged": 0, "problems": []}
        by_key = {b.key: b for b in self.boards}
        candidates: List[Tuple[Board, dict]] = []

        for key, (jobs, error) in results.items():
            board = by_key[key]
            entry = state["boards"].setdefault(key, {"seen": {}, "fails": 0, "baseline": False})
            if error is not None:
                summary["failed"] += 1
                entry["fails"] = entry.get("fails", 0) + 1
                entry["last_error"] = error
                if "429" in error:
                    entry["paused_until"] = (now + self.config.pause_after_429).isoformat()
                if entry["fails"] == self.config.fail_alert_after:
                    summary["problems"].append(f"{board.company} ({key}) failed {entry['fails']} checks in a row: {error}")
                continue
            if entry.get("fails", 0) >= self.config.fail_alert_after:
                logger.info("%s recovered after %s failed checks", key, entry["fails"])
            entry["fails"] = 0
            entry.pop("last_error", None)
            entry.pop("paused_until", None)
            entry["last_ok"] = now.isoformat()
            seen = entry.setdefault("seen", {})
            new = [j for j in jobs if j.get("job_id") and j["job_id"] not in seen]
            stamp = now.isoformat()
            for job in jobs:
                if job.get("job_id"):
                    seen.setdefault(job["job_id"], stamp)
            current = {j["job_id"] for j in jobs if j.get("job_id")}
            cutoff = (now - SEEN_RETENTION).isoformat()
            entry["seen"] = {jid: when for jid, when in seen.items() if jid in current or when >= cutoff}
            # title+location -> [first job id, first seen]; a new id under a known key is a repost
            titles = entry.setdefault("titles", {})
            reposts = set()
            new_ids = {j["job_id"] for j in new}
            repost_cutoff = (now - timedelta(days=self.config.repost_days)).isoformat()
            for job in jobs:
                if not job.get("job_id"):
                    continue
                rkey = repost_key(job)
                known = titles.get(rkey)
                if known and known[0] != job["job_id"] and job["job_id"] in new_ids and known[1] >= repost_cutoff:
                    reposts.add(job["job_id"])
                if not known or known[1] < repost_cutoff:
                    titles[rkey] = [job["job_id"], stamp]
            current_keys = {repost_key(j) for j in jobs if j.get("job_id")}
            entry["titles"] = {k: v for k, v in titles.items() if k in current_keys or v[1] >= repost_cutoff}
            if not entry.get("baseline"):
                entry["baseline"] = True
                summary["baselined"] += 1
                continue
            summary["new"] += len(new)
            for job in new:
                if not self._is_candidate(job, now):
                    continue
                if job["job_id"] in reposts:
                    summary["reposts"] += 1
                    _append_event(self.config.events_path, {
                        "kind": "repost", "company": board.company, "board": key, "job_id": job["job_id"],
                        "job_title": job["job_title"], "job_url": job["job_url"], "seen_at": now.isoformat()})
                    continue
                candidates.append((board, job))

        # Read each candidate's text and score it first, then handle the lowest priority first:
        # every queued job goes to row 2, so the best one of this pass ends up on top of New Jobs.
        scored = []
        for board, job in candidates:
            if f"{board.company}|{job['job_id']}" in state["handled"]:
                continue
            scored.append((board, job) + self._score(board, job, now))
        scored.sort(key=lambda item: item[3]["priority"])
        for board, job, description, match in scored:
            handled_key = f"{board.company}|{job['job_id']}"
            event = self._handle(board, job, now, summary, description, match)
            entry = state["boards"][board.key]
            tries = entry.setdefault("alert_tries", {})
            # Sheet-only mode: a job is done once the sheet answered or it was skipped on purpose;
            # only a failed sheet push is tried again.
            done = event.get("alerted") or (
                not self.alerts_on() and event.get("queue_status") != "sheet push failed")
            if done:
                state["handled"][handled_key] = now.isoformat()
                tries.pop(job["job_id"], None)
            elif not self.dry_run:
                # The alert (or, in sheet-only mode, the sheet push) did not go through:
                # read it as new again next pass, up to MAX_ALERT_TRIES passes.
                tries[job["job_id"]] = tries.get(job["job_id"], 0) + 1
                if tries[job["job_id"]] < MAX_ALERT_TRIES:
                    entry["seen"].pop(job["job_id"], None)
                else:
                    tries.pop(job["job_id"], None)
            _append_event(self.config.events_path, {k: v for k, v in event.items() if k != "pack"})

        cutoff = (now - SEEN_RETENTION).isoformat()
        state["handled"] = {k: v for k, v in state["handled"].items() if v >= cutoff}
        for problem in summary["problems"]:
            self._send("Job watcher problem", problem, {"job_url": "", "ntfy_tags": "warning"})
        state["passes"] = state.get("passes", 0) + 1
        summary["read"] = len(results)
        self._daily(state, summary, now)
        state["last_pass"] = now.isoformat()
        state["last_summary"] = {k: v for k, v in summary.items() if k != "problems"}
        if not self.dry_run:
            save_state(self.config.state_path, state)
            self._ping_health(summary)
        return summary

    def _score(self, board: Board, job: dict, now: datetime) -> Tuple[str, dict]:
        try:
            description = fetch_description(board, job, self.session)
        except Exception as exc:
            logger.warning("No description for %s: %s", job["job_url"], exc)
            description = ""
        status, _ = detect_sponsorship(description)
        try:
            from app.matching import get_matcher
            result = get_matcher().score(job["job_title"], description, job.get("location") or "")
            match = {"score": result.score, "excluded": result.excluded,
                     "reason": result.exclusion_reason or "; ".join(result.reasons[:2])}
        except Exception as exc:  # no profile or a bad one: rank by freshness alone
            logger.warning("Match scoring unavailable: %s", exc)
            match = {"score": 0, "excluded": False, "reason": ""}
        match["priority"] = priority(match["score"], status, job.get("posted"), now)
        return description, match

    def _handle(self, board: Board, job: dict, now: datetime, summary: dict,
                description: Optional[str] = None, match: Optional[dict] = None) -> dict:
        event = dict(job)
        event.update({"company": board.company, "ats": board.ats, "board": board.board,
                      "seen_at": now.isoformat()})
        if description is None:
            description, match = self._score(board, job, now)
        match = match or {"score": 0, "excluded": False, "reason": "", "priority": 0}
        event["match"] = match
        status, evidence = detect_sponsorship(description)
        event["sponsorship"] = status
        event["sponsor_evidence"] = evidence
        ruled_out = status == SPONSORSHIP_NOT_INCLUDED
        low_match = (match["excluded"] and self.config.skip_excluded) or match["score"] < self.config.min_score

        if ruled_out and self.config.skip_ruled_out:
            summary["skipped_no_sponsor"] += 1
            event["queue_status"] = "not queued (rules out sponsorship)"
        elif low_match:
            summary["skipped_low_match"] += 1
            event["queue_status"] = ("not queued (" + (match["reason"] or f"match {match['score']}") + ")")
        elif self.config.sheet_url and self.config.sheet_key:
            notes = (f"FAST p{match['priority']} {now.strftime('%m-%d %H:%M')}Z {board.company} - "
                     f"{outreach.short_title(job['job_title'])}")
            if self.dry_run:
                event["queue_status"] = "dry run, not queued"
            else:
                try:
                    answer = queue_to_sheet(job["job_url"], notes, self.config.sheet_url,
                                            self.config.sheet_key, self.session,
                                            company=board.company, title=job["job_title"])
                    event["queue_status"] = {
                        "added": "added to New Jobs row 2",
                        "queued-already": "already in New Jobs",
                        "logged": f"already in Applied Jobs ({answer.get('logStatus') or 'logged'})",
                        "logged-similar": f"same role at {board.company} already in Applied Jobs"
                                          f" ({answer.get('date') or 'earlier'})",
                    }.get(answer.get("status"), str(answer.get("status")))
                    if answer.get("status") == "added":
                        summary["queued"] += 1
                except Exception as exc:
                    event["queue_status"] = "sheet push failed"
                    summary["problems"].append(
                        f"Sheet push failed for {board.company} {job['job_url']}: {connector_error(exc)}")
        else:
            event["queue_status"] = "not queued (no sheet connector set)"

        event["low_match"] = low_match and not ruled_out
        if not ruled_out and not low_match:
            event["pack"] = outreach.build_pack(event, name=self.config.outreach_name or "",
                                                pitch=self.config.outreach_pitch or "",
                                                limit=self.config.note_limit)
            queued_now = event["queue_status"].startswith("added")
            if (queued_now and self.config.outreach_tab and self.config.sheet_url
                    and self.config.sheet_key and not self.dry_run):
                try:
                    log_outreach(outreach.sheet_row(event, event["pack"]), self.config.sheet_url,
                                 self.config.sheet_key, self.session)
                    event["outreach_logged"] = True
                    summary["outreach_logged"] += 1
                except Exception as exc:
                    # The job is queued and alerted either way; the drafts are also in the alert.
                    logger.warning("Outreach row not written for %s: %s", job["job_url"], exc)
                    event["outreach_logged"] = False
            if self.config.clay_url and not self.dry_run and (queued_now or not self.config.sheet_url):
                event["clay"] = outreach.send_to_clay(event, self.config.clay_url,
                                                      self.config.clay_token, self.config.clay_header)

        title, text = format_alert(event, now)
        # Waiting in New Jobs (added now, or on an earlier try whose alert failed): the PC launcher may start a run.
        in_queue = event["queue_status"].startswith(("added", "already in New Jobs"))
        alert_job = {
            "job_url": job["job_url"],
            "job_title": job["job_title"],
            "company": board.company,
            "ntfy_tags": "warning" if ruled_out else f"{FAST_TAG},lowmatch" if event["low_match"] else
                         f"{FAST_TAG},{'queued' if in_queue else 'notqueued'}",
        }
        if event.get("pack"):
            searches = event["pack"]["searches"]
            alert_job["ntfy_actions"] = (
                f"view, Apply, {job['job_url']}; "
                f"view, Recruiter, {searches['recruiter']}; "
                f"view, Manager, {searches['hiring_manager']}"
            )
        event["alerted"] = self._send(title, text, alert_job)
        if event["alerted"]:
            summary["alerted"] += 1
        return event

    DAILY_FIELDS = ("new", "alerted", "queued", "skipped_no_sponsor", "skipped_low_match", "reposts",
                    "outreach_logged")

    def _daily(self, state: dict, summary: dict, now: datetime) -> None:
        """Count each local day; on the first pass of a new day send one summary of the day before.

        The summary doubles as a heartbeat: no summary in the morning means the watcher is not running.
        """
        today = self.config.local(now).strftime("%Y-%m-%d")
        daily = state.setdefault("daily", {})
        day = daily.setdefault(today, {"passes": 0})
        day["passes"] += 1
        for field in self.DAILY_FIELDS:
            day[field] = day.get(field, 0) + summary.get(field, 0)
        earlier = sorted(d for d in daily if d < today)
        if earlier and self.config.daily_summary and not state.get("summary_sent_for") == earlier[-1]:
            prev = daily[earlier[-1]]
            failing = sorted(f"{k} ({v.get('fails')})" for k, v in state["boards"].items()
                             if v.get("fails", 0) >= self.config.fail_alert_after)
            alerted = f"{prev.get('alerted', 0)} jobs alerted, " if self.alerts_on() else ""
            text = (f"{prev.get('passes', 0)} checks of {summary['boards']} boards. "
                    f"{alerted}{prev.get('queued', 0)} added to New Jobs, "
                    f"{prev.get('skipped_no_sponsor', 0)} skipped for no sponsorship, "
                    f"{prev.get('reposts', 0)} reposts ignored.")
            text += (f"\nBoards failing now: {len(failing)}: " + ", ".join(failing[:10])) if failing else \
                "\nAll boards answering."
            sent = self._send(f"Job watcher, {earlier[-1]}", text, {"job_url": "", "ntfy_tags": "fastwatch"})
            if sent or not self.alerts_on():  # sheet-only mode: logged once, not retried every pass
                state["summary_sent_for"] = earlier[-1]
        for old in earlier[:-7]:
            daily.pop(old, None)

    def _ping_health(self, summary: dict) -> None:
        if not self.config.healthcheck_url:
            return
        url = self.config.healthcheck_url.rstrip("/")
        if summary["failed"] and summary["failed"] == summary.get("read", summary["boards"]):
            url += "/fail"
        try:
            self.session.get(url, timeout=10)
        except Exception as exc:
            logger.warning("Health-check ping failed: %s", exc)


def check_setup(config: FastConfig, watcher: "FastWatcher", session=requests) -> List[str]:
    """Plain-language checks of the settings; the only network call is the connector's read-only ping."""
    lines = []
    by_ats: Dict[str, int] = {}
    for b in watcher.boards:
        by_ats[b.ats] = by_ats.get(b.ats, 0) + 1
    lines.append("OK      boards: " + ", ".join(f"{n} {a}" for a, n in sorted(by_ats.items())))
    if config.alert.enabled:
        lines.append(f"OK      alert channel: {config.alert.get('JOB_ALERTS_CHANNEL')}")
    elif config.sheet_url and config.sheet_key:
        lines.append("OK      sheet-only mode: no alert channel, new jobs go to New Jobs only "
                     "(problems and the daily summary go to the service log)")
    else:
        lines.append("PROBLEM nothing to send to: set SHEET_CONNECTOR_URL and SHEET_CONNECTOR_KEY "
                     "(sheet-only) or JOB_ALERTS_CHANNEL and NTFY_TOPIC (see docs/fast_watch.md)")
    if config.sheet_url and config.sheet_key:
        try:
            answer = call_connector("ping", {}, config.sheet_url, config.sheet_key, session)
            lines.append(f"OK      sheet connector answers; {answer.get('queued', '?')} links in New Jobs")
        except Exception as exc:
            lines.append(f"PROBLEM sheet connector: {connector_error(exc)}")
    else:
        lines.append("NOTE    no SHEET_CONNECTOR_URL/KEY: jobs are alerted but not queued")
    if not (config.outreach_name and config.outreach_pitch):
        lines.append("NOTE    OUTREACH_NAME/OUTREACH_PITCH not set: drafts use a generic line and no name")
    lines.append(f"{'OK' if config.clay_url else 'NOTE':8}Clay webhook {'set' if config.clay_url else 'not set (optional)'}")
    lines.append(f"{'OK' if config.healthcheck_url else 'NOTE':8}health-check URL "
                 f"{'set' if config.healthcheck_url else 'not set (optional; the morning summary still works)'}")
    if config.tz is None:
        lines.append(f"PROBLEM time zone {config.timezone} could not be loaded (no zoneinfo or pytz); "
                     "hours, days and the daily summary would be read in UTC")
    else:
        lines.append(f"OK      time zone {config.timezone}: now "
                     f"{config.local(datetime.now(timezone.utc)).strftime('%a %H:%M')} there")
    lines.append(f"OK      checks every {config.interval_minutes:g} min, hours {min(config.hours)}-{max(config.hours)} "
                 f"{config.timezone}; Workday every {config.workday_every} checks" if config.workday
                 else f"OK      checks every {config.interval_minutes:g} min, hours {min(config.hours)}-{max(config.hours)} "
                      f"{config.timezone}; Workday off")
    state = load_state(config.state_path)
    lines.append(f"OK      state file {config.state_path}: "
                 + (f"last check {state['last_pass']}" if state.get("last_pass") else "no checks yet"))
    return lines


# ---------------------------------------------------------------------------
# CLI / service loop
# ---------------------------------------------------------------------------
def main(argv: Optional[Iterable[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Fast lane for new DS/ML/AI postings")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true", help="one pass now, even outside the hours window")
    mode.add_argument("--loop", action="store_true", help="run every FAST_WATCH_INTERVAL_MINUTES inside the hours window")
    mode.add_argument("--list-boards", action="store_true", help="print the boards that would be watched")
    mode.add_argument("--check", action="store_true",
                      help="check the settings and the sheet connector (read-only, sends nothing)")
    parser.add_argument("--dry-run", action="store_true", help="print alerts; send, queue and save nothing")
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = FastConfig(AlertConfig.load())
    watcher = FastWatcher(config, dry_run=args.dry_run)

    if args.check:
        lines = check_setup(config, watcher)
        print("\n".join(lines))
        return 1 if any(line.startswith("PROBLEM") for line in lines) else 0
    if args.list_boards:
        for board in sorted(watcher.boards, key=lambda b: (b.ats, b.board)):
            print(f"{board.ats:16} {board.board:32} {board.company}")
        print(f"{len(watcher.boards)} boards")
        return 0
    if args.once:
        print(json.dumps(watcher.run_once(), indent=1))
        return 0

    logger.info("Fast watch: %s boards every %s min, hours %s %s", len(watcher.boards),
                config.interval_minutes, sorted(config.hours), config.timezone)
    while True:
        started = time.monotonic()
        if config.in_window(datetime.now(timezone.utc)):
            try:
                summary = watcher.run_once()
                logger.info("Pass: %s", {k: v for k, v in summary.items() if k != "problems"})
            except Exception as exc:  # keep the service alive; systemd restarts it on a crash anyway
                logger.exception("Fast-watch pass crashed: %s", exc)
        time.sleep(max(30.0, config.interval_minutes * 60 - (time.monotonic() - started)))


if __name__ == "__main__":
    sys.exit(main())
