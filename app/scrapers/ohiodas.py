"""Ohio Department of Administrative Services jobs from the State of Ohio Cornerstone board.

The state moved off Taleo (dasstateoh.taleo.net now shows "Career Section
Unavailable"); careers.ohio.gov hands off to stateofohio.csod.com.
"""
from app.scrapers.ats_boards import fetch_cornerstone_jobs


def get_ohiodas_jobs(roles, days=7):
    """Return State of Ohio jobs posted in the last `days` days, grouped by role."""
    return fetch_cornerstone_jobs("stateofohio", roles, days)
