"""Shaw Industries jobs from its Phenom Career Connect board."""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_shaw_jobs(roles, days=7):
    """Return Shaw Industries jobs posted in the last `days` days, grouped by role."""
    return fetch_phenom_jobs("https://careers.shawinc.com", roles, days)
