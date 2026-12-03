"""Air Liquide scraper uses the shared Workday board helper."""
from app.scrapers import airliquide


def test_airliquide_uses_shared_workday_board(monkeypatch):
    captured = {}

    def fake_fetch(api_url, base_url, roles, days=7):
        captured["api_url"] = api_url
        captured["base_url"] = base_url
        captured["roles"] = roles
        captured["days"] = days
        return {role: [] for role in roles}

    monkeypatch.setattr(airliquide, "fetch_workday_board_jobs", fake_fetch)

    roles = ["Data Scientist", "Data Engineer"]
    result = airliquide.get_airliquide_jobs(roles, days=8)

    assert captured["api_url"] == airliquide.API_URL
    assert captured["base_url"] == airliquide.BASE_URL
    assert captured["api_url"].endswith("/AirLiquideExternalCareer/jobs")
    assert captured["roles"] == roles
    assert captured["days"] == 8
    assert result == {"Data Scientist": [], "Data Engineer": []}
