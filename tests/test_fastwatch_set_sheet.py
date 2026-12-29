"""The script Naveen runs to enter the sheet connector's link and key (scripts/fastwatch_set_sheet.py)."""
import importlib.util
import stat
from pathlib import Path

from app import fast_watch

_SPEC = importlib.util.spec_from_file_location(
    "fastwatch_set_sheet", Path(__file__).resolve().parent.parent / "scripts" / "fastwatch_set_sheet.py")
setter = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(setter)

URL = "https://script.google.com/macros/s/abc/exec"


def test_merge_keeps_other_lines_and_sets_each_key_once():
    old = "# mine\nNTFY_TOPIC=t\nSHEET_CONNECTOR_URL=old\nexport SHEET_CONNECTOR_KEY=old\nSHEET_CONNECTOR_URL=dup\n"
    new = setter.merge_settings(old, {"SHEET_CONNECTOR_URL": URL, "SHEET_CONNECTOR_KEY": "k=1",
                                      "FAST_WATCH_OUTREACH_TAB": "false"})
    assert new.splitlines() == ["# mine", "NTFY_TOPIC=t", f"SHEET_CONNECTOR_URL={URL}",
                                "SHEET_CONNECTOR_KEY=k=1", "FAST_WATCH_OUTREACH_TAB=false"]


def test_written_file_is_private_and_reads_back(tmp_path):
    path = tmp_path / "cfg" / "alerts.env"
    path.parent.mkdir()
    path.write_text("NTFY_TOPIC=t\n")
    path.chmod(0o644)
    setter.write_settings(path, {"SHEET_CONNECTOR_URL": URL, "SHEET_CONNECTOR_KEY": "k=1",
                                 "FAST_WATCH_OUTREACH_TAB": "false"})
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    from app.alerts import _read_env_file
    values = _read_env_file(path)
    assert values["SHEET_CONNECTOR_URL"] == URL and values["SHEET_CONNECTOR_KEY"] == "k=1"
    assert values["NTFY_TOPIC"] == "t" and values["FAST_WATCH_OUTREACH_TAB"] == "false"
    assert not [p for p in path.parent.iterdir() if p.name.endswith(".tmp")]


def test_values_that_would_read_back_wrong_are_refused():
    assert setter.problem_with("SHEET_CONNECTOR_URL", URL) == ""
    assert setter.problem_with("SHEET_CONNECTOR_KEY", "abc123") == ""
    assert setter.problem_with("SHEET_CONNECTOR_KEY", "")
    assert setter.problem_with("SHEET_CONNECTOR_KEY", '"abc"')
    assert setter.problem_with("SHEET_CONNECTOR_URL", "http://example.com/x")


def test_connector_errors_never_show_the_link():
    exc = RuntimeError(f"404 Client Error: Not Found for url: {URL}?x=1")
    assert "script.google.com" not in fast_watch.connector_error(exc)
    assert "404 Client Error" in fast_watch.connector_error(exc)
