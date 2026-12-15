"""T-CETRA jobs from its Paylocity board."""
from app.scrapers.ats_boards import fetch_paylocity_jobs


def get_tcetra_jobs(roles, days=7):
    """Return T-CETRA jobs posted in the last `days` days, grouped by role."""
    return fetch_paylocity_jobs("edad4d34-fccc-45f2-b2d2-1c70cec910f2", roles, days)
