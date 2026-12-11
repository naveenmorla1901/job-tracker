"""Etched scraper points at the live Ashby board, not the dead Greenhouse one."""
from app.scrapers import etchedai


def test_etchedai_uses_ashby_board(monkeypatch):
    captured = {}

    def fake_fetch(board, roles, days=7):
        captured["board"] = board
        captured["roles"] = roles
        captured["days"] = days
        return {role: [] for role in roles}

    monkeypatch.setattr(etchedai, "fetch_ashby_jobs", fake_fetch)

    roles = ["Data Scientist", "Data Engineer"]
    result = etchedai.get_etchedai_jobs(roles, days=8)

    assert captured["board"] == "etched"
    assert captured["roles"] == roles
    assert captured["days"] == 8
    assert result == {"Data Scientist": [], "Data Engineer": []}
