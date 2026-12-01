"""Triple Whale jobs from its Greenhouse board."""
from app.scrapers.ats_boards import fetch_greenhouse_jobs


def get_triplewhale_jobs(roles, days=7):
    """Return Triple Whale jobs posted in the last `days` days."""
    return fetch_greenhouse_jobs("triplewhale", roles, days)
