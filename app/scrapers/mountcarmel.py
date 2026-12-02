"""Mount Carmel Health System jobs from its Phenom Career Connect board."""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_mountcarmel_jobs(roles, days=7):
    """Return Mount Carmel Health System jobs posted in the last `days` days, grouped by role."""
    return fetch_phenom_jobs("https://jobs.trinity-health.org", roles, days, locale_path="/mountcarmel")
