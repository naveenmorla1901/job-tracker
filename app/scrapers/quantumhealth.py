"""Quantum Health jobs from its Jobvite board."""
from app.scrapers.ats_boards import fetch_jobvite_jobs


def get_quantumhealth_jobs(roles, days=7):
    """Return Quantum Health jobs posted in the last `days` days."""
    return fetch_jobvite_jobs("quantum-health", roles, days)
