"""Staples jobs from its Oracle career site."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_staples_jobs(roles, days=7):
    """Return Staples jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs(
        "fa-exhh-saasfaprod1.fa.ocs.oraclecloud.com", "StaplesInc",
        roles,
        days,
    )
