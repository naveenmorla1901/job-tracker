"""Baker Hughes jobs from its Phenom Career Connect board."""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_bakerhughes_jobs(roles, days=7):
    """Return Baker Hughes jobs posted in the last `days` days, grouped by role."""
    return fetch_phenom_jobs("https://careers.bakerhughes.com", roles, days, locale_path="/us/en")
