"""Ohio Department of Administrative Services jobs from its Taleo board."""
from app.scrapers.ats_boards import fetch_taleo_jobs


def get_ohiodas_jobs(roles, days=7):
    """Return Ohio Department of Administrative Services jobs posted in the last `days` days, grouped by role."""
    return fetch_taleo_jobs("https://dasstateoh.taleo.net/careersection/oh_ext/jobsearch.ftl", roles, days)
