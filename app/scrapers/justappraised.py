"""Just Appraised jobs from its Rippling board."""
from app.scrapers.ats_boards import fetch_rippling_jobs


def get_justappraised_jobs(roles, days=7):
    """Return Just Appraised jobs posted in the last `days` days, grouped by role."""
    return fetch_rippling_jobs("just-appraised-jobs", roles, days)
