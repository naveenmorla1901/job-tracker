"""First Solar jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_firstsolar_jobs(roles, days=7):
    """Return First Solar jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("fa-esbv-saasfaprod1.fa.ocs.oraclecloud.com", "CX_7", roles, days)
