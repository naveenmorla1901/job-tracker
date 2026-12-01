"""Unit tests for the Job Portal sheet reader."""
from scripts import job_portal_sheet as sheet


def test_workday_parts_parses_full_board_url():
    parts = sheet._workday_parts(
        "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Atlanta/Data-Scientist_R-1"
    )

    assert parts["tenant"] == "acme"
    assert parts["host"] == "wd5"
    assert parts["site"] == "External"
    assert parts["api_url"] == (
        "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs"
    )
    assert parts["base_url"] == "https://acme.wd5.myworkdayjobs.com/en-US/External"


def test_workday_parts_keeps_bare_host_without_site():
    parts = sheet._workday_parts("https://acme.wd5.myworkdayjobs.com")

    assert parts["tenant"] == "acme"
    assert parts["host"] == "wd5"
    assert parts["site"] is None
    assert parts["api_url"] is None


def test_ats_detects_bare_workday_host():
    assert sheet._ats("https://acme.wd5.myworkdayjobs.com") == ("workday", "acme")


def test_ats_uses_employer_slug_not_generic_path_segment():
    assert sheet._ats("https://acme.bamboohr.com/careers") == ("bamboohr", "acme")
    assert sheet._ats("https://acme.breezy.hr/") == ("breezy", "acme")
    assert sheet._ats("https://apply.workable.com/acme/") == ("workable", "acme")
    assert sheet._ats("https://careers.smartrecruiters.com/Acme") == (
        "smartrecruiters", "acme"
    )
    assert sheet._ats(
        "https://acme.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1/jobs"
    ) == ("oracle_hcm", "cx_1")
    assert sheet._ats(
        "https://recruiting.ultipro.com/ACME100/JobBoard/abc"
    ) == ("ultipro", "acme100")
    assert sheet._ats(
        "https://jobs.dayforcehcm.com/en-US/acme/CANDIDATEPORTAL"
    ) == ("dayforce", "acme")
    assert sheet._ats(
        "https://www1.jobdiva.com/portal/?a=token123&compid=456"
    ) == ("jobdiva", None)


def test_parse_rows_keeps_sheet_row_numbers_and_columns():
    text = (
        "Carrier Page,link offical,LinkedIn Jobs,date_updated,Filter,scrape\n"
        "Acme,https://acme.wd5.myworkdayjobs.com/External,"
        "https://linkedin.com/company/acme/jobs/,11/3/2026,All,TRUE\n"
        "Beta,https://boards.greenhouse.io/beta,,11/4/2026,,FALSE\n"
    )

    rows = sheet.parse_rows(text)

    assert [row["row_number"] for row in rows] == [2, 3]
    assert rows[0]["company"] == "Acme"
    assert rows[0]["scrape"] == "TRUE"
    assert rows[0]["workday"]["site"] == "External"
    assert rows[1]["ats"] == "greenhouse"
    assert rows[1]["suggested_slug"] == "beta"


def test_matches_scrape_is_case_insensitive():
    portal = {"scrape": "true"}
    assert sheet._matches_scrape(portal, "true")
    assert not sheet._matches_scrape(portal, "false")
    assert sheet._matches_scrape(portal, "all")


def test_probe_resolves_bare_workday_site(monkeypatch):
    monkeypatch.setattr(
        sheet,
        "_discover_workday_site",
        lambda tenant, host, company="": {
            "site": "External",
            "host": "wd5",
            "source": "robots.txt",
        },
    )

    class _Response:
        status_code = 200
        url = "https://acme.wd5.myworkdayjobs.com/en-US/External"

    monkeypatch.setattr(sheet.requests, "get", lambda *args, **kwargs: _Response())

    result = sheet._probe("https://acme.wd5.myworkdayjobs.com")

    assert result["ok"]
    assert result["ats"] == "workday"
    assert result["workday"]["site"] == "External"
    assert result["workday"]["api_url"] == (
        "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs"
    )
    assert result["site_source"] == "robots.txt"


def test_verified_rows_emit_sheet_update_csv(tmp_path, monkeypatch):
    text = (
        "Carrier Page,link offical,LinkedIn Jobs,date_updated,Filter,scrape\n"
        "Acme,https://acme.wd5.myworkdayjobs.com/External,,11/3/2026,All,TRUE\n"
        "Beta,https://beta.wd1.myworkdayjobs.com/External,,11/4/2026,All,TRUE\n"
    )
    monkeypatch.setattr(sheet, "fetch_csv", lambda url=sheet.CSV_URL: text)
    updates = tmp_path / "updates.csv"

    exit_code = sheet.main(
        [
            "--scrape",
            "true",
            "--verified",
            "Acme",
            "--date",
            "2026-12-01",
            "--updates-out",
            str(updates),
            "--summary",
        ]
    )

    assert exit_code == 0
    assert "row_number,company,date_updated" in updates.read_text(encoding="utf-8")
    assert "2,Acme,2026-12-01" in updates.read_text(encoding="utf-8")
    assert "Beta" not in updates.read_text(encoding="utf-8")


def test_annotate_coverage_marks_covered_missing_and_probe():
    portals = [
        {
            "row_number": 2, "company": "Acme", "scrape": "TRUE", "ats": "workday",
            "suggested_slug": "acme", "careers_url": "https://acme.wd5.myworkdayjobs.com/External",
            "workday": {"tenant": "acme", "host": "wd5", "site": "External"},
        },
        {
            "row_number": 3, "company": "Beta", "scrape": "FALSE", "ats": "greenhouse",
            "suggested_slug": "beta", "careers_url": "https://boards.greenhouse.io/beta",
        },
        {
            "row_number": 4, "company": "Gamma", "scrape": "FALSE", "ats": "unknown",
            "suggested_slug": "gamma", "careers_url": "https://gamma.example/careers",
        },
    ]

    sheet.annotate_coverage(portals, {"acme": "Acme"}, {"acme"})

    assert portals[0]["coverage"] == "covered"
    assert portals[0]["action"] == "verify"
    assert portals[0]["priority"] == "done"
    assert portals[1]["coverage"] == "missing"
    assert portals[1]["action"] == "build"
    assert portals[1]["priority"] == "P1"
    assert portals[2]["coverage"] == "needs-probe"
    assert portals[2]["action"] == "probe"
    assert portals[2]["priority"] == "P2"


def test_annotate_coverage_falls_back_to_display_name():
    portals = [{
        "row_number": 170, "company": "Snap Inc", "scrape": "FALSE", "ats": "unknown",
        "suggested_slug": "snapinc", "careers_url": "https://careers.snap.com",
    }]

    sheet.annotate_coverage(portals, {"snapchat": "Snap Inc"}, {"snapchat"})

    assert portals[0]["effective_slug"] == "snapchat"
    assert portals[0]["match_source"] == "display"
    assert portals[0]["coverage"] == "covered"
    assert portals[0]["action"] == "verify"


def test_annotate_coverage_marks_duplicate_board():
    portals = [
        {
            "row_number": 10, "company": "Acme", "scrape": "TRUE", "ats": "workday",
            "suggested_slug": "acme", "careers_url": "https://acme.wd5.myworkdayjobs.com/External",
            "workday": {"tenant": "acme", "host": "wd5", "site": "External"},
        },
        {
            "row_number": 11, "company": "Acme Subsidiary", "scrape": "FALSE", "ats": "workday",
            "suggested_slug": "acmesub", "careers_url": "https://acme.wd5.myworkdayjobs.com/External",
            "workday": {"tenant": "acme", "host": "wd5", "site": "External"},
        },
    ]

    sheet.annotate_coverage(portals, {"acme": "Acme"}, {"acme"})

    assert portals[1]["duplicate_of"] == 10
    assert portals[1]["canonical_company"] == "Acme"
    assert portals[1]["coverage"] == "duplicate-board"
    assert portals[1]["action"] == "map-duplicate"


def test_probe_cache_reuses_results_and_respects_limit(tmp_path, monkeypatch):
    text = (
        "Carrier Page,link offical,LinkedIn Jobs,date_updated,Filter,scrape\n"
        "Acme,https://acme.wd5.myworkdayjobs.com/External,,11/3/2026,All,TRUE\n"
        "Beta,https://beta.wd1.myworkdayjobs.com/External,,11/4/2026,All,TRUE\n"
        "Gamma,https://gamma.wd3.myworkdayjobs.com/External,,11/5/2026,All,TRUE\n"
    )
    monkeypatch.setattr(sheet, "fetch_csv", lambda url=sheet.CSV_URL: text)
    cache = tmp_path / "probe_cache.json"
    cache.write_text(
        '{"https://acme.wd5.myworkdayjobs.com/External": '
        '{"ok": true, "ats": "workday", "workday": '
        '{"tenant": "acme", "host": "wd5", "site": "External"}}}',
        encoding="utf-8",
    )
    calls = []

    def fake_probe(url):
        calls.append(url)
        return {
            "ok": True, "ats": "workday",
            "workday": {"tenant": "beta", "host": "wd1", "site": "External"},
        }

    monkeypatch.setattr(sheet, "_probe", fake_probe)
    out = tmp_path / "portals.json"

    exit_code = sheet.main([
        "--scrape", "all", "--probe", "--probe-cache", str(cache),
        "--probe-limit", "1", "--json-out", str(out), "--summary",
    ])

    assert exit_code == 0
    assert calls == ["https://beta.wd1.myworkdayjobs.com/External"]
    payload = __import__("json").loads(out.read_text(encoding="utf-8"))
    assert payload["portals"][0]["ats"] == "workday"
    assert payload["portals"][1]["ats"] == "workday"
    assert payload["portals"][2]["probe"]["error"] == "probe limit reached"


def test_summary_payload_has_expected_metadata(monkeypatch):
    text = (
        "Carrier Page,link offical,LinkedIn Jobs,date_updated,Filter,scrape\n"
        "Acme,https://acme.wd5.myworkdayjobs.com/External,,11/3/2026,All,TRUE\n"
    )
    monkeypatch.setattr(sheet, "fetch_csv", lambda url=sheet.CSV_URL: text)
    payload = {}

    def fake_write(path, data):
        payload.update(data)

    monkeypatch.setattr(sheet, "_write_json", fake_write)

    exit_code = sheet.main(
        ["--scrape", "true", "--json-out", "ignored.json", "--summary"]
    )

    assert exit_code == 0
    assert payload["sheet_id"] == sheet.SHEET_ID
    assert payload["gid"] == sheet.GID
    assert payload["selected_rows"] == 1
    assert payload["total_rows"] == 1
