"""WD Partners jobs from its Jobvite board."""
from app.scrapers.ats_boards import fetch_jobvite_jobs


def get_wdpartners_jobs(roles, days=7):
    """Return WD Partners jobs posted in the last `days` days."""
    return fetch_jobvite_jobs("wdpartners", roles, days)
