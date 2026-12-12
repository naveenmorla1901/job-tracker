"""Clay CSV export -> sheet Outreach Contacts."""
import json

from app import clay_contacts


CSV = """sheet_match_url,company,job_title,Full Name,Person Title,LinkedIn Profile,Work Email
https://boards.greenhouse.io/acme/jobs/2,Acme,ML Engineer,Pat Lee,Technical Recruiter,https://linkedin.com/in/pl,pat@acme.com
https://boards.greenhouse.io/acme/jobs/2,Acme,ML Engineer,Jo Kim,ML Manager,https://linkedin.com/in/jk,
https://boards.greenhouse.io/acme/jobs/2,Acme,ML Engineer,Pat Lee,Technical Recruiter,https://linkedin.com/in/pl,pat@acme.com
https://jobs.lever.co/zeta/9,Zeta,Data Scientist,,,,
not a link,Zeta,Data Scientist,Al Roe,Recruiter,,
"""


def test_columns_found_by_header():
    headers = CSV.splitlines()[0].split(",")
    cols = clay_contacts.find_columns(headers)
    assert cols["url"] == "sheet_match_url"
    assert cols["name"] == "Full Name"
    assert cols["title"] == "Person Title"
    assert cols["linkedin"] == "LinkedIn Profile"
    assert cols["email"] == "Work Email"


def test_overrides_win():
    cols = clay_contacts.find_columns(["Link", "Who"], {"url": "Link", "name": "Who"})
    assert cols["url"] == "Link" and cols["name"] == "Who"


def test_dry_run_groups_by_job_and_writes_nothing(tmp_path, capsys, monkeypatch):
    path = tmp_path / "clay.csv"
    path.write_text(CSV)
    monkeypatch.setattr(clay_contacts, "call_connector",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not write")))
    assert clay_contacts.main(["--csv", str(path), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "Pat Lee | Technical Recruiter | https://linkedin.com/in/pl | pat@acme.com" in out
    assert out.count("Pat Lee") == 1 and "Jo Kim | ML Manager" in out
    assert "zeta/9" not in out and "Al Roe" not in out
    assert "1 jobs, nothing written" in out


def test_writes_with_contacts_action(tmp_path, capsys, monkeypatch):
    path = tmp_path / "clay.csv"
    path.write_text(CSV)
    calls = []

    def fake(action, fields, url, key, session):
        calls.append((action, fields, url, key))
        return {"ok": True, "status": "updated"}

    class Cfg:
        def get(self, k, default=None):
            return {"SHEET_CONNECTOR_URL": "https://script.google.com/x", "SHEET_CONNECTOR_KEY": "k"}.get(k, default)

    monkeypatch.setattr(clay_contacts, "call_connector", fake)
    monkeypatch.setattr(clay_contacts.AlertConfig, "load", staticmethod(lambda: Cfg()))
    assert clay_contacts.main(["--csv", str(path)]) == 0
    assert len(calls) == 1
    action, fields, url, key = calls[0]
    assert action == "contacts" and key == "k"
    assert fields["url"] == "https://boards.greenhouse.io/acme/jobs/2"
    assert fields["contacts"].splitlines()[1].startswith("Jo Kim")
    assert "1 rows updated" in capsys.readouterr().out


def test_missing_url_column_is_reported(tmp_path, capsys):
    path = tmp_path / "x.csv"
    path.write_text("Name,Title\nPat,Recruiter\n")
    assert clay_contacts.main(["--csv", str(path), "--dry-run"]) == 2
    assert "--url-col" in capsys.readouterr().out
