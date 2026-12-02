"""Tractian jobs from its custom careers site (SSR job cards, no public ATS)."""
import json
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from app.scrapers.ats_boards import HTML_HEADERS, _clean, _parse_iso, _role_matcher

JOBS_URL = "https://careers.tractian.com/jobs"
_JOB_ATTR_RE = re.compile(
    r'data-ph-capture-attribute-job_id="(?P<job_id>[^"]+)"'
    r'.*?data-ph-capture-attribute-job_title="(?P<title>[^"]*)"'
    r'.*?data-ph-capture-attribute-department="(?P<department>[^"]*)"'
    r'.*?data-ph-capture-attribute-location="(?P<location>[^"]*)"'
    r'.*?data-ph-capture-attribute-work_type="(?P<work_type>[^"]*)"',
    re.S,
)


def _list_jobs(html):
    jobs = []
    seen = set()
    for match in _JOB_ATTR_RE.finditer(html or ""):
        job_id = match.group("job_id")
        if not job_id or job_id in seen:
            continue
        seen.add(job_id)
        work_type = (match.group("work_type") or "").strip()
        location = (match.group("location") or "").strip() or "N/A"
        if work_type and work_type.lower() not in location.lower():
            location = f"{location} ({work_type})"
        jobs.append({
            "job_title": (match.group("title") or "").strip() or "N/A",
            "job_id": job_id,
            "location": location,
            "job_url": urljoin(JOBS_URL + "/", job_id),
            "date_posted": None,
            "employment_type": work_type or "N/A",
            "description": "N/A",
            "_posted": None,
        })
    return jobs


def _detail(job_url):
    response = requests.get(job_url, headers=HTML_HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    description = "N/A"
    posted = None
    for script in soup.find_all("script", {"type": "application/ld+json"}):
        try:
            data = json.loads(script.string or "{}")
        except Exception:
            continue
        if isinstance(data, list):
            data = next(
                (
                    item for item in data
                    if isinstance(item, dict) and item.get("@type") == "JobPosting"
                ),
                {},
            )
        if not isinstance(data, dict) or data.get("@type") != "JobPosting":
            continue
        posted = _parse_iso(data.get("datePosted")) or posted
        if data.get("description"):
            description = _clean(data.get("description"))
        break
    if description == "N/A":
        main = soup.select_one("main") or soup
        description = _clean(main.get_text(" ", strip=True), words=250)
    return posted, description


def get_tractian_jobs(roles, days=7):
    """Return Tractian jobs, grouped by role.

    The careers site does not expose posted dates on the list page, and detail
    pages often omit them too. Undated role matches are kept so the board stays
    useful; the scheduler's date window then preserves missing dates.
    """
    response = requests.get(JOBS_URL, headers=HTML_HEADERS, timeout=30)
    response.raise_for_status()
    jobs = _list_jobs(response.text)
    matchers = [_role_matcher(role) for role in roles]
    matched = [
        job for job in jobs
        if any(matcher(job["job_title"]) for matcher in matchers)
    ]
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    failures = []
    for job in matched[:100]:
        try:
            posted, description = _detail(job["job_url"])
        except Exception as exc:
            failures.append(exc)
            continue
        job["description"] = description
        if posted:
            job["_posted"] = posted
            job["date_posted"] = posted.strftime("%Y-%m-%d")
    if failures:
        print(f"Error fetching {len(failures)} Tractian detail(s): {failures[0]}")

    results = {}
    for role in roles:
        matches = _role_matcher(role)
        kept = []
        for job in jobs:
            if not matches(job["job_title"]):
                continue
            posted = job.get("_posted")
            if posted and posted.date() < cutoff:
                continue
            kept.append({k: v for k, v in job.items() if k != "_posted"})
        results[role] = kept
    return results
