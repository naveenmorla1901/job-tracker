"""Date-window filtering shared by the scheduler.

Most scrapers compare a date-only ``datePosted`` against ``datetime.now() -
days``. A job posted exactly ``days`` ago parses to midnight, which is earlier
than the current clock time, so the scraper silently drops it. The scheduler
therefore asks scrapers for one extra day and trims the result by calendar date.
"""
from datetime import date, datetime, time, timedelta, timezone

# Other date shapes seen in career-site feeds when a scraper passes the raw
# value through (its own formatter failed): US numeric and spelled-out months.
_EXTRA_FORMATS = ("%m/%d/%Y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y")


def parse_posted_date(value):
    """Parse a scraper's ``date_posted`` value into a date, or None."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text or text.upper() == "N/A":
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").date()
    except ValueError:
        pass
    for fmt in _EXTRA_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    # Unix timestamps in seconds or milliseconds (Lever-style createdAt).
    if text.isdigit() and len(text) in (10, 13):
        seconds = int(text) / (1000 if len(text) == 13 else 1)
        return datetime.fromtimestamp(seconds, tz=timezone.utc).date()
    return None


def resolve_date_posted(value, existing=None, now=None):
    """The ``date_posted`` to store for a job, as a naive UTC datetime.

    A readable date from the scraper always wins. When the scraper gives no
    date, or one we can't read, keep what is already stored (``existing``) so
    an old posting does not look freshly posted on every scrape. A brand-new
    job with no readable date gets ``now``, the same moment as its first_seen.
    """
    posted = parse_posted_date(value)
    if posted is not None:
        return datetime.combine(posted, time.min)
    if existing is not None:
        return existing
    return now or datetime.utcnow()


def filter_jobs_to_window(jobs_data, days_back, now=None):
    """Keep jobs posted on or after the first day of the ``days_back`` window.

    Jobs without a parseable date are kept: a missing date should not hide a
    posting, and the scraper already decided it was recent enough to return.
    """
    today = (now or datetime.now(timezone.utc)).date()
    cutoff = today - timedelta(days=days_back)
    filtered = {}
    for role, jobs in (jobs_data or {}).items():
        kept = []
        for job in jobs or []:
            posted = parse_posted_date(job.get("date_posted"))
            if posted is None or posted >= cutoff:
                kept.append(job)
        filtered[role] = kept
    return filtered
