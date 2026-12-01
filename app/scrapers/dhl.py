"""DHL Supply Chain jobs from its Phenom Career Connect board."""
from app.scrapers.ats_boards import fetch_phenom_jobs


def get_dhl_jobs(roles, days=7):
    """Return DHL Supply Chain jobs posted in the last `days` days."""
    return fetch_phenom_jobs(
        "https://careers.dhl.com",
        roles,
        days,
        locale_path="/us/en",
    )
