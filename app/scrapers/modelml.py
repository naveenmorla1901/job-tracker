"""Model ML jobs from its Nodi careers board API."""
import requests

from app.scrapers.ats_boards import HEADERS, _by_role, _clean, _parse_iso

COMPANY = "Model ML"
API_URL = f"https://api.nodi.global/job-offers/active/company/{COMPANY}"


def get_modelml_jobs(roles, days=7):
    """Return Model ML jobs posted in the last `days` days, grouped by role."""
    response = requests.get(API_URL, headers=HEADERS, timeout=30)
    response.raise_for_status()
    jobs = []
    for posting in response.json() or []:
        if (posting.get("status") or "").lower() not in {"", "active"}:
            continue
        posted = _parse_iso(posting.get("created_at") or posting.get("updated_at"))
        job_id = str(posting.get("id") or "")
        jobs.append({
            "job_title": posting.get("title", "N/A"),
            "job_id": job_id,
            "location": posting.get("location") or "N/A",
            "job_url": f"https://app.nodi.global/jobs/public/{job_id}" if job_id else "N/A",
            "date_posted": posted.strftime("%Y-%m-%d") if posted else None,
            "employment_type": posting.get("type") or "N/A",
            "description": _clean(posting.get("description")),
            "_posted": posted,
        })
    return _by_role(jobs, roles, days)
