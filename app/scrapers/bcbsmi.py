"""Blue Cross Blue Shield of Michigan jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_bcbsmi_jobs(roles, days=7):
    """Return Blue Cross Blue Shield of Michigan jobs posted in the last `days` days."""
    return fetch_oracle_hcm_jobs("ejko.fa.us2.oraclecloud.com", "CX_3", roles, days)
