"""Westfield Insurance jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_westfield_jobs(roles, days=7):
    """Return Westfield Insurance jobs posted in the last `days` days."""
    return fetch_oracle_hcm_jobs(
        "fa-exdv-saasfaprod1.fa.ocs.oraclecloud.com",
        "Careers",
        roles,
        days,
    )
