"""8090 Solutions jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_8090solutions_jobs(roles, days=7):
    """Return 8090 Solutions jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("8090%20solutions%20inc", roles, days)
