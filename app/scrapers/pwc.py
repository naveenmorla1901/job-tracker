"""PwC jobs from its Phenom Career Connect board."""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_pwc_jobs(roles, days=7):
    """Return PwC jobs posted in the last `days` days, grouped by role."""
    return fetch_phenom_jobs("https://jobs-us.pwc.com", roles, days, locale_path="/us/en")
