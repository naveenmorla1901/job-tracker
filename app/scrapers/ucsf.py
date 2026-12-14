"""UCSF jobs from its Oracle career site."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_ucsf_jobs(roles, days=7):
    """Return UCSF jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("iazuqy.fa.ocs.oraclecloud.com", "CX_1", roles, days)
