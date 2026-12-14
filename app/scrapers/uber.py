"""Uber jobs from its Oracle career site."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_uber_jobs(roles, days=7):
    """Return Uber jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("iaziqy.fa.ocs.oraclecloud.com", "UberCareers", roles, days)
