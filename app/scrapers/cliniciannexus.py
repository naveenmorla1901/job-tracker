"""Clinician Nexus jobs from its ADP career center."""
from app.scrapers.ats_boards import fetch_adp_jobs


def get_cliniciannexus_jobs(roles, days=7):
    """Return Clinician Nexus jobs posted in the last `days` days, grouped by role."""
    return fetch_adp_jobs(
        "7ad3398c-57a1-4ace-b31b-dd2ee184d67e",
        roles,
        days, cc_id="9200265979191_2",
    )
