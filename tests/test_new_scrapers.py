"""Unit tests for the ATS wrappers added for the last Workday-list companies."""
import json
from datetime import datetime, timedelta, timezone

from bs4 import BeautifulSoup

from app.job_window import filter_jobs_to_window
from app.scrapers import ats_boards, nxp, sedgwick, snapchat, toyota, xpanse


class _FakeResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


def test_search_phrase_only_strips_trailing_skills():
    assert ats_boards._search_phrase("Data Scientist python SQL") == "Data Scientist"
    assert ats_boards._search_phrase("Data Analyst visualization") == "Data Analyst"
    assert ats_boards._search_phrase("SQL Developer") == "SQL Developer"


def test_role_matcher_keeps_sql_and_stems_engineer():
    sql = ats_boards._role_matcher("SQL Developer")
    assert sql("Senior SQL Developer")
    assert not sql("Salesforce Developer")

    engineer = ats_boards._role_matcher("Data Engineer")
    assert engineer("Senior Engineer - Data Engineering")
    assert not engineer("Skilled Maintenance Team Member")


def test_role_matcher_adds_synonyms_without_business_titles():
    assert ats_boards._role_matcher("Data Engineer")("Analytics Engineer")
    assert ats_boards._role_matcher("Data Science")(
        "Principal Decision Scientist, Client Analytics"
    )
    assert ats_boards._role_matcher("AI Engineer")("Machine Learning Engineer")
    assert not ats_boards._role_matcher("AI Engineer")("AI Product Manager")
    assert not ats_boards._role_matcher("Data Engineer")("Data Platform Product Manager")
    assert not ats_boards._role_matcher("Data Science")(
        "Principal Product Manager, Applied AI & Data Science"
    )


def test_job_window_includes_date_only_boundary_and_keeps_unknown_dates():
    now = datetime(2026, 11, 11, 15, 0, tzinfo=timezone.utc)
    jobs = {
        "role": [
            {"job_title": "boundary", "date_posted": "2026-11-04"},
            {"job_title": "old", "date_posted": "2026-11-03"},
            {"job_title": "missing", "date_posted": None},
            {"job_title": "unknown", "date_posted": "N/A"},
        ]
    }

    result = filter_jobs_to_window(jobs, 7, now=now)

    assert [job["job_title"] for job in result["role"]] == [
        "boundary", "missing", "unknown",
    ]


def test_successfactors_filters_titles_and_dates(monkeypatch):
    now = datetime.now(timezone.utc)
    candidates = [
        {
            "job_title": "Data Scientist",
            "job_id": "1",
            "location": "Remote",
            "job_url": "https://example.com/job/1",
        },
        {
            "job_title": "Accountant",
            "job_id": "2",
            "location": "Remote",
            "job_url": "https://example.com/job/2",
        },
    ]
    monkeypatch.setattr(
        ats_boards, "_successfactors_search", lambda search_url, role: candidates
    )
    monkeypatch.setattr(
        ats_boards,
        "_successfactors_detail",
        lambda url: {
            "posted": now if url.endswith("/1") else now - timedelta(days=30),
            "description": "Test description",
        },
    )

    result = ats_boards.fetch_successfactors_jobs(
        "https://example.com/search/", ["Data Scientist python SQL"], days=7
    )

    jobs = result["Data Scientist python SQL"]
    assert len(jobs) == 1
    assert jobs[0]["job_title"] == "Data Scientist"
    assert jobs[0]["date_posted"] == now.strftime("%Y-%m-%d")


def test_successfactors_falls_back_to_rss_on_new_search_page(monkeypatch):
    """Sites on SAP's JS-rendered search page have no results table; use RSS."""
    from email.utils import format_datetime

    now = datetime.now(timezone.utc)
    rss = f"""<?xml version="1.0" encoding="UTF-8" ?><rss version="2.0"><channel>
    <item><title><![CDATA[Data Scientist (Piscataway, NJ, US)]]></title>
      <description><![CDATA[<p>Build models.</p>]]></description>
      <pubDate>{format_datetime(now)}</pubDate>
      <link>https://jobs.example.com/job/Piscataway-Data-Scientist/1427167500/?utm_source=J2WRSS</link></item>
    <item><title><![CDATA[Accountant (Remote)]]></title>
      <pubDate>{format_datetime(now)}</pubDate>
      <link>https://jobs.example.com/job/Accountant/1427167501/</link></item>
    <item><title>No jobs currently available</title><link>https://jobs.example.com</link></item>
    </channel></rss>"""

    class _Page:
        def __init__(self, text):
            self.text = text
            self.content = text.encode("utf-8")

        def raise_for_status(self):
            return None

    urls = []

    def fake_get(url, params=None, **kwargs):
        urls.append(url)
        if "/services/rss/job/" in url:
            return _Page(rss)
        return _Page("<html><body><div id='app'></div></body></html>")

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)
    monkeypatch.setattr(
        ats_boards, "_successfactors_detail",
        lambda url: (_ for _ in ()).throw(AssertionError("detail page not needed")),
    )

    result = ats_boards.fetch_successfactors_jobs(
        "https://jobs.example.com/search/?q=", ["Data Scientist python SQL"], days=7
    )

    jobs = result["Data Scientist python SQL"]
    assert [job["job_title"] for job in jobs] == ["Data Scientist"]
    assert jobs[0]["job_id"] == "1427167500"
    assert jobs[0]["location"] == "Piscataway, NJ, US"
    assert jobs[0]["job_url"] == "https://jobs.example.com/job/Piscataway-Data-Scientist/1427167500/"
    assert jobs[0]["description"] == "Build models."
    assert jobs[0]["date_posted"] == now.strftime("%Y-%m-%d")
    assert "https://jobs.example.com/services/rss/job/" in urls


def test_role_matcher_accepts_member_of_technical_staff():
    matcher = ats_boards._role_matcher("AI Engineer python SQL")
    assert matcher("Member of Technical Staff, AI")
    assert not matcher("Member of Technical Staff, Frontend")
    assert not matcher("AI Product Manager")


def test_talentbrew_filters_titles_and_dates(monkeypatch):
    now = datetime.now(timezone.utc)
    recent = (now - timedelta(days=1)).strftime("%m/%d/%Y")
    old = (now - timedelta(days=30)).strftime("%m/%d/%Y")
    html = f"""
    <ul>
      <li class="search-results-list__list-item">
        <a class="sr-job-link" data-job-id="111" href="/job/remote/data-engineer/44408/111">
          <h2>Data Engineer</h2>
          <span class="job-location">Remote</span>
          <span class="job-date-posted">Posted: {recent}</span>
        </a>
      </li>
      <li class="search-results-list__list-item">
        <a class="sr-job-link" data-job-id="222" href="/job/remote/accountant/44408/222">
          <h2>Accountant</h2>
          <span class="job-location">Remote</span>
          <span class="job-date-posted">Posted: {old}</span>
        </a>
      </li>
    </ul>
    """
    soup = BeautifulSoup(html, "html.parser")
    monkeypatch.setattr(
        ats_boards,
        "_talentbrew_page",
        lambda base_url, role, page, search_type="1": soup,
    )
    monkeypatch.setattr(
        ats_boards,
        "_talentbrew_detail",
        lambda url: {"description": "Test description", "employmentType": "Full time"},
    )

    result = ats_boards.fetch_talentbrew_jobs(
        "https://example.com", ["Data Engineer"], days=7
    )

    jobs = result["Data Engineer"]
    assert len(jobs) == 1
    assert jobs[0]["job_title"] == "Data Engineer"
    assert jobs[0]["job_url"] == "https://example.com/job/remote/data-engineer/44408/111"


def test_lever_fetcher_maps_fields(monkeypatch):
    created_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
    payload = [
        {
            "id": "lever-1",
            "text": "Senior Data Scientist",
            "categories": {
                "commitment": "Full-time",
                "location": "Remote",
                "allLocations": ["Remote", "Columbus, OH"],
            },
            "createdAt": created_ms,
            "hostedUrl": "https://jobs.lever.co/acme/lever-1",
            "descriptionPlain": "Python SQL LLM",
        },
        {
            "id": "lever-2",
            "text": "Accountant",
            "categories": {"location": "New York, NY"},
            "createdAt": created_ms,
            "hostedUrl": "https://jobs.lever.co/acme/lever-2",
            "descriptionPlain": "Excel",
        },
    ]
    monkeypatch.setattr(
        ats_boards.requests, "get", lambda *args, **kwargs: _FakeResponse(payload)
    )

    result = ats_boards.fetch_lever_jobs(
        "acme", ["Data Scientist python SQL"], days=7
    )

    jobs = result["Data Scientist python SQL"]
    assert [job["job_id"] for job in jobs] == ["lever-1"]
    assert jobs[0]["location"] == "Remote"
    assert jobs[0]["job_url"] == "https://jobs.lever.co/acme/lever-1"
    assert jobs[0]["employment_type"] == "Full-time"
    assert jobs[0]["description"] == "Python SQL LLM"
    assert "_posted" not in jobs[0]


def test_smartrecruiters_fetches_details_only_for_matching_titles(monkeypatch):
    released = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    list_payload = {
        "totalFound": 2,
        "content": [
            {
                "id": "sr-1",
                "name": "Data Scientist",
                "releasedDate": released,
                "location": {"fullLocation": "Columbus, OH, United States"},
                "typeOfEmployment": {"label": "Full-time"},
            },
            {
                "id": "sr-2",
                "name": "Accountant",
                "releasedDate": released,
                "location": {"fullLocation": "New York, NY, United States"},
                "typeOfEmployment": {"label": "Full-time"},
            },
        ],
    }
    detail_payload = {
        "jobAd": {
            "sections": {
                "companyDescription": {"text": "We build things."},
                "jobDescription": {"text": "Python SQL LLM RAG."},
            }
        }
    }
    detail_calls = []

    def fake_get(url, *args, **kwargs):
        if url.endswith("/postings/sr-1"):
            detail_calls.append(url)
            return _FakeResponse(detail_payload)
        if url.endswith("/postings/sr-2"):
            detail_calls.append(url)
            return _FakeResponse({"jobAd": {"sections": {}}})
        return _FakeResponse(list_payload)

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    result = ats_boards.fetch_smartrecruiters_jobs(
        "Acme", ["Data Scientist python SQL"], days=7
    )

    jobs = result["Data Scientist python SQL"]
    assert [job["job_id"] for job in jobs] == ["sr-1"]
    assert jobs[0]["location"] == "Columbus, OH, United States"
    assert jobs[0]["job_url"] == "https://jobs.smartrecruiters.com/Acme/sr-1"
    assert "Python SQL LLM RAG" in jobs[0]["description"]
    assert detail_calls == [
        "https://api.smartrecruiters.com/v1/companies/Acme/postings/sr-1"
    ]


class _FakeHtmlResponse:
    def __init__(self, text):
        self.text = text

    def raise_for_status(self):
        return None


def test_oracle_hcm_fetcher_maps_requisition_and_detail(monkeypatch):
    posted = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    page_payload = {
        "items": [
            {
                "TotalJobsCount": 1,
                "requisitionList": [
                    {
                        "Id": "210808145",
                        "Title": "Senior Data Scientist",
                        "PostedDate": posted,
                        "PrimaryLocation": "Columbus, OH, United States",
                        "secondaryLocations": [
                            {"Name": "Brooklyn, NY, United States"}
                        ],
                    }
                ],
            }
        ]
    }
    detail_payload = {
        "items": [
            {
                "Title": "Senior Data Scientist",
                "JobSchedule": "Full time",
                "ExternalPostedStartDate": f"{posted}T14:40:39+00:00",
                "ExternalDescriptionStr": "<p>Python SQL LLM RAG</p>",
                "ExternalQualificationsStr": "<p>5+ years</p>",
            }
        ]
    }

    def fake_get(url, *args, **kwargs):
        if "recruitingCEJobRequisitionDetails" in url:
            return _FakeResponse(detail_payload)
        return _FakeResponse(page_payload)

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    result = ats_boards.fetch_oracle_hcm_jobs(
        "acme.oraclecloud.com", "CX_1", ["Data Scientist python SQL"], days=7
    )

    jobs = result["Data Scientist python SQL"]
    assert [job["job_id"] for job in jobs] == ["210808145"]
    assert jobs[0]["location"] == (
        "Columbus, OH, United States, Brooklyn, NY, United States"
    )
    assert jobs[0]["job_url"] == (
        "https://acme.oraclecloud.com/hcmUI/CandidateExperience/en/sites/"
        "CX_1/job/210808145"
    )
    assert jobs[0]["employment_type"] == "Full time"
    assert "Python SQL LLM RAG" in jobs[0]["description"]
    assert "5+ years" in jobs[0]["description"]


def test_taleo_fetcher_reads_list_and_jsonld_detail(monkeypatch):
    posted = datetime.now(timezone.utc).isoformat()
    search_html = """
    <div class="oracletaleocwsv2-accordion-block">
      <div class="oracletaleocwsv2-accordion-head-info">
        <h4 class="oracletaleocwsv2-head-title">
          <a href="https://acme.taleo.net/careers/v2/viewRequisition?rid=42"
             class="viewJobLink">Data Scientist</a>
        </h4>
        <div>US</div><div>Columbus</div><div>42</div>
      </div>
    </div>
    """
    detail_html = (
        '<script type="application/ld+json">'
        '{"@type":"JobPosting","title":"Data Scientist",'
        f'"datePosted":"{posted}","employmentType":"Full-time",'
        '"description":"<p>Python SQL LLM</p>"}'
        "</script>"
    )

    def fake_get(url, *args, **kwargs):
        if "viewRequisition" in url:
            return _FakeHtmlResponse(detail_html)
        return _FakeHtmlResponse(search_html)

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    result = ats_boards.fetch_taleo_jobs(
        "https://acme.taleo.net/careers/v2/searchResults?org=ACME&cws=1",
        ["Data Scientist python SQL"],
        days=7,
    )

    jobs = result["Data Scientist python SQL"]
    assert [job["job_id"] for job in jobs] == ["42"]
    assert jobs[0]["location"] == "Columbus"
    assert jobs[0]["employment_type"] == "Full-time"
    assert jobs[0]["description"] == "Python SQL LLM"


def test_breezy_fetcher_fetches_detail_only_for_matches(monkeypatch):
    published = datetime.now(timezone.utc).isoformat()
    list_payload = [
        {
            "id": "b1",
            "name": "Data Scientist",
            "url": "https://acme.breezy.hr/p/b1",
            "published_date": published,
            "type": {"name": "Full-Time"},
            "location": {"name": "Remote"},
        },
        {
            "id": "b2",
            "name": "Accountant",
            "url": "https://acme.breezy.hr/p/b2",
            "published_date": published,
            "type": {"name": "Full-Time"},
            "location": {"name": "New York, NY"},
        },
    ]
    detail_html = (
        '<script type="application/ld+json">'
        '{"@type":"JobPosting","description":"<p>Python SQL LLM</p>",'
        '"employmentType":"Full-Time"}'
        "</script>"
    )
    detail_calls = []

    def fake_get(url, *args, **kwargs):
        if url.endswith("/p/b1"):
            detail_calls.append(url)
            return _FakeHtmlResponse(detail_html)
        return _FakeResponse(list_payload)

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    result = ats_boards.fetch_breezy_jobs(
        "acme", ["Data Scientist python SQL"], days=7
    )

    jobs = result["Data Scientist python SQL"]
    assert [job["job_id"] for job in jobs] == ["b1"]
    assert jobs[0]["description"] == "Python SQL LLM"
    assert detail_calls == ["https://acme.breezy.hr/p/b1"]


def test_bamboohr_fetcher_maps_active_openings(monkeypatch):
    list_payload = {
        "result": [
            {
                "id": "121",
                "jobOpeningName": "Computer Vision Scientist",
                "employmentStatusLabel": "Full-Time",
                "location": {"city": "San Diego", "state": "California"},
            }
        ]
    }
    detail_html = (
        '<meta property="og:description" '
        'content="Python PyTorch computer vision" />'
    )

    def fake_get(url, *args, **kwargs):
        if url.endswith("/careers/121"):
            return _FakeHtmlResponse(detail_html)
        return _FakeResponse(list_payload)

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    result = ats_boards.fetch_bamboohr_jobs("acme", ["Computer Vision"], days=7)

    jobs = result["Computer Vision"]
    assert [job["job_id"] for job in jobs] == ["121"]
    assert jobs[0]["location"] == "San Diego, California"
    assert jobs[0]["description"] == "Python PyTorch computer vision"


def test_workable_fetcher_filters_by_role_and_date(monkeypatch):
    published = datetime.now(timezone.utc).date().isoformat()
    old = (datetime.now(timezone.utc) - timedelta(days=30)).date().isoformat()
    payload = {
        "name": "Acme",
        "jobs": [
            {
                "title": "Data Scientist",
                "shortcode": "ABC123",
                "employment_type": "Full-time",
                "telecommuting": False,
                "url": "https://apply.workable.com/j/ABC123",
                "published_on": published,
                "city": "Columbus",
                "state": "OH",
                "country": "United States",
            },
            {
                "title": "Accountant",
                "shortcode": "ACC1",
                "employment_type": "Full-time",
                "url": "https://apply.workable.com/j/ACC1",
                "published_on": published,
                "city": "Columbus",
                "state": "OH",
                "country": "United States",
            },
            {
                "title": "Data Scientist",
                "shortcode": "OLD1",
                "employment_type": "Full-time",
                "url": "https://apply.workable.com/j/OLD1",
                "published_on": old,
                "city": "Columbus",
                "state": "OH",
                "country": "United States",
            },
        ],
    }

    monkeypatch.setattr(ats_boards.requests, "get", lambda *a, **k: _FakeResponse(payload))

    result = ats_boards.fetch_workable_jobs("acme", ["Data Scientist"], days=7)
    jobs = result["Data Scientist"]
    assert [job["job_id"] for job in jobs] == ["ABC123"]
    assert jobs[0]["location"] == "Columbus, OH, United States"


def test_greenhouse_fetcher_fetches_descriptions_only_for_matches(monkeypatch):
    published = datetime.now(timezone.utc).isoformat()
    old = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    list_payload = {
        "jobs": [
            {
                "id": 1,
                "title": "Data Scientist",
                "location": {"name": "Columbus, OH"},
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/1",
                "first_published": published,
            },
            {
                "id": 2,
                "title": "Accountant",
                "location": {"name": "New York, NY"},
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/2",
                "first_published": published,
            },
            {
                "id": 3,
                "title": "Data Scientist",
                "location": {"name": "Columbus, OH"},
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/3",
                "first_published": old,
            },
        ]
    }
    detail_calls = []

    def fake_get(url, *args, **kwargs):
        if url.endswith("/jobs/1"):
            detail_calls.append(url)
            return _FakeResponse({"content": "<p>Python SQL LLM</p>"})
        return _FakeResponse(list_payload)

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    result = ats_boards.fetch_greenhouse_jobs(
        "acme", ["Data Scientist python SQL"], days=7
    )

    jobs = result["Data Scientist python SQL"]
    assert [job["job_id"] for job in jobs] == ["1"]
    assert jobs[0]["description"] == "Python SQL LLM"
    assert detail_calls == [
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs/1"
    ]


def test_greenhouse_program_filter_keeps_only_the_merged_company(monkeypatch):
    """xAI now hires under SpaceXSI on SpaceX's board; Starlink jobs must not leak."""
    published = datetime.now(timezone.utc).isoformat()
    list_payload = {
        "jobs": [
            {
                "id": 11,
                "title": "Data Scientist",
                "location": {"name": "Palo Alto, CA"},
                "absolute_url": "https://boards.greenhouse.io/spacex/jobs/11",
                "first_published": published,
                "metadata": [
                    {"name": "Program", "value": ["SpaceXSI"], "value_type": "multi_select"}
                ],
            },
            {
                "id": 12,
                "title": "Data Scientist",
                "location": {"name": "Redmond, WA"},
                "absolute_url": "https://boards.greenhouse.io/spacex/jobs/12",
                "first_published": published,
                "metadata": [
                    {"name": "Program", "value": ["Starlink"], "value_type": "multi_select"}
                ],
            },
        ]
    }
    requested = []

    def fake_get(url, *args, **kwargs):
        requested.append(url)
        if url.endswith("/jobs/11"):
            return _FakeResponse({"content": "<p>Python SQL LLM</p>"})
        return _FakeResponse(list_payload)

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    from app.scrapers import x as x_scraper

    result = x_scraper.get_x_jobs(["Data Scientist"], days=7)

    assert requested[0] == "https://boards-api.greenhouse.io/v1/boards/spacex/jobs"
    jobs = result["Data Scientist"]
    assert [job["job_id"] for job in jobs] == ["11"]
    assert jobs[0]["description"] == "Python SQL LLM"


def test_spacex_scraper_leaves_out_the_merged_xai_program(monkeypatch):
    """SpaceX's board carries the SpaceXSI (xAI) program; it belongs to the x scraper."""
    published = datetime.now(timezone.utc).isoformat()
    list_payload = {
        "jobs": [
            {
                "id": 21,
                "title": "Data Scientist",
                "location": {"name": "Hawthorne, CA"},
                "absolute_url": "https://boards.greenhouse.io/spacex/jobs/21",
                "first_published": published,
                "metadata": [
                    {"name": "Program", "value": ["Starlink"], "value_type": "multi_select"}
                ],
            },
            {
                "id": 22,
                "title": "Data Scientist",
                "location": {"name": "Palo Alto, CA"},
                "absolute_url": "https://boards.greenhouse.io/spacex/jobs/22",
                "first_published": published,
                "metadata": [
                    {"name": "Program", "value": ["SpaceXSI"], "value_type": "multi_select"}
                ],
            },
            {
                "id": 23,
                "title": "Data Scientist",
                "location": {"name": "Hawthorne, CA"},
                "absolute_url": "https://boards.greenhouse.io/spacex/jobs/23",
                "first_published": published,
            },
        ]
    }

    def fake_get(url, *args, **kwargs):
        if url.endswith("/jobs/21") or url.endswith("/jobs/23"):
            return _FakeResponse({"content": "<p>Python SQL LLM</p>"})
        return _FakeResponse(list_payload)

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    from app.scrapers import spacex as spacex_scraper

    result = spacex_scraper.get_spacex_jobs(["Data Scientist"], days=7)

    assert [job["job_id"] for job in result["Data Scientist"]] == ["21", "23"]


def test_workday_board_fetcher_skips_old_and_fetches_details(monkeypatch):
    recent = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    postings = [
        {
            "title": "Data Scientist",
            "externalPath": "/job/Columbus/Data-Scientist_R1",
            "locationsText": "Columbus, OH",
            "postedOn": "Posted Today",
        },
        {
            "title": "Old Data Scientist",
            "externalPath": "/job/Columbus/Old_R2",
            "locationsText": "Columbus, OH",
            "postedOn": "Posted 30+ Days Ago",
        },
    ]
    detail_html = (
        '<script type="application/ld+json">'
        f'{{"datePosted":"{recent}","employmentType":"FULL_TIME",'
        '"description":"<p>Python SQL LLM</p>"}'
        "</script>"
    )
    detail_calls = []

    def fake_post(url, *args, **kwargs):
        return _FakeResponse({"jobPostings": postings})

    def fake_get(url, *args, **kwargs):
        detail_calls.append(url)
        return _FakeHtmlResponse(detail_html)

    monkeypatch.setattr(ats_boards.requests, "post", fake_post)
    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    from app.scrapers.workday_utils import fetch_workday_board_jobs

    result = fetch_workday_board_jobs(
        "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/EXT/jobs",
        "https://acme.wd1.myworkdayjobs.com/en-US/EXT",
        ["Data Scientist python SQL"],
        days=7,
    )

    jobs = result["Data Scientist python SQL"]
    assert [job["job_id"] for job in jobs] == ["R1"]
    assert jobs[0]["description"] == "Python SQL LLM"
    assert jobs[0]["employment_type"] == "FULL_TIME"
    assert detail_calls == [
        "https://acme.wd1.myworkdayjobs.com/en-US/EXT/job/Columbus/Data-Scientist_R1"
    ]


def test_workday_board_fetcher_uses_detail_date_when_posted_on_missing(monkeypatch):
    recent = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    old = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d")
    postings = [
        {
            "title": "Data Scientist",
            "externalPath": "/job/Columbus/Recent_R1",
            "locationsText": "Columbus, OH",
            "postedOn": None,
        },
        {
            "title": "Data Scientist",
            "externalPath": "/job/Columbus/Old_R2",
            "locationsText": "Columbus, OH",
            "postedOn": None,
        },
    ]
    detail_html = {
        "R1": (
            '<script type="application/ld+json">'
            f'{{"datePosted":"{recent}","description":"<p>Python</p>"}}'
            "</script>"
        ),
        "R2": (
            '<script type="application/ld+json">'
            f'{{"datePosted":"{old}","description":"<p>Python</p>"}}'
            "</script>"
        ),
    }

    def fake_post(url, *args, **kwargs):
        return _FakeResponse({"jobPostings": postings})

    def fake_get(url, *args, **kwargs):
        job_id = "R1" if "Recent_R1" in url else "R2"
        return _FakeHtmlResponse(detail_html[job_id])

    monkeypatch.setattr(ats_boards.requests, "post", fake_post)
    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    from app.scrapers.workday_utils import fetch_workday_board_jobs

    result = fetch_workday_board_jobs(
        "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/EXT/jobs",
        "https://acme.wd1.myworkdayjobs.com/en-US/EXT",
        ["Data Scientist"],
        days=7,
    )

    assert [job["job_id"] for job in result["Data Scientist"]] == ["R1"]


def test_workday_board_fetcher_sends_applied_facets(monkeypatch):
    payloads = []

    def fake_post(url, *args, **kwargs):
        payloads.append(kwargs.get("json"))
        return _FakeResponse({"jobPostings": []})

    monkeypatch.setattr(ats_boards.requests, "post", fake_post)

    from app.scrapers.workday_utils import fetch_workday_board_jobs

    fetch_workday_board_jobs(
        "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/EXT/jobs",
        "https://acme.wd1.myworkdayjobs.com/en-US/EXT",
        ["Data Scientist"],
        days=7,
        applied_facets={"locationCountry": ["us"]},
    )

    assert payloads[0]["appliedFacets"] == {"locationCountry": ["us"]}


def test_workday_board_fetcher_fetches_a_shared_detail_once(monkeypatch):
    posting = {
        "title": "Data Scientist",
        "externalPath": "/job/Columbus/Data-Scientist_R1",
        "locationsText": "Columbus, OH",
        "postedOn": "Posted Today",
    }
    detail_calls = []
    detail_html = (
        '<script type="application/ld+json">'
        '{"datePosted":"2026-01-01","description":"<p>Python</p>"}'
        "</script>"
    )

    def fake_post(url, *args, **kwargs):
        return _FakeResponse({"jobPostings": [posting]})

    def fake_get(url, *args, **kwargs):
        detail_calls.append(url)
        return _FakeHtmlResponse(detail_html)

    monkeypatch.setattr(ats_boards.requests, "post", fake_post)
    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    from app.scrapers.workday_utils import fetch_workday_board_jobs

    result = fetch_workday_board_jobs(
        "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/EXT/jobs",
        "https://acme.wd1.myworkdayjobs.com/en-US/EXT",
        ["Data Scientist", "Data Engineer"],
        days=7,
    )

    assert sorted(result) == ["Data Engineer", "Data Scientist"]
    assert len(detail_calls) == 1


def test_illumina_uses_shared_workday_fetcher_with_us_facet(monkeypatch):
    calls = []

    def fake_fetch(api_url, base_url, roles, days=7, page_limit=20, applied_facets=None):
        calls.append(
            {
                "api_url": api_url,
                "base_url": base_url,
                "roles": roles,
                "days": days,
                "applied_facets": applied_facets,
            }
        )
        return {role: [] for role in roles}

    from app.scrapers import illumina

    monkeypatch.setattr(illumina, "fetch_workday_board_jobs", fake_fetch)

    result = illumina.get_illumina_jobs(["Data Scientist"], days=7)

    assert result == {"Data Scientist": []}
    assert calls == [
        {
            "api_url": illumina.API_URL,
            "base_url": illumina.BASE_URL,
            "roles": ["Data Scientist"],
            "days": 7,
            "applied_facets": {
                "locationCountry": ["bc33aa3152ec42d4995f4791a106ed09"]
            },
        }
    ]


def test_az_uses_shared_workday_fetcher(monkeypatch):
    calls = []

    def fake_fetch(api_url, base_url, roles, days=7, page_limit=20, applied_facets=None):
        calls.append((api_url, base_url, roles, days, applied_facets))
        return {role: [] for role in roles}

    from app.scrapers import az

    monkeypatch.setattr(az, "fetch_workday_board_jobs", fake_fetch)

    result = az.get_az_jobs(["Data Scientist"], days=7)

    assert result == {"Data Scientist": []}
    assert calls == [(az.API_URL, az.BASE_URL, ["Data Scientist"], 7, None)]


def test_toyota_only_processes_title_matches(monkeypatch):
    payload = {
        "total": 2,
        "jobPostings": [
            {
                "title": "Data Engineer",
                "externalPath": "/job/Plano/Data-Engineer_1",
                "locationsText": "Plano, Texas",
                "postedOn": "Posted Today",
                "bulletFields": ["1"],
            },
            {
                "title": "Skilled Maintenance Team Member",
                "externalPath": "/job/Liberty/Maintenance_2",
                "locationsText": "Liberty, North Carolina",
                "postedOn": "Posted Today",
                "bulletFields": ["2"],
            },
        ],
    }
    monkeypatch.setattr(
        toyota.requests,
        "post",
        lambda *args, **kwargs: _FakeResponse(payload),
    )
    processed = []

    def fake_process(job, days):
        processed.append(job["title"])
        return {
            "job_title": job["title"],
            "job_id": job["bulletFields"][0],
            "location": job["locationsText"],
            "job_url": "https://example.com" + job["externalPath"],
            "date_posted": "2026-11-10",
            "employment_type": "N/A",
            "description": "Test description",
        }

    monkeypatch.setattr(toyota, "process_toyota_job", fake_process)

    result = toyota.get_toyota_jobs(["Data Engineer"], days=7)

    assert processed == ["Data Engineer"]
    assert [job["job_title"] for job in result["Data Engineer"]] == ["Data Engineer"]


def test_snapchat_uses_workday_board_and_filters_titles(monkeypatch):
    payload = {
        "total": 2,
        "jobPostings": [
            {
                "title": "Data Scientist, Level 4",
                "externalPath": "/job/Los-Angeles-California/Data-Scientist_Q426DSA4-1",
                "locationsText": "6 Locations",
                "postedOn": "Posted Yesterday",
                "bulletFields": ["Q426DSA4"],
            },
            {
                "title": "Accountant",
                "externalPath": "/job/New-York/Accountant_R1-1",
                "locationsText": "New York, New York",
                "postedOn": "Posted Yesterday",
                "bulletFields": ["R1"],
            },
        ],
    }
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["url"] = url
        captured["payload"] = json
        captured["referer"] = headers.get("Referer")
        return _FakeResponse(payload)

    monkeypatch.setattr(snapchat.requests, "post", fake_post)
    processed = []

    def fake_process(job, days):
        processed.append(job["title"])
        return {
            "job_title": job["title"],
            "job_id": job["bulletFields"][0],
            "location": job["locationsText"],
            "job_url": snapchat.SITE_URL + job["externalPath"],
            "date_posted": "2026-11-10",
            "employment_type": "N/A",
            "description": "Test description",
        }

    monkeypatch.setattr(snapchat, "process_snapchat_job", fake_process)

    result = snapchat.get_snapchat_jobs(["Data Science"], days=7)

    assert captured["url"] == snapchat.API_URL
    assert captured["referer"] == snapchat.REFERER
    assert captured["payload"]["searchText"] == "Data Science"
    assert processed == ["Data Scientist, Level 4"]
    assert [job["job_title"] for job in result["Data Science"]] == [
        "Data Scientist, Level 4"
    ]


def test_eightfold_fetcher_matches_synonyms_and_filters_dates(monkeypatch):
    now = datetime.now(timezone.utc)
    recent = int(now.timestamp())
    old = int((now - timedelta(days=30)).timestamp())
    positions = [
        {
            "id": 1,
            "displayJobId": "26WD1",
            "name": "Analytics Engineer",
            "locations": ["Remote"],
            "postedTs": recent,
            "positionUrl": "/careers/job/1",
        },
        {
            "id": 2,
            "displayJobId": "26WD2",
            "name": "AI Product Manager",
            "locations": ["Remote"],
            "postedTs": recent,
            "positionUrl": "/careers/job/2",
        },
        {
            "id": 3,
            "displayJobId": "26WD3",
            "name": "Data Engineer",
            "locations": ["Remote"],
            "postedTs": old,
            "positionUrl": "/careers/job/3",
        },
    ]

    def fake_get(url, params=None, headers=None, timeout=None):
        if url.endswith("/api/pcsx/search"):
            return _FakeResponse({
                "data": {"count": len(positions), "positions": positions},
            })
        if url.endswith("/api/pcsx/position_details"):
            position = next(p for p in positions if p["id"] == params["position_id"])
            return _FakeResponse({
                "data": {
                    **position,
                    "jobDescription": "<p>Build data pipelines</p>",
                },
            })
        raise AssertionError(url)

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    result = ats_boards.fetch_eightfold_jobs(
        "https://jobs.example.com", "example.com", ["Data Engineer", "AI Engineer"], days=7
    )

    assert [job["job_title"] for job in result["Data Engineer"]] == ["Analytics Engineer"]
    assert [job["job_title"] for job in result["AI Engineer"]] == []
    job = result["Data Engineer"][0]
    assert job["job_url"] == "https://jobs.example.com/careers/job/1"
    assert job["description"] == "Build data pipelines"


def test_xpanse_uses_current_careers_board(monkeypatch):
    captured = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        captured["url"] = url
        captured["referer"] = headers.get("Referer")
        return _FakeResponse({"jobPostings": []})

    monkeypatch.setattr(xpanse.requests, "post", fake_post)

    xpanse.get_xpanse_jobs(["Data Engineer"], days=7)

    assert captured["url"].endswith("/archwellessentials/Careers/jobs")
    assert captured["referer"].endswith("/Careers")


def test_sedgwick_uses_posted_on_for_boundary_job(monkeypatch):
    payload = {
        "jobPostings": [
            {
                "title": "Data Engineer",
                "externalPath": "/job/Telecommuter-TX/Data-Engineer_R75957",
                "locationsText": "Telecommuter-TX",
                "postedOn": "Posted 7 Days Ago",
                "bulletFields": ["R75957"],
            },
        ],
    }
    monkeypatch.setattr(
        sedgwick.requests, "post", lambda *args, **kwargs: _FakeResponse(payload)
    )
    monkeypatch.setattr(
        sedgwick,
        "get_sedgwick_job_details",
        lambda url: {
            "datePosted": "2026-11-04",
            "employmentType": "FULL_TIME",
            "description": "Test description",
        },
    )

    result = sedgwick.get_sedgwick_jobs(["Data Engineer"], days=7)

    assert [job["job_id"] for job in result["Data Engineer"]] == ["R75957"]


def test_nxp_reports_upstream_outage(monkeypatch, capsys):
    class _OutageResponse:
        status_code = 422

        def raise_for_status(self):
            raise AssertionError("422 should be handled as an outage")

    monkeypatch.setattr(
        nxp.requests, "post", lambda *args, **kwargs: _OutageResponse()
    )

    result = nxp.get_nxp_jobs(["Data Engineer"], days=7)

    assert result["Data Engineer"] == []
    assert "SCRAPER_UNAVAILABLE" in capsys.readouterr().out


def test_comeet_fetcher_maps_fields_and_filters_dates(monkeypatch):
    now = datetime.now(timezone.utc)
    payload = [
        {
            "name": "AI Engineer",
            "uid": "24.B61",
            "time_updated": now.isoformat().replace("+00:00", "Z"),
            "employment_type": "Full-time",
            "url_active_page": "https://www.comeet.com/jobs/spines/2B.001/ai-engineer/24.B61",
            "location": {"city": "Tel Aviv", "country": "IL", "is_remote": False},
            "details": [{"value": "Build models"}],
        },
        {
            "name": "Accountant",
            "uid": "99.AAA",
            "time_updated": now.isoformat().replace("+00:00", "Z"),
            "employment_type": "Full-time",
            "url_active_page": "https://www.comeet.com/jobs/spines/2B.001/accountant/99.AAA",
            "location": {"city": "Remote", "is_remote": True},
            "details": [],
        },
        {
            "name": "Data Engineer",
            "uid": "11.OLD",
            "time_updated": (now - timedelta(days=30)).isoformat().replace("+00:00", "Z"),
            "employment_type": "Full-time",
            "url_active_page": "https://www.comeet.com/jobs/spines/2B.001/data-engineer/11.OLD",
            "location": {"city": "Berlin", "country": "DE"},
            "details": [],
        },
    ]
    monkeypatch.setattr(
        ats_boards.requests, "get", lambda *args, **kwargs: _FakeResponse(payload)
    )

    result = ats_boards.fetch_comeet_jobs(
        "2B.001", "token", ["AI Engineer", "Data Engineer"], days=7
    )

    assert [job["job_id"] for job in result["AI Engineer"]] == ["24.B61"]
    assert result["Data Engineer"] == []


def test_tractian_keeps_undated_role_matches(monkeypatch):
    from app.scrapers import tractian

    html = '''
    <a href="/jobs/job-1"
       data-ph-capture-attribute-job_id="job-1"
       data-ph-capture-attribute-job_title="AI Engineer"
       data-ph-capture-attribute-department="Software Development"
       data-ph-capture-attribute-location="Atlanta, GA"
       data-ph-capture-attribute-work_type="hybrid">AI Engineer</a>
    <a href="/jobs/job-2"
       data-ph-capture-attribute-job_id="job-2"
       data-ph-capture-attribute-job_title="Accountant"
       data-ph-capture-attribute-department="Finance"
       data-ph-capture-attribute-location="Remote"
       data-ph-capture-attribute-work_type="remote">Accountant</a>
    '''
    monkeypatch.setattr(
        tractian.requests, "get", lambda *args, **kwargs: type(
            "R", (), {"text": html, "raise_for_status": lambda self: None}
        )()
    )
    monkeypatch.setattr(tractian, "_detail", lambda url: (None, "Desc"))

    result = tractian.get_tractian_jobs(["AI Engineer"], days=7)

    assert [job["job_id"] for job in result["AI Engineer"]] == ["job-1"]
    assert result["AI Engineer"][0]["date_posted"] is None


def test_cornerstone_fetcher_reads_token_and_filters_titles(monkeypatch):
    today = datetime.now(timezone.utc).strftime("%m/%d/%Y")
    old = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%m/%d/%Y")
    calls = {}

    class _Page:
        text = '{"token":"abc.def","cloud":"https://us.api.csod.com/","cultureName":"en-US"}'

        def raise_for_status(self):
            return None

    def fake_get(url, *args, **kwargs):
        calls["get"] = url
        return _Page()

    def fake_post(url, json=None, headers=None, **kwargs):
        calls["post"] = url
        calls["auth"] = headers["Authorization"]
        return _FakeResponse({"data": {"totalCount": 3, "requisitions": [
            {"requisitionId": 11, "postingEffectiveDate": today,
             "displayJobTitle": "Data Scientist 2 - 20012345",
             "locations": [{"city": "Columbus", "state": "OH", "country": "US"}],
             "externalDescription": "<p>Python and SQL</p>"},
            {"requisitionId": 12, "postingEffectiveDate": today,
             "displayJobTitle": "Electrician 2", "locations": []},
            {"requisitionId": 13, "postingEffectiveDate": old,
             "displayJobTitle": "Data Scientist 1", "locations": []},
        ]}})

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)
    monkeypatch.setattr(ats_boards.requests, "post", fake_post)

    result = ats_boards.fetch_cornerstone_jobs("acme", ["Data Scientist"], days=7)

    assert calls["get"] == "https://acme.csod.com/ux/ats/careersite/1/home"
    assert calls["post"] == "https://us.api.csod.com/rec-job-search/external/jobs"
    assert calls["auth"] == "Bearer abc.def"
    jobs = result["Data Scientist"]
    assert [job["job_id"] for job in jobs] == ["11"]
    assert jobs[0]["location"] == "Columbus, OH, US"
    assert jobs[0]["job_url"] == (
        "https://acme.csod.com/ux/ats/careersite/1/home/requisition/11?c=acme"
    )
    assert jobs[0]["description"] == "Python and SQL"


class _Reply:
    def __init__(self, payload=None, text=""):
        self.payload, self.text = payload, text

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def test_adp_fetcher_pages_and_describes_only_matching_titles(monkeypatch):
    today = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    listing = [
        {"itemID": str(n), "requisitionTitle": title, "postDate": today}
        for n, title in enumerate(["Librarian", "Data Scientist"])
    ]
    details = []

    def fake_get(url, params=None, **kwargs):
        if url == ats_boards._ADP_URL:
            page = listing[params["$skip"]:params["$skip"] + 1]
            return _Reply({"jobRequisitions": page, "meta": {"totalNumber": 2}})
        details.append(url)
        return _Reply({"requisitionDescription": "<p>Models</p>"})

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    jobs = ats_boards.fetch_adp_jobs("abc", ["Data Scientist"], days=7, cc_id="1_2")["Data Scientist"]

    assert [job["job_id"] for job in jobs] == ["1"]
    assert jobs[0]["description"] == "Models"
    assert "cid=abc&lang=en_US&ccId=1_2&jobId=1" in jobs[0]["job_url"]
    assert details == [ats_boards._ADP_URL + "/1"]


def test_paylocity_fetcher_reads_page_data(monkeypatch):
    today = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S-05:00")
    board = json.dumps({"Jobs": [
        {"JobId": 7, "JobTitle": "Data Scientist", "PublishedDate": today, "LocationName": "Hillside"},
        {"JobId": 8, "JobTitle": "Data Scientist", "PublishedDate": today, "IsInternal": True},
    ]})

    def fake_get(url, **kwargs):
        if "/jobs/All/" in url:
            return _Reply(text=f"<script>window.pageData = {board};</script>")
        return _Reply(text='<div class="job-preview-details">Build models</div>')

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    jobs = ats_boards.fetch_paylocity_jobs("abc", ["Data Scientist"], days=7)["Data Scientist"]

    assert [(job["job_id"], job["location"]) for job in jobs] == [("7", "Hillside")]
    assert jobs[0]["description"] == "Build models"


def test_avature_fetcher_reads_search_page_and_detail_fields(monkeypatch):
    today = datetime.now(timezone.utc).strftime("%d-%b-%Y")
    old = (datetime.now(timezone.utc) - timedelta(days=40)).strftime("%d-%b-%Y")
    search_url = "https://jobs.example.com/en_US/careers/SearchJobs"
    listing = (
        '<a href="https://jobs.example.com/en_US/careers/JobDetail/Data-Scientist/11">Data Scientist</a>'
        '<a href="https://jobs.example.com/en_US/careers/JobDetail/Data-Scientist/11">Learn more</a>'
        '<a href="mailto:?body=https://jobs.example.com/en_US/careers/JobDetail/1/12">Share</a>'
        '<a href="https://jobs.example.com/en_US/careers/JobDetail/1/12">Senior Data Scientist</a>'
        '<a href="https://jobs.example.com/en_US/careers/JobDetail/1/13">Payroll Clerk</a>'
    )

    def field(label, value):
        return (
            '<div class="article__content__view__field">'
            f'<div class="article__content__view__field__label">{label}</div>'
            f'<div class="article__content__view__field__value">{value}</div></div>'
        )

    pages = {
        "/11": field("Posted since", today) + field("Location", "Columbus, OH"),
        "/12": field("Posted since", old),
    }
    detail_urls = []

    def fake_get(url, params=None, **kwargs):
        if url == search_url:
            reply = _Reply(text=listing if not params.get("jobOffset") else "")
            reply.url = url
            return reply
        detail_urls.append(url)
        return _Reply(text=pages[url[url.rindex("/"):]])

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    jobs = ats_boards.fetch_avature_jobs(search_url, ["Data Scientist"], days=7)["Data Scientist"]

    assert [(job["job_id"], job["location"]) for job in jobs] == [("11", "Columbus, OH")]
    assert jobs[0]["job_url"].endswith("/JobDetail/Data-Scientist/11")
    assert not any(url.endswith("/13") for url in detail_urls)


def test_mcloud_fetcher_pages_until_older_than_window(monkeypatch):
    now = datetime.now(timezone.utc)
    stamps = [(now - timedelta(days=d)).strftime("%Y-%m-%dT00:00:00Z") for d in (0, 1, 30)]
    postings = [
        {"id": 1, "ref": "R1", "title": "Data Scientist", "open_date": stamps[0],
         "primary_city": "Columbus", "primary_state": "OH", "url": "https://x/job/1", "description": "<p>Models</p>"},
        {"id": 2, "ref": "R2", "title": "Crew Member", "open_date": stamps[1], "url": "https://x/job/2"},
        {"id": 3, "ref": "R3", "title": "Data Scientist", "open_date": stamps[2], "url": "https://x/job/3"},
    ]
    offsets = []

    def fake_get(url, params=None, **kwargs):
        offsets.append(params["offset"])
        start = params["offset"] - 1
        return _Reply({"queryResult": postings[start:start + params["Limit"]]})

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    jobs = ats_boards.fetch_mcloud_jobs("9", ["Data Scientist"], days=7, page_size=2)["Data Scientist"]

    assert [(job["job_id"], job["location"], job["description"]) for job in jobs] == [
        ("R1", "Columbus, OH", "Models")
    ]
    assert offsets == [1, 3]


def test_phenom_workday_id_reads_the_workday_requisition():
    from app.scrapers.ats_boards import _phenom_workday_id

    job = {"applyUrl": "https://adobe.wd5.myworkdayjobs.com/external/job/San-Jose/ML-Engineer_R171487-1/apply"}
    assert _phenom_workday_id(job) == "R171487-1"
    job = {"applyUrl": "https://statestreet.wd1.myworkdayjobs.com/Global/job/Toronto/Data-Scientist_R-802261/apply/"}
    assert _phenom_workday_id(job) == "R-802261"
    assert _phenom_workday_id({"applyUrl": "https://recruiting.ultipro.com/X/JobBoard/abc/"}) is None
    assert _phenom_workday_id({}) is None


def test_alternate_careers_scrapers_bypass_the_workday_pool():
    from app.scrapers import is_workday_scraper

    for name in ("adobe_careers", "statestreet_careers", "nvidia_careers", "citi_careers"):
        assert not is_workday_scraper(name)


def test_rippling_uses_public_api_and_keeps_seven_day_window(monkeypatch):
    api = "https://api.rippling.com/platform/api/ats/v1/board/acme/jobs"
    now = datetime.now(timezone.utc)
    ages = {"new": 0, "edge": 7, "old": 8}
    # The list repeats a posting once per work location and carries no date.
    listing = [{"uuid": uuid, "name": "Data Scientist"} for uuid in ["new", "new", "edge", "old"]]
    requested = []

    def fake_get(url, **kwargs):
        requested.append(url)
        if url == api:
            return _FakeResponse(listing)
        uuid = url.rsplit("/", 1)[-1]
        return _FakeResponse({
            "uuid": uuid,
            "name": "Data Scientist",
            "createdOn": (now - timedelta(days=ages[uuid])).isoformat(),
            "workLocations": ["Austin, TX", "Remote (US)"],
            "employmentType": {"label": "SALARIED_FT", "id": "Salaried, Full-Time"},
            "description": {"company": "<p>About us.</p>", "role": "<p>Build models.</p>"},
            "url": f"https://ats.rippling.com/acme/jobs/{uuid}",
        })

    monkeypatch.setattr(ats_boards.requests, "get", fake_get)

    jobs = ats_boards.fetch_rippling_jobs("acme", ["Data Scientist"], days=7)["Data Scientist"]

    assert sorted(requested) == [api, f"{api}/edge", f"{api}/new", f"{api}/old"]
    assert [job["job_id"] for job in jobs] == ["new", "edge"]
    assert jobs[0] == {
        "job_title": "Data Scientist",
        "job_id": "new",
        "location": "Austin, TX, Remote (US)",
        "job_url": "https://ats.rippling.com/acme/jobs/new",
        "date_posted": now.strftime("%Y-%m-%d"),
        "employment_type": "Salaried, Full-Time",
        "description": "About us. Build models.",
    }
