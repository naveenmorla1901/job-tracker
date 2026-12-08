"""Cribl scraper points at the live Ashby board, not the dead Greenhouse one."""
from app.scrapers import cribl


def test_cribl_uses_ashby_board(monkeypatch):
    captured = {}

    def fake_fetch(board, roles, days=7):
        captured["board"] = board
        captured["roles"] = roles
        captured["days"] = days
        return {role: [] for role in roles}

    monkeypatch.setattr(cribl, "fetch_ashby_jobs", fake_fetch)

    roles = ["Data Scientist", "Data Engineer"]
    result = cribl.get_cribl_jobs(roles, days=8)

    assert captured["board"] == "cribl"
    assert captured["roles"] == roles
    assert captured["days"] == 8
    assert result == {"Data Scientist": [], "Data Engineer": []}
