"""Amazon jobs from the public amazon.jobs search JSON API."""
from __future__ import annotations

from datetime import datetime, timezone

import requests
from dateutil.parser import parse as parse_date

from app.scrapers.ats_boards import _by_role, _clean, _role_matcher, _search_phrase

SEARCH_URL = "https://www.amazon.jobs/en/search.json"
BASE = "https://www.amazon.jobs"
HEADERS = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
}
PAGE_SIZE = 20
MAX_PAGES = 3


def get_amazon_jobs(roles, days=7):
    """Return Amazon jobs posted in the last `days` days, grouped by role."""
    candidates = {}
    for role in roles:
        phrase = _search_phrase(role) or role
        matcher = _role_matcher(role)
        try:
            for page in range(MAX_PAGES):
                response = requests.get(
                    SEARCH_URL,
                    params={
                        "base_query": phrase,
                        "offset": page * PAGE_SIZE,
                        "result_limit": PAGE_SIZE,
                        "sort": "recent",
                    },
                    headers=HEADERS,
                    timeout=30,
                )
                response.raise_for_status()
                payload = response.json()
                jobs = payload.get("jobs") or []
                if not jobs:
                    break
                for job in jobs:
                    title = job.get("title") or ""
                    if not matcher(title):
                        continue
                    job_id = str(
                        job.get("id_icims")
                        or (job.get("job_path") or "").rstrip("/").split("/")[-2]
                        or job.get("id")
                        or ""
                    )
                    if not job_id or job_id in candidates:
                        continue
                    posted = _amazon_posted(job.get("posted_date") or job.get("updated_time"))
                    path = job.get("job_path") or ""
                    job_url = f"{BASE}{path}" if path.startswith("/") else (path or "N/A")
                    candidates[job_id] = {
                        "job_title": title,
                        "job_id": job_id,
                        "location": job.get("normalized_location")
                        or job.get("location")
                        or "N/A",
                        "job_url": job_url,
                        "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
                        "employment_type": job.get("job_schedule_type") or "N/A",
                        "description": _clean(
                            job.get("description_short") or job.get("description") or "N/A"
                        ),
                        "_posted": posted,
                    }
                total = payload.get("hits") or 0
                if (page + 1) * PAGE_SIZE >= total:
                    break
        except Exception as exc:
            print(f"Error fetching {role} jobs: {exc}")
    return _by_role(list(candidates.values()), roles, days)


def _amazon_posted(value):
    if not value:
        return None
    try:
        parsed = parse_date(str(value))
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo:
        return parsed.astimezone(timezone.utc)
    return parsed.replace(tzinfo=timezone.utc)
