"""Recruitee and Breezy boards found in the Common Crawl index (Dec 29).

SmartRecruiters is parsed but not swept: api.smartrecruiters.com's robots.txt
turned an automated reader away on Dec 30.
"""
import importlib.util
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from app import discovery_feed as d

_SPEC = importlib.util.spec_from_file_location(
    "harvest_board_slugs", Path(__file__).resolve().parent.parent / "scripts" / "harvest_board_slugs.py")
h = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(h)

NOW = datetime(2026, 12, 29, 18, 0)


def test_slug_from_index_urls():
    assert h.slug_from_url("smartrecruiters", "https://jobs.smartrecruiters.com/Visa/744000012345-data-scientist") == "Visa"
    assert h.slug_from_url("smartrecruiters", "https://careers.smartrecruiters.com/BoschGroup") == "BoschGroup"
    assert h.slug_from_url("smartrecruiters", "https://jobs.smartrecruiters.com/sr-jobs/search") is None
    assert h.slug_from_url("smartrecruiters", "https://www.smartrecruiters.com/Visa") is None
    assert h.slug_from_url("recruitee", "https://acme.recruitee.com/o/ml-engineer") == "acme"
    assert h.slug_from_url("recruitee", "https://www.recruitee.com/") is None
    assert h.slug_from_url("recruitee", "https://a.b.recruitee.com/") is None
    assert h.slug_from_url("breezy", "https://zeta-ai.breezy.hr/p/abc") == "zeta-ai"
    assert h.slug_from_url("breezy", "https://app.breezy.hr/signin") is None
    assert h.slug_from_url("breezy", "https://evil.breezy.hr.example.com/") is None


def test_harvest_counts_pages_and_writes_a_list_the_collector_reads(tmp_path):
    calls = []

    def get_text(url, params):
        calls.append((url, dict(params)))
        if params.get("showNumPages"):
            return json.dumps({"pages": 2})
        return "\n".join(json.dumps({"url": u}) for u in (
            "https://acme.recruitee.com/o/1", "https://acme.recruitee.com/o/2",
            "https://beta.recruitee.com/", "https://www.recruitee.com/pricing", "not json"))

    found = h.harvest("recruitee", ["CC-MAIN-2026-49"], get_text, max_pages=5, pause=0, log=lambda *a: None)
    assert found == Counter({"acme": 4, "beta": 2})
    assert all(c[0] == "https://index.commoncrawl.org/CC-MAIN-2026-49-index" for c in calls)
    assert len(calls) == 3  # page count, then 2 pages
    h.write_harvest(tmp_path, "recruitee", found, ["CC-MAIN-2026-49"])
    assert d.load_harvested("recruitee", tmp_path) == ["acme", "beta"]
    assert d.load_harvested("breezy", tmp_path) == []


def test_unsafe_slugs_in_a_harvest_file_are_ignored(tmp_path):
    (tmp_path / "harvest_breezy.json").write_text(json.dumps(
        {"slugs": {"good": {}, "bad/path": {}, "x.evil.com": {}, "-dash": {}}}))
    assert d.load_harvested("breezy", tmp_path) == ["good"]
    (tmp_path / "harvest_smartrecruiters.json").write_text(json.dumps(
        {"slugs": {"Visa": {}, "../etc": {}, "a b": {}}}))
    assert d.load_harvested("smartrecruiters", tmp_path) == ["Visa"]


def test_parse_smartrecruiters():
    data = {"content": [
        {"id": "744000101", "name": "Senior Data Scientist", "releasedDate": "2026-12-29T15:00:00.000Z",
         "company": {"name": "Visa"},
         "location": {"city": "Austin", "region": "TX", "country": "us", "remote": False,
                      "fullLocation": "Austin, TX, United States"}},
        {"id": "744000102", "name": "ML Engineer", "releasedDate": "2026-12-28T15:00:00.000Z",
         "location": {"city": "Berlin", "country": "de", "remote": True}},
    ]}
    a, b = d.parse_smartrecruiters(data, "Visa")
    assert a["url"] == "https://jobs.smartrecruiters.com/Visa/744000101"
    assert a["company"] == "Visa" and a["country"] == "us" and a["posted"] == datetime(2026, 12, 29, 15)
    assert d.drop_reason(a, NOW, 3) is None
    assert b["location"] == "Berlin (Remote)" and d.drop_reason(b, NOW, 3) == "outside US"


def test_parse_recruitee_reads_its_utc_dates():
    data = {"offers": [
        {"id": 11, "title": "Machine Learning Engineer", "status": "published", "company_name": "Acme",
         "location": "Columbus, Ohio, United States", "country_code": "US", "remote": False,
         "careers_url": "https://acme.recruitee.com/o/ml-engineer", "published_at": "2026-12-29 14:05:11 UTC"},
        {"id": 12, "title": "Data Scientist", "status": "draft", "created_at": "2026-12-29 10:00:00 UTC"},
    ]}
    (a,) = d.parse_recruitee(data, "acme")
    assert a["posted"] == datetime(2026, 12, 29, 14, 5, 11)
    assert a["url"] == "https://acme.recruitee.com/o/ml-engineer" and a["company"] == "Acme"
    assert d.drop_reason(a, NOW, 3) is None


def test_parse_breezy():
    data = [{"id": "p1", "name": "AI Engineer", "url": "https://zeta.breezy.hr/p/p1-ai-engineer",
             "published_date": "2026-12-28T20:00:00.000Z", "company": {"name": "Zeta"},
             "location": {"name": "Remote, US", "is_remote": True, "country": {"id": "US", "name": "United States"}}},
            "junk"]
    (a,) = d.parse_breezy(data, "zeta")
    assert a["remote"] and a["country"] == "US" and a["company"] == "Zeta"
    assert d.drop_reason(a, NOW, 3) is None


def test_plan_includes_harvested_boards_and_skips_covered_ones():
    state = d.SweepState({})
    boards, why = d.plan_boards({"recruitee": ["acme", "beta"], "breezy": ["zeta"],
                                 "smartrecruiters": ["Visa"]},
                                {"recruitee": {"acme"}}, state, now_ts=1e9)
    assert ("recruitee", "beta") in boards and ("breezy", "zeta") in boards
    assert ("recruitee", "acme") not in boards and why["covered by a tracker scraper"] == 1
    assert not any(ats == "smartrecruiters" for ats, _ in boards)  # left out (robots)


def test_covered_boards_reads_smartrecruiters_and_breezy_scrapers(tmp_path):
    (tmp_path / "visa.py").write_text('fetch_smartrecruiters_jobs("Visa", roles)\n')
    (tmp_path / "zeta.py").write_text('URL = "https://zeta-ai.breezy.hr/json"\n')
    covered = d.covered_boards(tmp_path)
    assert "visa" in covered["smartrecruiters"] and "zeta-ai" in covered["breezy"]


def test_run_sweep_reads_harvested_boards(tmp_path):
    import test_discovery_feed as t

    scrapers, cache = tmp_path / "scrapers", tmp_path / "cache"
    scrapers.mkdir()
    cache.mkdir()
    for ats in d.SWEEP_ATS:
        (cache / f"{ats}.json").write_text('{"slugs": {}}')
    (cache / "harvest_smartrecruiters.json").write_text('{"slugs": {"Visa": {}}}')  # ignored
    (cache / "harvest_recruitee.json").write_text('{"slugs": {"acme": {}}}')
    posted = "2026-12-29T15:00:00.000Z"
    http = t.FakeHttp({
        "api.smartrecruiters.com/v1/companies/Visa/postings": (200, {"content": [
            {"id": "9", "name": "Data Scientist", "releasedDate": posted,
             "location": {"city": "Columbus", "region": "OH", "country": "us"}}]}),
        "https://acme.recruitee.com/api/offers/": (200, {"offers": [
            {"id": 5, "title": "ML Engineer", "location": "Remote", "remote": True, "country_code": "US",
             "published_at": "2026-12-29 12:00:00 UTC"}]}),
    })
    result = d.DiscoveryResult()
    d.run_sweep(http, result, d.SweepState(), NOW, scrapers_dir=scrapers, cache_dir=cache, workers=1)
    assert sorted(c.job["job_id"] for c in result.candidates) == ["recruitee-5"]
    assert not any("smartrecruiters" in c[0] for c in http.calls)
    assert result.plan_notes["recruitee boards in harvested list"] == 1


def test_sample_script_reads_harvested_boards_only(tmp_path, monkeypatch, capsys):
    import test_discovery_feed as t

    spec = importlib.util.spec_from_file_location(
        "sample_new_sources", Path(__file__).resolve().parent.parent / "scripts" / "sample_new_sources.py")
    sample = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sample)
    (tmp_path / "harvest_breezy.json").write_text('{"slugs": {"zeta": {}}}')
    fake = t.FakeHttp({"https://zeta.breezy.hr/json": (200, [
        {"id": "p1", "name": "Data Scientist", "published_date": d.utcnow().isoformat() + "Z",
         "location": {"name": "Columbus, OH", "country": {"id": "US"}}}])})
    monkeypatch.setattr(d, "Http", lambda: fake)
    monkeypatch.setattr(d, "covered_boards", lambda: {})
    sample.sample_harvest(tmp_path, boards=5, days=3, robots=lambda url: "allowed")
    out = capsys.readouterr().out
    assert "== breezy: 1 boards in list, 1 sampled" in out and "kept (DS/ML/AI, US, <= 3 d) 1" in out
    assert [c[0] for c in fake.calls] == ["https://zeta.breezy.hr/json"]

    # A vendor whose robots.txt disallows the feed is not read at all.
    fake.calls.clear()
    sample.sample_harvest(tmp_path, boards=5, days=3, robots=lambda url: "disallowed")
    assert "breezy skipped" in capsys.readouterr().out and fake.calls == []

    class R:
        def __init__(self, status, text=""):
            self.status_code, self.text = status, text

    assert sample.robots_allow("https://zeta.breezy.hr/json", lambda u: R(404)) == "allowed"
    assert sample.robots_allow("https://zeta.breezy.hr/json",
                               lambda u: R(200, "User-agent: *\nDisallow: /json")) == "disallowed"
    assert sample.robots_allow("https://zeta.breezy.hr/json",
                               lambda u: R(200, "User-agent: *\nDisallow: /admin")) == "allowed"
    assert sample.robots_allow("https://zeta.breezy.hr/json", lambda u: R(503)) == "unreadable"
