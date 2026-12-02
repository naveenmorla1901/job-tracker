"""Eight Sleep jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_eightsleep_jobs(roles, days=7):
    """Return Eight Sleep jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("eightsleep", roles, days)
