"""Blue Yonder jobs from its Phenom Career Connect board."""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_blueyonder_jobs(roles, days=7):
    """Return Blue Yonder jobs posted in the last `days` days, grouped by role."""
    return fetch_phenom_jobs("https://careers.blueyonder.com", roles, days, locale_path="/us/en")
