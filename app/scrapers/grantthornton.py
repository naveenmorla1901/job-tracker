"""Grant Thornton jobs from its Oracle career site."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_grantthornton_jobs(roles, days=7):
    """Return Grant Thornton jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("ehzq.fa.us2.oraclecloud.com", "CX_1", roles, days)
