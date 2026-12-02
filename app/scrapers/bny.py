"""BNY Mellon jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_bny_jobs(roles, days=7):
    """Return BNY Mellon jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("eofe.fa.us2.oraclecloud.com", "BNY-Careers", roles, days)
