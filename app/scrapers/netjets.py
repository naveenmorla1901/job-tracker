"""NetJets jobs from its SuccessFactors board."""
from app.scrapers.ats_boards import fetch_successfactors_jobs


def get_netjets_jobs(roles, days=7):
    """Return NetJets jobs posted in the last `days` days, grouped by role."""
    return fetch_successfactors_jobs(
        "https://netjets.jobs.hr.cloud.sap/us/go/NetJets-Corporate-Jobs/9621000/",
        roles,
        days,
    )
