"""SpaceX jobs from its Greenhouse board.

The board also lists the SpaceXSI program, which is xAI's hiring pipeline and
belongs to the ``x`` scraper. Keep those out so one posting is not stored under
both companies.
"""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_spacex_jobs(roles, days=7):
    """Return SpaceX jobs posted in the last `days` days, grouped by role."""
    return fetch_greenhouse_jobs("spacex", roles, days, exclude_program="SpaceXSI")
