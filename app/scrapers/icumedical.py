"""ICU Medical jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_icumedical_jobs(roles, days=7):
    """Return ICU Medical jobs posted in the last `days` days."""
    return fetch_oracle_hcm_jobs(
        "eduu.fa.us2.oraclecloud.com",
        "CX_1",
        roles,
        days,
    )
