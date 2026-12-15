"""UnitedHealth Group (UnitedHealthcare and Optum) jobs from its TalentBrew site."""
from app.scrapers.ats_boards import fetch_talentbrew_jobs


def get_unitedhealthgroup_jobs(roles, days=7):
    """Return UnitedHealth Group jobs posted in the last `days` days, grouped by role."""
    return fetch_talentbrew_jobs("https://careers.unitedhealthgroup.com", roles, days)
