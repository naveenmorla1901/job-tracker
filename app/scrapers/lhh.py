"""LHH jobs from its Jobvite board."""
from app.scrapers.ats_boards import fetch_jobvite_jobs


def get_lhh_jobs(roles, days=7):
    """Return LHH jobs posted in the last `days` days, grouped by role."""
    return fetch_jobvite_jobs("lhhcareers", roles, days)
