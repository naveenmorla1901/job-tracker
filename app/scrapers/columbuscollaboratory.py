"""Columbus Collaboratory jobs from its ADP career center."""
from app.scrapers.ats_boards import fetch_adp_jobs


def get_columbuscollaboratory_jobs(roles, days=7):
    """Return Columbus Collaboratory jobs posted in the last `days` days, grouped by role."""
    return fetch_adp_jobs("5d5085c5-5799-40cd-ae96-c7e0621cd1bc", roles, days)
