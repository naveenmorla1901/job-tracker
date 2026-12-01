"""Honda jobs from its Phenom Career Connect board."""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_honda_jobs(roles, days=7):
    """Return Honda jobs posted in the last `days` days."""
    return fetch_phenom_jobs(
        "https://careers.honda.com",
        roles,
        days,
        locale_path="/us/en",
    )
