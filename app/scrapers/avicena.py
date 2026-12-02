"""Avicena jobs from its Octopyd / Prolinkd careers embed."""
import requests

from app.scrapers.ats_boards import HEADERS, _by_role, _clean, _parse_iso

# data-company-hash on https://avicena.tech/careers/
COMPANY_HASH = "Mjc6YWJiZTdkODBmMTg2"
API_URL = f"https://v3.prolinkd.net/api/company/jobs/{COMPANY_HASH}"


def get_avicena_jobs(roles, days=7):
    """Return Avicena jobs posted in the last `days` days, grouped by role."""
    response = requests.get(API_URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    payload = response.json() or {}
    postings = ((payload.get("data") or {}).get("jobs")) or []
    jobs = []
    for posting in postings:
        posted = _parse_iso(posting.get("created_at"))
        location = posting.get("location") or "N/A"
        if isinstance(location, dict):
            location = (
                location.get("name")
                or location.get("city")
                or ", ".join(
                    part for part in (
                        location.get("city"),
                        location.get("state"),
                        location.get("country"),
                    ) if part
                )
                or "N/A"
            )
        jobs.append({
            "job_title": posting.get("title", "N/A"),
            "job_id": str(posting.get("uuid") or ""),
            "location": location,
            "job_url": posting.get("url") or "N/A",
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": posting.get("employment_type") or posting.get("job_type") or "N/A",
            "description": _clean(posting.get("description") or posting.get("content")),
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)
