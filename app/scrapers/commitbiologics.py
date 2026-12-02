"""Commit Biologics jobs from its WordPress career pages."""
import json
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

from app.scrapers.ats_boards import HTML_HEADERS, _by_role, _clean, _parse_iso

CAREERS_URL = "https://commitbio.com/career"


def get_commitbiologics_jobs(roles, days=7):
    """Return Commit Biologics jobs posted in the last `days` days, grouped by role."""
    response = requests.get(CAREERS_URL, headers=HTML_HEADERS, timeout=30)
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    links = []
    seen = set()
    for anchor in soup.select('a[href*="/career/"]'):
        href = urljoin(CAREERS_URL, anchor.get("href") or "")
        if href.rstrip("/") == CAREERS_URL.rstrip("/"):
            continue
        if href in seen:
            continue
        seen.add(href)
        title = anchor.get_text(" ", strip=True)
        if not title:
            continue
        links.append((title, href))

    jobs = []
    for title, url in links:
        detail = requests.get(url, headers=HTML_HEADERS, timeout=30)
        detail.raise_for_status()
        page = BeautifulSoup(detail.text, "html.parser")
        posted = None
        description = "N/A"
        for script in page.find_all("script", {"type": "application/ld+json"}):
            try:
                data = json.loads(script.string or "{}")
            except Exception:
                continue
            nodes = data.get("@graph") if isinstance(data, dict) else data
            if isinstance(nodes, dict):
                nodes = [nodes]
            if not isinstance(nodes, list):
                continue
            for node in nodes:
                if not isinstance(node, dict):
                    continue
                if node.get("@type") in {"WebPage", "JobPosting"} and node.get("datePublished"):
                    posted = _parse_iso(node.get("datePublished")) or posted
                if node.get("@type") == "JobPosting" and node.get("description"):
                    description = _clean(node.get("description"))
        if description == "N/A":
            article = page.select_one("article, .entry-content, main") or page
            description = _clean(article.get_text(" ", strip=True))
        slug = url.rstrip("/").split("/")[-1]
        jobs.append({
            "job_title": title,
            "job_id": slug,
            "location": "N/A",
            "job_url": url,
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": "N/A",
            "description": description,
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)
