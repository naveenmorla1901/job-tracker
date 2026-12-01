"""Worthington Enterprises jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_worthington_jobs(roles, days=7):
    """Return Worthington Enterprises jobs posted in the last `days` days."""
    return fetch_oracle_hcm_jobs(
        "fa-eygo-saasfaprod1.fa.ocs.oraclecloud.com",
        "CX_2001",
        roles,
        days,
    )
