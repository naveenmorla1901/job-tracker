"""Atlantic Coast Mortgage jobs from its Rippling board."""
from app.scrapers.ats_boards import fetch_rippling_jobs


def get_atlanticcoastmortgage_jobs(roles, days=7):
    """Return Atlantic Coast Mortgage jobs posted in the last `days` days."""
    return fetch_rippling_jobs("atlantic-coast-mortgage", roles, days)
