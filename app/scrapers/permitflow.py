"""PermitFlow jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_permitflow_jobs(roles, days=7):
    """Return PermitFlow jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("permitflow", roles, days)
