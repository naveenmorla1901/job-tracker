"""Emerson Electric jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_emerson_jobs(roles, days=7):
    """Return Emerson Electric jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("hdjq.fa.us2.oraclecloud.com", "CX_1", roles, days)
