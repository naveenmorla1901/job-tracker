"""BDO jobs from its Oracle career site."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_bdo_jobs(roles, days=7):
    """Return BDO jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs(
        "ebqb.fa.us2.oraclecloud.com", "BDOExperiencedCareers",
        roles,
        days,
    )
