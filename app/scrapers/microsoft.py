"""Microsoft jobs from its Eightfold careers site."""
from app.scrapers.ats_boards import fetch_eightfold_jobs


def get_microsoft_jobs(roles, days=7):
    """Return Microsoft jobs posted in the last `days` days, grouped by role."""
    return fetch_eightfold_jobs("https://apply.careers.microsoft.com", "microsoft.com", roles, days)
