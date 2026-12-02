"""Mars jobs from its Phenom Career Connect board."""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_mars_jobs(roles, days=7):
    """Return Mars jobs posted in the last `days` days, grouped by role."""
    return fetch_phenom_jobs("https://careers.mars.com", roles, days, locale_path="/global/en")
