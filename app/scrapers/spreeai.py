"""SpreeAI jobs from its Rippling board."""
from app.scrapers.ats_boards import fetch_rippling_jobs


def get_spreeai_jobs(roles, days=7):
    """Return SpreeAI jobs posted in the last `days` days, grouped by role."""
    return fetch_rippling_jobs("spreeai", roles, days)
