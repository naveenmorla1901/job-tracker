"""Columbus Metropolitan Library jobs from its ADP career center."""
from app.scrapers.ats_boards import fetch_adp_jobs


def get_columbusmetropolitanlibrary_jobs(roles, days=7):
    """Return Columbus Metropolitan Library jobs posted in the last `days` days, grouped by role."""
    return fetch_adp_jobs(
        "32cd786e-c6b9-4eee-afc2-3fdbcaeb90cb",
        roles,
        days, cc_id="19000101_000001",
    )
