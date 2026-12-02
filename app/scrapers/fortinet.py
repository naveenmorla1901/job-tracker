"""Fortinet jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_fortinet_jobs(roles, days=7):
    """Return Fortinet jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("edel.fa.us2.oraclecloud.com", "CX_2001", roles, days)
