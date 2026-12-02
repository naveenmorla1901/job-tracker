"""Jerry.ai jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_jerryai_jobs(roles, days=7):
    """Return Jerry.ai jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("Jerry.ai", roles, days)
