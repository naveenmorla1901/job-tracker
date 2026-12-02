"""Modern Industrials jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_modernindustrials_jobs(roles, days=7):
    """Return Modern Industrials jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("modern-industrials", roles, days)
