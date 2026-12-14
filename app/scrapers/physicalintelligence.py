"""Physical Intelligence jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_physicalintelligence_jobs(roles, days=7):
    """Return Physical Intelligence jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("physicalintelligence", roles, days)
