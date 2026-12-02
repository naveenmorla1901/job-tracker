import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import probe_board  # noqa: E402


def test_probe_board_prints_json(monkeypatch, capsys):
    monkeypatch.setattr(
        probe_board,
        "probe_url",
        lambda url: {"ok": True, "ats": "workday", "detected_url": url},
    )

    assert probe_board.main(["https://example.com/careers"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["ats"] == "workday"


def test_probe_board_returns_one_when_probe_fails(monkeypatch, capsys):
    monkeypatch.setattr(
        probe_board, "probe_url", lambda url: {"ok": False, "error": "blocked"}
    )

    assert probe_board.main(["https://example.com/careers"]) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "blocked"


def test_probe_board_writes_json_out(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(
        probe_board, "probe_url", lambda url: {"ok": True, "ats": "ashby"}
    )
    target = tmp_path / "probe.json"

    assert probe_board.main(["https://example.com", "--json-out", str(target)]) == 0
    assert json.loads(target.read_text(encoding="utf-8"))["ats"] == "ashby"
    capsys.readouterr()
