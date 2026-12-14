"""Ciklum jobs from its Oracle career site."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_ciklum_jobs(roles, days=7):
    """Return Ciklum jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("ialmme.fa.ocs.oraclecloud.com", "ciklum-career", roles, days)
