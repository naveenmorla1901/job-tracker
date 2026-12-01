"""Dell Technologies jobs from its Oracle HCM Candidate Experience board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_dell_jobs(roles, days=7):
    """Return Dell Technologies jobs posted in the last `days` days."""
    return fetch_oracle_hcm_jobs(
        "enterpriseplatform.dell.com",
        "careers",
        roles,
        days,
    )
