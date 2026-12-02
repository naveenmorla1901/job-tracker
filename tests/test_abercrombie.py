"""Abercrombie scraper uses the shared Workday board helper."""
from app.scrapers import abercrombie


def test_abercrombie_uses_shared_workday_board(monkeypatch):
    captured = {}

    def fake_fetch(api_url, base_url, roles, days=7):
        captured["api_url"] = api_url
        captured["base_url"] = base_url
        captured["roles"] = roles
        captured["days"] = days
        return {role: [] for role in roles}

    monkeypatch.setattr(abercrombie, "fetch_workday_board_jobs", fake_fetch)

    roles = ["Data Scientist", "Data Engineer"]
    result = abercrombie.get_abercrombie_jobs(roles, days=8)

    assert captured["api_url"] == abercrombie.API_URL
    assert captured["base_url"] == abercrombie.BASE_URL
    assert "wd108" in captured["api_url"]
    assert captured["api_url"].endswith("/anf/jobs")
    assert captured["roles"] == roles
    assert captured["days"] == 8
    assert result == {"Data Scientist": [], "Data Engineer": []}
