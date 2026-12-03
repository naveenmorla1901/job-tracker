"""Agilent scraper uses the shared Workday board helper."""
from app.scrapers import agilent


def test_agilent_uses_shared_workday_board(monkeypatch):
    captured = {}

    def fake_fetch(api_url, base_url, roles, days=7):
        captured["api_url"] = api_url
        captured["base_url"] = base_url
        captured["roles"] = roles
        captured["days"] = days
        return {role: [] for role in roles}

    monkeypatch.setattr(agilent, "fetch_workday_board_jobs", fake_fetch)

    roles = ["Data Scientist", "Data Engineer"]
    result = agilent.get_agilent_jobs(roles, days=8)

    assert captured["api_url"] == agilent.API_URL
    assert captured["base_url"] == agilent.BASE_URL
    assert captured["api_url"].endswith("/Agilent_Careers/jobs")
    assert captured["roles"] == roles
    assert captured["days"] == 8
    assert result == {"Data Scientist": [], "Data Engineer": []}
