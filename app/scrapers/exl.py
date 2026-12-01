"""EXL Service jobs from its Oracle HCM Candidate Experience board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_exl_jobs(roles, days=7):
    """Return EXL Service jobs posted in the last `days` days."""
    return fetch_oracle_hcm_jobs(
        "fa-ewjt-saasfaprod1.fa.ocs.oraclecloud.com",
        "CX_2",
        roles,
        days,
    )
