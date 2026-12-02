"""Hilton jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_hilton_jobs(roles, days=7):
    """Return Hilton jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("efet.fa.us2.oraclecloud.com", "CX_1009", roles, days)
