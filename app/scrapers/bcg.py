"""Boston Consulting Group jobs from its Phenom Career Connect board."""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_bcg_jobs(roles, days=7):
    """Return Boston Consulting Group jobs posted in the last `days` days, grouped by role."""
    return fetch_phenom_jobs("https://careers.bcg.com", roles, days, locale_path="/global/en")
