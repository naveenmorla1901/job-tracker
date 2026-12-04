"""Ashland scraper uses the shared Workday board helper."""
from app.scrapers import ashland


def test_ashland_uses_shared_workday_board(monkeypatch):
    captured = {}

    def fake_fetch(api_url, base_url, roles, days=7):
        captured["api_url"] = api_url
        captured["base_url"] = base_url
        captured["roles"] = roles
        captured["days"] = days
        return {role: [] for role in roles}

    monkeypatch.setattr(ashland, "fetch_workday_board_jobs", fake_fetch)

    roles = ["Data Scientist", "Data Engineer"]
    result = ashland.get_ashland_jobs(roles, days=8)

    assert captured["api_url"] == ashland.API_URL
    assert captured["base_url"] == ashland.BASE_URL
    assert captured["api_url"].endswith("/AshlandCareers1/jobs")
    assert captured["roles"] == roles
    assert captured["days"] == 8
    assert result == {"Data Scientist": [], "Data Engineer": []}
