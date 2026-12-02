"""Photon jobs from its Oracle HCM board."""
from app.scrapers.ats_boards import fetch_oracle_hcm_jobs


def get_photon_jobs(roles, days=7):
    """Return Photon jobs posted in the last `days` days, grouped by role."""
    return fetch_oracle_hcm_jobs("fa-ertb-saasfaprod1.fa.ocs.oraclecloud.com", "CX_2", roles, days)
