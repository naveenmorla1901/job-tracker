"""Unit tests for the deployed-dashboard status audit helper."""
from scripts import dashboard_audit as audit


def test_load_env_file_ignores_comments_and_quotes(tmp_path):
    path = tmp_path / "dashboard.env"
    path.write_text(
        "# local only\n"
        "JOB_TRACKER_DASHBOARD_URL='http://example.test'\n"
        "JOB_TRACKER_DASHBOARD_EMAIL=me@example.com\n"
        "JOB_TRACKER_DASHBOARD_PASSWORD=\"secret value\"\n",
        encoding="utf-8",
    )

    values = audit.load_env_file(path)

    assert values["JOB_TRACKER_DASHBOARD_URL"] == "http://example.test"
    assert values["JOB_TRACKER_DASHBOARD_EMAIL"] == "me@example.com"
    assert values["JOB_TRACKER_DASHBOARD_PASSWORD"] == "secret value"


def test_classify_error_buckets_common_failures():
    assert audit.classify_error("429 Client Error: Too Many Requests") == "429_rate_limit"
    assert audit.classify_error("worker failed: BrokenProcessPool") == "worker_crash"
    assert audit.classify_error(
        "worker failed: BrokenProcessPool: pool restart limit exceeded"
    ) == "worker_restart_limit"
    assert audit.classify_error("520 Server Error") == "workday_520"
    assert audit.classify_error("ReadTimeout: request timed out") == "timeout"
    assert audit.classify_error("404 Client Error: Not Found") == "endpoint_missing"
    assert audit.classify_error("SSLError: CERTIFICATE_VERIFY_FAILED") == "tls"
    assert audit.classify_error("JSONDecodeError: Expecting value") == "parse"
    assert audit.classify_error("no errors") == "other"


def test_first_error_line_skips_classifier_prefix():
    message = (
        "Returned 0 jobs; 2 error line(s):\n"
        "Error fetching Data Scientist jobs: 429 Client Error: Too Many Requests\n"
        "Error fetching Data Analyst jobs: 429 Client Error: Too Many Requests"
    )

    line = audit.first_error_line(message)

    assert line.startswith("Error fetching Data Scientist jobs")
    assert "429" in line


def test_summarize_counts_statuses_and_clusters():
    scrapers = [
        {"scraper_name": "a", "company": "A", "status": "success", "error_message": None},
        {
            "scraper_name": "b", "company": "B", "status": "partial",
            "error_message": "Error: 429 Too Many Requests",
        },
        {
            "scraper_name": "c", "company": "C", "status": "failure",
            "error_message": "worker failed: BrokenProcessPool",
        },
        {
            "scraper_name": "d", "company": "D", "status": "failure",
            "error_message": "Error: 429 Too Many Requests",
        },
    ]

    summary = audit.summarize(scrapers)

    assert summary["statuses"] == {"success": 1, "partial": 1, "failure": 2}
    assert summary["clusters"] == {"429_rate_limit": 2, "worker_crash": 1}
    assert {item["scraper_name"] for item in summary["problems"]} == {"b", "c", "d"}
