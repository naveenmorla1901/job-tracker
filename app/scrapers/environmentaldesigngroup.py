"""Environmental Design Group jobs from its Paylocity job board."""
from app.scrapers.ats_boards import fetch_paylocity_jobs


def get_environmentaldesigngroup_jobs(roles, days=7):
    """Return Environmental Design Group jobs posted in the last `days` days, grouped by role."""
    return fetch_paylocity_jobs(
        "dd0ba3ef-ce31-419f-ab8a-6ddd9957bf57/Environmental-Design-Group",
        roles,
        days,
    )
