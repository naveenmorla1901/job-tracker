"""Interface.ai jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_interfaceai_jobs(roles, days=7):
    """Return Interface.ai jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("interface-ai", roles, days)
