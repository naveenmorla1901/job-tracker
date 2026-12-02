"""Fanatics jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_fanatics_jobs(roles, days=7):
    """Return Fanatics jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("fa-exki-saasfaprod1.fa.ocs.oraclecloud.com", "CX_1", roles, days)
