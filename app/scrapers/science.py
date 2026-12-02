"""Science Corporation jobs from its public open-positions page.

The authenticated board at jobs.science.xyz requires login. The marketing site
lists every opening at /careers/open-positions with public detail pages.
"""
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from app.scrapers.ats_boards import HTML_HEADERS, _clean, _parse_iso, _role_matcher

LIST_URL = "https://science.xyz/careers/open-positions/"
_JOB_HREF_RE = re.compile(r"/careers/([a-z0-9-]+)-(\d+)/?$", re.I)


def _parse_list(html, base_url):
    soup = BeautifulSoup(html or "", "html.parser")
    jobs = []
    seen = set()
    for anchor in soup.select('a[href*="/careers/"]'):
        href = anchor.get("href") or ""
        match = _JOB_HREF_RE.search(href)
        if not match:
            continue
        job_id = match.group(2)
        if job_id in seen:
            continue
        seen.add(job_id)
        text = anchor.get_text(" ", strip=True)
        # Prefer the slug title ("software-engineer") when the anchor text
        # appends location ("Software Engineer Alameda, CA, United States").
        slug_title = match.group(1).replace("-", " ").strip()
        title = slug_title.title() if slug_title else text
        location = "N/A"
        if text:
            lowered = text.lower()
            if slug_title and lowered.startswith(slug_title.lower()):
                rest = text[len(slug_title):].strip(" |,-")
                if rest:
                    location = rest
                    title = text[: len(text) - len(rest)].strip(" |,-") or title
            else:
                title = text
        jobs.append({
            "job_title": title,
            "job_id": job_id,
            "location": location,
            "job_url": urljoin(base_url, href.split("?")[0]),
            "date_posted": None,
            "employment_type": "N/A",
            "description": "N/A",
            "_posted": None,
        })
    return jobs


def _detail(job_url):
    response = requests.get(job_url, headers=HTML_HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    posted = None
    time_el = soup.select_one("main time[datetime], article time[datetime], time[datetime]")
    if time_el and time_el.get("datetime"):
        posted = _parse_iso(time_el.get("datetime"))
    main = soup.select_one("main, article, #main-content") or soup
    description = _clean(main.get_text(" ", strip=True), words=250)
    h1 = soup.select_one("h1")
    title = h1.get_text(" ", strip=True) if h1 else None
    return posted, description, title


def get_science_jobs(roles, days=7):
    """Return Science jobs posted in the last `days` days, grouped by role."""
    response = requests.get(LIST_URL, headers=HTML_HEADERS, timeout=30)
    response.raise_for_status()
    jobs = _parse_list(response.text, LIST_URL)
    matchers = [_role_matcher(role) for role in roles]
    matched = [
        job for job in jobs
        if any(matcher(job["job_title"]) for matcher in matchers)
    ]
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).date()
    failures = []
    for job in matched[:100]:
        try:
            posted, description, title = _detail(job["job_url"])
        except Exception as exc:
            failures.append(exc)
            continue
        job["description"] = description
        if title:
            job["job_title"] = title
        if posted:
            job["_posted"] = posted
            job["date_posted"] = posted.strftime("%Y-%m-%d")
    if failures:
        print(f"Error fetching {len(failures)} Science detail(s): {failures[0]}")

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
