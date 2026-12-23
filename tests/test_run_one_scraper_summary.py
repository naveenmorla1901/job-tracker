"""scripts/run_one_scraper.py --json summary used by the Workday lane."""
import importlib.util
import os

import pytest

pytest.importorskip("apscheduler")
pytest.importorskip("sqlalchemy")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("run_one", os.path.join(ROOT, "scripts", "run_one_scraper.py"))
run_one = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_one)


def test_summary_flags_refusals():
    refused = {"error_lines": ["Error fetching AI Engineer jobs: 429 Client Error: Too Many Requests"]}
    clean = {"error_lines": [], "crash": None}
    assert run_one.summarize("aep", ["AI Engineer"], refused, 0, "partial")["rate_limited"] is True
    s = run_one.summarize("aep", ["AI Engineer"], clean, 3, "success")
    assert s == {"scraper": "aep", "roles": ["AI Engineer"], "status": "success", "jobs": 3,
                 "errors": 0, "rate_limited": False, "crash": None}
