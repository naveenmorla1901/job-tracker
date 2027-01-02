"""Pre-flight fixes from the Jan 2 review: job ids in the link's query, Glassdoor titles, Amazon's cap."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts", "preflight"))
from preflight import judge, nurl  # noqa: E402

T = dt.date(2027, 1, 2)
LONG = "We build ML systems for customers. " * 20


def test_links_with_job_ids_in_the_query_stay_apart():
    assert nurl("https://www.coreweave.com/careers/job?gh_jid=4001") != nurl("https://www.coreweave.com/careers/job?gh_jid=4002")
    assert nurl("https://x.com/job?gh_jid=4001&utm_source=li#apply") == nurl("https://x.com/job/?gh_jid=4001")
    assert nurl("https://job-boards.greenhouse.io/d/jobs/6?gh_src=a") == nurl("https://job-boards.greenhouse.io/d/jobs/6")
    applied = {nurl("https://www.coreweave.com/careers/job?gh_jid=4001")}
    v, _ = judge({"url": "https://www.coreweave.com/careers/job?gh_jid=4002", "notes": "ML Engineer · CoreWeave · NJ"},
                 LONG, 200, applied, {}, T)
    assert v != "SKIP"
    v, why = judge({"url": "https://www.coreweave.com/careers/job?gh_jid=4001", "notes": "ML Engineer · CoreWeave · NJ"},
                   LONG, 200, applied, {}, T)
    assert v == "SKIP" and "same link" in why


def test_glassdoor_rows_read_the_title_not_the_rating():
    hist = {("verizon", "engineeriiaimlengineering"): ("verizon", dt.date(2026, 12, 20), "APPLIED")}
    v, why = judge({"url": "https://www.glassdoor.com/job-listing/x", "notes": "Verizon 3.6 ★ · Engineer II - AI/ML Engineering · Irving, TX"},
                   LONG, 200, set(), hist, T)
    assert v == "SKIP" and "same company and title" in why


def test_rejected_amazon_applications_do_not_count_as_active():
    hist = {("amazon", f"role{i}"): ("amazon", dt.date(2026, 12, 1), "REJECTED") for i in range(12)}
    v, why = judge({"url": "https://www.amazon.jobs/en/jobs/9/x", "notes": "Applied Scientist · Amazon · WA"}, LONG, 200, set(), hist, T)
    assert "10 active" not in why
    hist = {("amazon", f"role{i}"): ("amazon", dt.date(2026, 12, 1), "APPLIED") for i in range(10)}
    v, why = judge({"url": "https://www.amazon.jobs/en/jobs/9/x", "notes": "Applied Scientist · Amazon · WA"}, LONG, 200, set(), hist, T)
    assert v == "SKIP" and "10 active" in why
