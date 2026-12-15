"""Board International jobs from its JazzHR board."""
from app.scrapers.ats_boards import fetch_jazzhr_jobs


def get_boardinternational_jobs(roles, days=7):
    """Return Board International jobs posted in the last `days` days, grouped by role."""
    return fetch_jazzhr_jobs("boardinternationalsa", roles, days)
