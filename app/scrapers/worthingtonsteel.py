"""Worthington Steel jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_worthingtonsteel_jobs(roles, days=7):
    """Return Worthington Steel jobs posted in the last `days` days."""
    return fetch_oracle_hcm_jobs(
        "cbdt.fa.us2.oraclecloud.com",
        "WorthingtonSteelCareers",
        roles,
        days,
    )
