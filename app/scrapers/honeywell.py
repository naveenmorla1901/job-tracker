"""Honeywell jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_honeywell_jobs(roles, days=7):
    """Return Honeywell jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("ibqbjb.fa.ocs.oraclecloud.com", "Honeywell", roles, days)
