"""American Express jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_americanexpress_jobs(roles, days=7):
    """Return American Express jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("egug.fa.us2.oraclecloud.com", "CX_1", roles, days)
