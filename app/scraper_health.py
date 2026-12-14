"""Turn raw scraper run records into a plain-English health verdict.

A run's status says what happened in *one* cycle. "Empty" in particular is
ambiguous on its own: a board with no new DS/ML postings this week looks the
same as a scraper whose selectors broke a month ago. Health adds history (when
did this scraper last return jobs?) and the error's root cause, so the
dashboard can say "nothing new this week" vs "broken, look at it".

Pure functions only; the API endpoint feeds them rows from ``scraper_runs``.
"""
from datetime import datetime, timedelta
from typing import Dict, Iterable, List, Optional, Tuple

# Health values, most urgent first. The dashboard shows them in this order.
BROKEN = "broken"
STALE = "stale"
RATE_LIMITED = "rate_limited"
SKIPPED = "skipped"
DEGRADED = "degraded"
UNAVAILABLE = "unavailable"
INTERRUPTED = "interrupted"
QUIET = "quiet"
WORKING = "working"
RUNNING = "running"
NEVER_RUN = "never_run"

HEALTH_ORDER = (
    BROKEN, STALE, RATE_LIMITED, SKIPPED, DEGRADED, UNAVAILABLE, INTERRUPTED,
    QUIET, WORKING, RUNNING, NEVER_RUN,
)
# "Needs attention" is what is failing now. Stale scrapers are listed apart:
# most are small companies that rarely post DS/ML roles.
NEEDS_ATTENTION = (BROKEN, RATE_LIMITED, SKIPPED, DEGRADED)
REVIEW = (STALE,)

HEALTH_LABELS = {
    BROKEN: "Broken",
    STALE: "Silent",
    RATE_LIMITED: "Rate-limited",
    SKIPPED: "Skipped",
    DEGRADED: "Degraded",
    UNAVAILABLE: "Site down",
    INTERRUPTED: "Interrupted",
    QUIET: "Quiet",
    WORKING: "Working",
    RUNNING: "Running",
    NEVER_RUN: "Not run yet",
}

HEALTH_HELP = {
    BROKEN: "Errored and returned nothing (URL/API changed, blocked, crash). Needs a fix.",
    STALE: "Runs cleanly but has returned no matching job for 3+ weeks (or ever). "
           "Often a small company with no DS/ML openings; sometimes a moved board.",
    RATE_LIMITED: "The site throttled us (HTTP 429). A proxy/pacing problem, "
                  "not a bug in this scraper.",
    SKIPPED: "Some or all requests were never sent because every Workday proxy "
             "was cooling down. The site did not refuse anything.",
    DEGRADED: "Returned jobs, but some requests failed (e.g. a few detail pages).",
    UNAVAILABLE: "The company's job site was down; retried next cycle.",
    INTERRUPTED: "The server restarted mid-run; retried next cycle.",
    QUIET: "Working, just no new matching postings in the last week.",
    WORKING: "Returned jobs with no errors.",
    RUNNING: "Running right now.",
    NEVER_RUN: "Registered but waiting for its first scheduled cycle.",
}

# Root-cause buckets for error text, checked in order.
ERROR_KINDS = (
    ("skipped", ("request(s) skipped", "request skipped")),
    ("rate_limited", ("429", "too many requests")),
    ("worker_crash", ("pool restart limit", "brokenprocesspool", "worker failed",
                      "process in the process pool")),
    ("not_found", ("404", "410", "not found")),
    ("timeout", ("timeout", "timed out")),
    ("tls", ("ssl", "certificate")),
    ("blocked", ("401", "403", "unauthorized", "forbidden", "520", "cloudflare")),
    ("proxy", ("407", "proxyerror", "proxy authentication")),
    ("server_error", ("500", "502", "503", "504", "internal server error", "bad gateway")),
    ("parse", ("jsondecode", "expecting value", "keyerror", "attributeerror",
               "indexerror", "typeerror")),
    ("connection", ("connection", "max retries exceeded", "name resolution", "getaddrinfo")),
)

ERROR_KIND_LABELS = {
    "skipped": "Skipped (proxies busy)",
    "rate_limited": "Rate limited (429)",
    "worker_crash": "Worker crashed",
    "not_found": "Page/API not found (404)",
    "timeout": "Timed out",
    "tls": "SSL/certificate error",
    "blocked": "Blocked (401/403/Cloudflare)",
    "proxy": "Proxy error",
    "server_error": "Site error (5xx)",
    "parse": "Response format changed",
    "connection": "Connection failed",
    "other": "Other error",
}

# An empty scraper that returned jobs within this many days is "quiet";
# older (or never) is "stale".
STALE_AFTER_DAYS = 21


def classify_error(message: Optional[str]) -> Optional[str]:
    """Root-cause bucket for an error message, or None when there is none."""
    text = (message or "").lower()
    if not text or "returned 0 jobs for the searched roles" in text:
        return None
    for kind, needles in ERROR_KINDS:
        if any(needle in text for needle in needles):
            return kind
    return "other"


def first_error_line(message: Optional[str]) -> str:
    """The most informative single line of a (possibly multi-line) error."""
    lines = [line.strip() for line in (message or "").splitlines() if line.strip()]
    if not lines:
        return ""
    if "request(s) skipped" in lines[0]:
        return lines[0][:300]
    for line in lines:
        if line.lower().startswith(("error", "traceback", "httperror", "requests.", "exception")):
            return line[:300]
    return lines[-1][:300]


def _days_ago(when: Optional[datetime], now: datetime) -> Optional[float]:
    if when is None:
        return None
    return max((now - when).total_seconds() / 86400.0, 0.0)


def describe_age(days: Optional[float]) -> str:
    if days is None:
        return "never"
    if days < 1:
        hours = int(days * 24)
        return "just now" if hours < 1 else "{}h ago".format(hours)
    return "{}d ago".format(int(days))


def assess(
    status: str,
    error_message: Optional[str],
    last_jobs_at: Optional[datetime],
    first_run_at: Optional[datetime],
    now: datetime,
    stale_after_days: int = STALE_AFTER_DAYS,
) -> Tuple[str, str, Optional[str]]:
    """Return ``(health, reason, error_kind)`` for one scraper's latest run.

    ``last_jobs_at`` is the end of the newest run that returned jobs;
    ``first_run_at`` the start of the oldest recorded run (to tell a new
    scraper from one that has been silent for weeks).
    """
    kind = classify_error(error_message)
    since_jobs = _days_ago(last_jobs_at, now)
    detail = first_error_line(error_message)

    if status == "never_run":
        return NEVER_RUN, HEALTH_HELP[NEVER_RUN], None
    if status == "running":
        return RUNNING, HEALTH_HELP[RUNNING], None
    if status == "success":
        return WORKING, HEALTH_HELP[WORKING], None
    if status == "skipped" or (status == "partial" and kind == "skipped"):
        return SKIPPED, detail if status == "skipped" and detail else HEALTH_HELP[SKIPPED], "skipped"
    if status == "partial":
        if kind == "rate_limited":
            return RATE_LIMITED, "Returned jobs, but the site throttled some requests (429).", kind
        return DEGRADED, "Returned jobs, but some requests failed: {}".format(detail), kind
    if status == "unavailable":
        return UNAVAILABLE, detail or HEALTH_HELP[UNAVAILABLE], None
    if status == "interrupted":
        return INTERRUPTED, HEALTH_HELP[INTERRUPTED], None
    if status == "failure":
        if kind == "rate_limited":
            return RATE_LIMITED, "Throttled by the site (429); returned nothing this run.", kind
        label = ERROR_KIND_LABELS.get(kind or "other", "Error")
        return BROKEN, "{}: {}".format(label, detail) if detail else label, kind or "other"

    # Empty: ran without errors, found nothing in the window.
    if since_jobs is not None and since_jobs <= stale_after_days:
        return QUIET, "No new matching postings this week; last returned jobs {}.".format(
            describe_age(since_jobs)), None
    tracked = _days_ago(first_run_at, now)
    if since_jobs is None and (tracked is None or tracked <= stale_after_days):
        return QUIET, "New scraper; no matching postings yet.", None
    if since_jobs is None:
        return STALE, "Has never returned a job in {} days of runs.".format(int(tracked)), None
    return STALE, "No jobs for {} days.".format(int(since_jobs)), None


def summarize(rows: Iterable[Dict]) -> Dict[str, object]:
    """Counts by health and by error kind for rows carrying those keys."""
    by_health = {h: 0 for h in HEALTH_ORDER}
    by_kind: Dict[str, int] = {}
    total = 0
    for row in rows:
        total += 1
        by_health[row["health"]] = by_health.get(row["health"], 0) + 1
        kind = row.get("error_kind")
        if kind and row["health"] in NEEDS_ATTENTION:
            by_kind[kind] = by_kind.get(kind, 0) + 1
    healthy = by_health[WORKING] + by_health[QUIET]
    attention = sum(by_health[h] for h in NEEDS_ATTENTION)
    return {
        "by_health": by_health,
        "by_error_kind": dict(sorted(by_kind.items(), key=lambda item: -item[1])),
        "healthy": healthy,
        "needs_attention": attention,
        "silent": by_health[STALE],
        "healthy_rate": round(healthy / total * 100, 1) if total else 0.0,
    }


def recent_window(now: datetime, days: int = 7) -> datetime:
    return now - timedelta(days=days)


def history_line(counts: Dict[str, int]) -> str:
    """Compact "3 ok · 1 empty · 2 failed" for the last few days of runs."""
    ok = counts.get("success", 0) + counts.get("partial", 0)
    parts: List[str] = []
    if ok:
        parts.append("{} ok".format(ok))
    if counts.get("empty"):
        parts.append("{} empty".format(counts["empty"]))
    failed = counts.get("failure", 0)
    if failed:
        parts.append("{} failed".format(failed))
    if counts.get("skipped"):
        parts.append("{} skipped".format(counts["skipped"]))
    other = counts.get("unavailable", 0) + counts.get("interrupted", 0)
    if other:
        parts.append("{} other".format(other))
    return " · ".join(parts) or "no runs"
