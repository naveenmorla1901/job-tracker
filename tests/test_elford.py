"""Elford scraper points at the live Workable account, not the dead Greenhouse board."""
from app.scrapers import elford


def test_elford_uses_workable_account(monkeypatch):
    captured = {}

    def fake_fetch(account, roles, days=7):
        captured["account"] = account
        captured["roles"] = roles
        captured["days"] = days
        return {role: [] for role in roles}

    monkeypatch.setattr(elford, "fetch_workable_jobs", fake_fetch)

    roles = ["Data Scientist", "Data Engineer"]
    result = elford.get_elford_jobs(roles, days=8)

    assert captured["account"] == "elford-inc"
    assert captured["roles"] == roles
    assert captured["days"] == 8
    assert result == {"Data Scientist": [], "Data Engineer": []}
