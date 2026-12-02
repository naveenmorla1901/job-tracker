"""Marriott International jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_marriott_jobs(roles, days=7):
    """Return Marriott International jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("ejwl.fa.us2.oraclecloud.com", "MI_CS_1", roles, days)
