"""
New-job alerts: tell me the moment a DS / ML / AI posting lands.

After scrapers write their results, ``send_new_job_alerts`` looks for jobs the
tracker saw for the first time since the last alert check, keeps the ones whose
title is in the configured role families (or contains a configured keyword),
and sends them through one channel. The resume match score is never consulted.

Each job alerts at most once: alerted ``company|job_id`` keys and the
first-seen watermark live in a small JSON state file, written only after a
message is delivered, so a failed send is retried on the next check.

Configuration comes from environment variables, falling back to
``~/.job_tracker/alerts.env`` (KEY=VALUE lines). Secrets belong there or in the
service environment, never in the repo. Alerts are off until
``JOB_ALERTS_CHANNEL`` is set. See docs/job_alerts.md.
"""
import json
import logging
import os
import re
import smtplib
import tempfile
import time
from datetime import datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional

import requests

from app.job_signals import LOCATION_SCOPES, SCOPE_US_UNCLEAR, classify_location, location_in_scope
from app.role_families import DEFAULT_FAMILIES, FAMILIES, classify_family

logger = logging.getLogger("job_tracker.alerts")

CONFIG_DIR = Path.home() / ".job_tracker"
DEFAULT_CONFIG_FILE = CONFIG_DIR / "alerts.env"
DEFAULT_STATE_FILE = CONFIG_DIR / "alert_state.json"

CHANNELS = ("ntfy", "telegram", "slack", "email")

# Re-read jobs a little before the watermark: a row committed while the last
# check ran may carry a first_seen just before it. The sent ledger dedupes.
WATERMARK_OVERLAP = timedelta(minutes=5)
SENT_RETENTION = timedelta(days=45)
FIRST_RUN_LOOKBACK = timedelta(hours=24)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
def _read_env_file(path: Path) -> Dict[str, str]:
    values = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        values[key] = value.strip().strip('"').strip("'")
    return values


def _split(value: Optional[str]) -> List[str]:
    return [part.strip() for part in (value or "").split(",") if part.strip()]


class AlertConfig:
    """Everything the alert path needs, read once per check."""

    def __init__(self, values: Optional[Dict[str, str]] = None):
        values = dict(values or {})
        self.values = values
        self.channel = values.get("JOB_ALERTS_CHANNEL", "").strip().lower()
        families = _split(values.get("JOB_ALERT_FAMILIES")) or list(DEFAULT_FAMILIES)
        unknown = sorted(set(families) - set(FAMILIES))
        if unknown:
            logger.warning("Ignoring unknown JOB_ALERT_FAMILIES %s; known: %s", unknown, FAMILIES)
        self.families = [f for f in families if f in FAMILIES]
        self.keywords = [k.lower() for k in _split(values.get("JOB_ALERT_KEYWORDS"))]
        self.exclude = [k.lower() for k in _split(values.get("JOB_ALERT_EXCLUDE"))]
        scope = values.get("JOB_ALERT_LOCATION_SCOPE", SCOPE_US_UNCLEAR).strip().lower()
        if scope not in LOCATION_SCOPES:
            logger.warning("Unknown JOB_ALERT_LOCATION_SCOPE %r; using %s", scope, SCOPE_US_UNCLEAR)
            scope = SCOPE_US_UNCLEAR
        self.location_scope = scope
        self.max_posted_age_days = int(values.get("JOB_ALERT_MAX_POSTED_AGE_DAYS", "3"))
        self.max_per_message = max(1, int(values.get("JOB_ALERT_MAX_PER_MESSAGE", "10")))
        self.flush_minutes = max(0.0, float(values.get("JOB_ALERT_FLUSH_MINUTES", "15")))
        self.state_path = Path(values.get("JOB_ALERTS_STATE") or DEFAULT_STATE_FILE).expanduser()

    @classmethod
    def load(cls, environ: Optional[Dict[str, str]] = None) -> "AlertConfig":
        """Environment first, then the alerts.env file for anything unset.

        Under TESTING the home config file is never read, so a developer's
        real alert settings cannot fire from the test suite.
        """
        environ = dict(os.environ if environ is None else environ)
        values: Dict[str, str] = {}
        testing = environ.get("TESTING", "").lower() in ("true", "1", "t")
        if not testing:
            path = Path(environ.get("JOB_ALERTS_CONFIG") or DEFAULT_CONFIG_FILE).expanduser()
            values.update(_read_env_file(path))
        values.update({k: v for k, v in environ.items() if v != ""})
        return cls(values)

    @property
    def enabled(self) -> bool:
        return self.channel in CHANNELS

    def get(self, key: str, default: str = "") -> str:
        return self.values.get(key, default)

    def matches(self, title: Optional[str], location: Optional[str]) -> bool:
        """Title in a target family (or has a keyword), not excluded, in scope."""
        lowered = (title or "").lower()
        if not lowered or any(word in lowered for word in self.exclude):
            return False
        wanted = bool(set(classify_family(title)) & set(self.families))
        if not wanted and not any(word in lowered for word in self.keywords):
            return False
        return location_in_scope(classify_location(location), self.location_scope)


# ---------------------------------------------------------------------------
# State (watermark + sent ledger)
# ---------------------------------------------------------------------------
def _job_key(company: str, job_id: str) -> str:
    return f"{company}|{job_id}"


def load_state(path: Path) -> dict:
    try:
        state = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    state.setdefault("watermark", None)
    state.setdefault("sent", {})
    return state


def save_state(path: Path, state: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".alert_state", suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(state, handle, indent=1, sort_keys=True)
    os.replace(tmp, str(path))


def _prune_sent(sent: Dict[str, str], now: datetime) -> Dict[str, str]:
    cutoff = (now - SENT_RETENTION).isoformat()
    return {key: when for key, when in sent.items() if when >= cutoff}


# ---------------------------------------------------------------------------
# Message formatting
# ---------------------------------------------------------------------------
def _posted_label(date_posted: Optional[datetime], now: datetime) -> str:
    if not date_posted:
        return "posted date unknown"
    days = (now.date() - date_posted.date()).days
    when = "today" if days <= 0 else "yesterday" if days == 1 else f"{days}d ago"
    return f"posted {date_posted.strftime('%Y-%m-%d')} ({when})"


def format_job(job: dict, now: datetime) -> str:
    return (
        f"{job['job_title']} — {job['company']}\n"
        f"{job.get('location') or 'Location n/a'} · {_posted_label(job.get('date_posted'), now)}\n"
        f"{job['job_url']}"
    )


def format_message(jobs: List[dict], now: datetime) -> str:
    return "\n\n".join(format_job(job, now) for job in jobs)


def message_title(jobs: List[dict]) -> str:
    if len(jobs) == 1:
        return f"New job: {jobs[0]['job_title']} at {jobs[0]['company']}"
    return f"{len(jobs)} new DS/ML/AI jobs"


# ---------------------------------------------------------------------------
# Senders: each takes (title, text, jobs) and raises on failure.
# ---------------------------------------------------------------------------
Sender = Callable[[str, str, List[dict]], None]
HTTP_TIMEOUT = 20


def _require(config: AlertConfig, *keys: str) -> List[str]:
    missing = [key for key in keys if not config.get(key)]
    if missing:
        raise ValueError(f"{config.channel} alerts need {', '.join(missing)}")
    return [config.get(key) for key in keys]


def _ntfy_sender(config: AlertConfig) -> Sender:
    (topic,) = _require(config, "NTFY_TOPIC")
    server = config.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    token = config.get("NTFY_TOKEN")

    def send(title: str, text: str, jobs: List[dict]) -> None:
        headers = {"Title": title.encode("utf-8"), "Tags": "briefcase"}
        if len(jobs) == 1:
            job = jobs[0]
            if job.get("job_url"):
                headers["Click"] = job["job_url"]
            # The fast watcher tags its messages (a local launcher listens for
            # "fastjob") and adds Apply / people-search buttons.
            if job.get("ntfy_tags"):
                headers["Tags"] = job["ntfy_tags"]
            if job.get("ntfy_actions"):
                headers["Actions"] = job["ntfy_actions"].encode("utf-8")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        response = requests.post(
            f"{server}/{topic}", data=text.encode("utf-8"), headers=headers, timeout=HTTP_TIMEOUT
        )
        response.raise_for_status()

    return send


def _telegram_sender(config: AlertConfig) -> Sender:
    token, chat_id = _require(config, "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")

    def send(title: str, text: str, jobs: List[dict]) -> None:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": f"{title}\n\n{text}"[:4096],
                "disable_web_page_preview": True,
            },
            timeout=HTTP_TIMEOUT,
        )
        response.raise_for_status()

    return send


def _slack_sender(config: AlertConfig) -> Sender:
    (url,) = _require(config, "SLACK_WEBHOOK_URL")

    def send(title: str, text: str, jobs: List[dict]) -> None:
        response = requests.post(url, json={"text": f"*{title}*\n\n{text}"}, timeout=HTTP_TIMEOUT)
        response.raise_for_status()

    return send


def _email_sender(config: AlertConfig) -> Sender:
    host, to_addr = _require(config, "SMTP_HOST", "ALERT_EMAIL_TO")
    port = int(config.get("SMTP_PORT", "587"))
    user = config.get("SMTP_USER")
    password = config.get("SMTP_PASSWORD")
    from_addr = config.get("ALERT_EMAIL_FROM") or user or to_addr

    def send(title: str, text: str, jobs: List[dict]) -> None:
        message = EmailMessage()
        message["Subject"] = title
        message["From"] = from_addr
        message["To"] = to_addr
        message.set_content(text)
        smtp_class = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
        with smtp_class(host, port, timeout=HTTP_TIMEOUT) as smtp:
            if port != 465:
                smtp.starttls()
            if user and password:
                smtp.login(user, password)
            smtp.send_message(message)

    return send


_SENDERS = {
    "ntfy": _ntfy_sender,
    "telegram": _telegram_sender,
    "slack": _slack_sender,
    "email": _email_sender,
}


def build_sender(config: AlertConfig) -> Sender:
    return _SENDERS[config.channel](config)


# ---------------------------------------------------------------------------
# The check
# ---------------------------------------------------------------------------
def _parse_time(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def find_alert_jobs(db, config: AlertConfig, since: datetime, now: datetime,
                    already_sent: Iterable[str] = ()) -> List[dict]:
    """Active jobs first seen after `since` that the config wants, oldest first."""
    from app.db.models import Job  # local: keep this module importable without a DB

    sent = set(already_sent)
    oldest_posted = None
    if config.max_posted_age_days > 0:
        start = now - timedelta(days=config.max_posted_age_days)
        oldest_posted = datetime(start.year, start.month, start.day)

    query = db.query(
        Job.job_id, Job.job_title, Job.company, Job.location, Job.job_url,
        Job.date_posted, Job.first_seen,
    ).filter(Job.is_active == True, Job.first_seen > since)  # noqa: E712
    if oldest_posted is not None:
        query = query.filter(Job.date_posted >= oldest_posted)

    jobs = []
    for row in query.order_by(Job.first_seen.asc(), Job.id.asc()).all():
        key = _job_key(row.company, row.job_id)
        if key in sent or not config.matches(row.job_title, row.location):
            continue
        sent.add(key)
        jobs.append({
            "key": key,
            "job_id": row.job_id,
            "job_title": row.job_title,
            "company": row.company,
            "location": row.location,
            "job_url": row.job_url,
            "date_posted": row.date_posted,
            "first_seen": row.first_seen,
        })
    return jobs


def _fast_watch_keys(config: AlertConfig) -> set:
    try:
        from app.fast_watch import DEFAULT_STATE_FILE, handled_keys
    except Exception:  # never let the fast lane break the regular alerts
        return set()
    return handled_keys(Path(config.get("FAST_WATCH_STATE") or DEFAULT_STATE_FILE).expanduser())


def send_new_job_alerts(db=None, config: Optional[AlertConfig] = None,
                        sender: Optional[Sender] = None, now: Optional[datetime] = None,
                        first_run_since: Optional[datetime] = None) -> int:
    """Send alerts for newly seen matching jobs. Returns how many were sent.

    Never raises: alerting must not break a scraper cycle.
    """
    config = config or AlertConfig.load()
    if not config.enabled:
        return 0
    now = now or datetime.utcnow()
    close_db = False
    try:
        if sender is None:
            sender = build_sender(config)
        state = load_state(config.state_path)
        watermark = _parse_time(state["watermark"])
        if watermark is None:
            since = first_run_since or (now - FIRST_RUN_LOOKBACK)
        else:
            since = watermark - WATERMARK_OVERLAP

        if db is None:
            from app.db.database import get_db
            db = next(get_db())
            close_db = True
        # Jobs the fast watcher (app/fast_watch.py) already alerted are not sent again.
        already_sent = set(state["sent"]) | _fast_watch_keys(config)
        jobs = find_alert_jobs(db, config, since, now, already_sent=already_sent)

        sent_count = 0
        failed = False
        for start in range(0, len(jobs), config.max_per_message):
            chunk = jobs[start:start + config.max_per_message]
            try:
                sender(message_title(chunk), format_message(chunk, now), chunk)
            except Exception as exc:
                logger.error("Job alert via %s failed (%s jobs pending): %s",
                             config.channel, len(jobs) - start, exc)
                failed = True
                break
            stamp = now.isoformat()
            for job in chunk:
                state["sent"][job["key"]] = stamp
            sent_count += len(chunk)
            # Persist after every message so a crash mid-batch cannot resend.
            save_state(config.state_path, state)

        if not failed:
            state["watermark"] = now.isoformat()
        state["sent"] = _prune_sent(state["sent"], now)
        save_state(config.state_path, state)
        if sent_count:
            logger.info("Sent %s new-job alert(s) via %s", sent_count, config.channel)
        return sent_count
    except Exception as exc:
        logger.error("Job alert check failed: %s", exc)
        return 0
    finally:
        if close_db:
            db.close()


class AlertFlusher:
    """Runs the alert check during a scraper cycle at most every N minutes.

    A full cycle takes a while; flushing as results land means a posting
    alerts within minutes of its scraper finishing instead of at cycle end.
    """

    def __init__(self, cycle_started: datetime, config: Optional[AlertConfig] = None,
                 clock: Callable[[], float] = time.monotonic):
        self.config = config or AlertConfig.load()
        # Naive UTC, like Job.first_seen.
        if cycle_started.tzinfo is not None:
            cycle_started = cycle_started.replace(tzinfo=None) - (cycle_started.utcoffset() or timedelta())
        self.cycle_started = cycle_started
        self.clock = clock
        self.last_flush = clock()

    def maybe_flush(self) -> int:
        if not self.config.enabled:
            return 0
        if self.clock() - self.last_flush < self.config.flush_minutes * 60:
            return 0
        return self.flush()

    def flush(self) -> int:
        if not self.config.enabled:
            return 0
        self.last_flush = self.clock()
        return send_new_job_alerts(config=self.config, first_run_since=self.cycle_started)
