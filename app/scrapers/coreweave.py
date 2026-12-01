"""CoreWeave jobs from its Greenhouse board.

Posting pages are a JavaScript career shell, so HTML title checks stay generic;
``job_url`` keeps Greenhouse's ``absolute_url`` (includes ``gh_jid``) which the
live site uses to open the correct requisition.
"""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_coreweave_jobs(roles, days=7):
    """Return CoreWeave jobs posted in the last `days` days."""
    return fetch_greenhouse_jobs("coreweave", roles, days)
