"""Gen Digital jobs from its Ashby board."""
from app.scrapers.ats_boards import fetch_ashby_jobs


def get_gendigital_jobs(roles, days=7):
    """Return Gen Digital jobs posted in the last `days` days, grouped by role."""
    return fetch_ashby_jobs("gen-digital", roles, days)
