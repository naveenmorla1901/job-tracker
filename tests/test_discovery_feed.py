"""New-source finds on the tracker: app/discovery_feed.py.

Network is faked. The database tests use in-memory SQLite and are skipped
where sqlalchemy is missing, like the changedetection tests.
"""
from datetime import datetime, timedelta, timezone

import pytest

from app import discovery_feed as d
from app.job_sources import FOUND_BY_KEY, SOURCE_ATS_SWEEP, SOURCE_HN, SOURCE_WORKABLE, SOURCES

NOW = datetime(2026, 12, 24, 15, 0)


def iso(dt):
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


def ms(dt):
    return int(dt.replace(tzinfo=timezone.utc).timestamp() * 1000)


GREENHOUSE = {"jobs": [
    {"id": 101, "title": "Senior Machine Learning Engineer", "company_name": "Acme AI",
     "absolute_url": "https://job-boards.greenhouse.io/acmeai/jobs/101",
     "location": {"name": "Remote - US"}, "first_published": iso(NOW - timedelta(hours=5)),
     "updated_at": iso(NOW)},
    {"id": 102, "title": "Account Executive", "absolute_url": "https://x/102",
     "location": {"name": "New York, NY"}, "first_published": iso(NOW - timedelta(hours=5))},
    {"id": 103, "title": "Data Scientist", "absolute_url": "https://x/103",
     "location": {"name": "London, United Kingdom"}, "first_published": iso(NOW - timedelta(hours=5))},
    {"id": 104, "title": "Data Scientist II", "absolute_url": "https://x/104",
     "location": {"name": "Columbus, OH"}, "first_published": iso(NOW - timedelta(days=9))},
]}

LEVER = [
    {"id": "aa-1", "text": "AI Engineer, Agents", "hostedUrl": "https://jobs.lever.co/beta/aa-1",
     "createdAt": ms(NOW - timedelta(hours=30)), "workplaceType": "remote", "country": "US",
     "categories": {"location": "United States", "allLocations": ["United States"]}},
    {"id": "aa-2", "text": "Machine Learning Engineer", "hostedUrl": "https://jobs.lever.co/beta/aa-2",
     "createdAt": ms(NOW - timedelta(hours=3)), "country": "CA",
     "categories": {"location": "Toronto"}},
]

ASHBY = {"jobs": [
    {"id": "u-1", "title": "LLM Engineer", "location": "Columbus, Ohio",
     "secondaryLocations": [{"location": "Remote (US)"}], "isRemote": True,
     "publishedAt": iso(NOW - timedelta(hours=50)), "jobUrl": "https://jobs.ashbyhq.com/gamma/u-1",
     "address": {"postalAddress": {"addressCountry": "United States"}}},
    {"id": "u-2", "title": "MLOps Engineer", "isListed": False, "publishedAt": iso(NOW),
     "jobUrl": "https://jobs.ashbyhq.com/gamma/u-2"},
]}


def test_sources_are_listed_for_the_api():
    for name in (SOURCE_ATS_SWEEP, SOURCE_HN, SOURCE_WORKABLE):
        assert name in SOURCES


@pytest.mark.parametrize("value, expected", [
    ("2026-12-24T10:00:00Z", datetime(2026, 12, 24, 10)),
    ("2026-12-24T05:00:00-05:00", datetime(2026, 12, 24, 10)),
    (1766570400, datetime(2025, 12, 24, 10)),
    (1766570400000, datetime(2025, 12, 24, 10)),
    ("", None), (None, None), ("not a date", None),
])
def test_parse_when(value, expected):
    assert d.parse_when(value) == expected


def test_parse_greenhouse_and_selection():
    postings = d.parse_greenhouse(GREENHOUSE, "acmeai")
    assert [p["job_id"] for p in postings] == ["gh-101", "gh-102", "gh-103", "gh-104"]
    assert postings[0]["company"] == "Acme AI" and postings[0]["posted"] == NOW - timedelta(hours=5)
    reasons = [d.drop_reason(p, NOW, 3) for p in postings]
    assert reasons == [None, "not DS/ML/AI", "outside US", "too old"]


def test_parse_lever_uses_country_and_remote():
    postings = d.parse_lever(LEVER, "beta")
    assert postings[0]["company"] == "Beta" and "Remote" in postings[0]["location"]
    assert d.drop_reason(postings[0], NOW, 3) is None
    assert d.drop_reason(postings[1], NOW, 3) == "outside US"


def test_parse_ashby_skips_unlisted():
    postings = d.parse_ashby(ASHBY, "gamma")
    assert [p["job_id"] for p in postings] == ["ashby-u-1"]
    assert "Remote (US)" in postings[0]["location"]
    assert d.drop_reason(postings[0], NOW, 3) is None
    assert d.is_columbus_or_remote(postings[0]["location"]) == (True, True)


def test_parsers_survive_junk():
    assert d.parse_greenhouse(None, "x") == [] and d.parse_greenhouse({"jobs": [1, {}]}, "x") == []
    assert d.parse_lever({"ok": False}, "x") == [] and d.parse_ashby([], "x") == []
    assert d.parse_workable_search("nope") == []


def test_posting_to_job_carries_the_marker():
    job = d.posting_to_job(d.parse_greenhouse(GREENHOUSE, "acmeai")[0])
    assert job[FOUND_BY_KEY] == SOURCE_ATS_SWEEP
    assert job["job_id"] == "gh-101" and job["date_posted"] == "2026-12-24"
    assert job["discovery_board"] == "acmeai" and job["job_url"].endswith("/101")


def test_covered_boards_reads_scraper_files(tmp_path):
    (tmp_path / "stripe.py").write_text('URL = "https://boards-api.greenhouse.io/v1/boards/stripe/jobs"')
    (tmp_path / "acme_careers.py").write_text('BASE = "https://jobs.lever.co/acme-corp"\n'
                                              'A = "https://api.ashbyhq.com/posting-api/job-board/openai"')
    (tmp_path / "abridge.py").write_text('return fetch_ashby_jobs("8090%20solutions%20inc", roles, days)\n'
                                         'return fetch_greenhouse_jobs("tubitv", roles)')
    (tmp_path / "__init__.py").write_text("")
    cov = d.covered_boards(tmp_path)
    assert "stripe" in cov["greenhouse"] and "acme-corp" in cov["lever"] and "openai" in cov["ashby"]
    assert "acme" in cov["ashby"]  # module names count for every ATS
    assert "8090 solutions inc" in cov["ashby"] and "tubitv" in cov["greenhouse"]


def test_plan_boards_hot_first_then_oldest_cold(tmp_path):
    now_ts = NOW.replace(tzinfo=timezone.utc).timestamp()
    state = d.SweepState({"boards": {
        "greenhouse:hot": {"hot": now_ts - 4 * 3600, "checked": now_ts - 4 * 3600},
        "greenhouse:hotnow": {"hot": now_ts - 60, "checked": now_ts - 60},
        "greenhouse:old": {"checked": now_ts - 5 * 86400},
        "greenhouse:recent": {"checked": now_ts - 3600},
        "lever:gone": {"dead_until": now_ts + 3600},
    }})
    slugs = {"greenhouse": ["hot", "hotnow", "old", "recent", "never", "stripe"], "lever": ["gone"], "ashby": []}
    covered = {"greenhouse": {"stripe"}, "lever": set(), "ashby": set()}
    boards, why = d.plan_boards(slugs, covered, state, now_ts, cold_hours=12, max_cold=10)
    assert boards == [("greenhouse", "hot"), ("greenhouse", "never"), ("greenhouse", "old")]
    assert why["covered by a tracker scraper"] == 1 and why["checked recently"] == 2
    assert why["hot boards due"] == 1
    assert why["resting (board gone)"] == 1
    boards, why = d.plan_boards(slugs, covered, state, now_ts, cold_hours=12, max_cold=1)
    assert boards == [("greenhouse", "hot"), ("greenhouse", "never")]
    assert why["waiting for a later run"] == 1


def test_plan_boards_interleaves_new_boards():
    slugs = {"greenhouse": ["a", "b"], "lever": ["c", "d"], "ashby": ["e"]}
    none = {k: set() for k in slugs}
    boards, _ = d.plan_boards(slugs, none, d.SweepState(), 1e9)
    assert [a for a, _ in boards] == ["greenhouse", "lever", "ashby", "greenhouse", "lever"]


def test_state_round_trip(tmp_path):
    path = tmp_path / "s.json"
    state = d.SweepState()
    state.entry("ashby:x")["hot"] = 5
    state.save(path)
    assert d.SweepState.load(path).boards == {"ashby:x": {"hot": 5}}
    assert d.SweepState.load(tmp_path / "missing.json").boards == {}


def test_load_slug_list_caches_and_filters(tmp_path):
    calls = []

    def fetch(url):
        calls.append(url)
        return {"slugs": {"good": {}, "dead-one": {"dead": True}, "bad/slug": {}, "x.y": {}, "two words": {}}}

    assert d.load_slug_list("lever", fetch, tmp_path) == ["good", "two words", "x.y"]
    assert d.load_slug_list("lever", lambda u: 1 / 0, tmp_path) == ["good", "two words", "x.y"]  # cache, no refetch
    assert len(calls) == 1


class FakeHttp:
    def __init__(self, routes):
        self.routes = routes
        self.calls = []
        self.refusals = {}
        self.pace = {}

    def get(self, url, params=None, group="", wait_until=None):
        self.calls.append((url, params))
        for key, value in self.routes.items():
            if key in url:
                return value(params) if callable(value) else value
        return 404, None


def test_run_sweep_marks_hot_and_dead(tmp_path):
    scrapers = tmp_path / "scrapers"
    scrapers.mkdir()
    cache = tmp_path / "cache"
    cache.mkdir()
    for ats, slugs in {"greenhouse": ["acmeai", "deadco"], "lever": ["beta"], "ashby": ["gamma"]}.items():
        (cache / f"{ats}.json").write_text('{"slugs": {%s}}' % ",".join(f'"{s}": {{}}' for s in slugs))
    http = FakeHttp({
        "boards/acmeai/": (200, GREENHOUSE),
        "boards/deadco/": (404, None),
        "postings/beta": (200, LEVER),
        "job-board/gamma": (200, ASHBY),
    })
    state = d.SweepState()
    result = d.DiscoveryResult()
    d.run_sweep(http, result, state, NOW, scrapers_dir=scrapers, cache_dir=cache, workers=2)
    stats = result.stats[SOURCE_ATS_SWEEP]
    assert stats.checked == 3 and stats.errors["greenhouse board gone"] == 1
    assert sorted(c.job["job_id"] for c in result.candidates) == ["ashby-u-1", "gh-101", "lever-aa-1"]
    assert stats.within_24h == 1 and stats.columbus == 1
    assert state.boards["greenhouse:acmeai"]["hot"] and "dead_until" in state.boards["greenhouse:deadco"]
    assert state.boards["greenhouse:deadco"]["gone"] == 1


HN_STORIES = {"hits": [
    {"objectID": "50716606", "title": "Ask HN: Who is hiring? (December 2026)", "created_at_i": 1764600000},
    {"objectID": "50716605", "title": "Ask HN: Who wants to be hired? (December 2026)", "created_at_i": 1764600000},
    {"objectID": "49000000", "title": "Ask HN: Who is hiring? (November 2026)", "created_at_i": 1762000000},
]}


def _hn_comment(oid, text, parent="50716606", when=NOW - timedelta(days=2)):
    return {"objectID": oid, "parent_id": int(parent), "comment_text": text,
            "created_at_i": int(when.replace(tzinfo=timezone.utc).timestamp())}


HN_COMMENTS = {"nbPages": 1, "hits": [
    _hn_comment("1", "Oscilar | Data Scientist | Remote (US) | Full-time<p>We build risk models."),
    _hn_comment("2", "Bakery Co | Pastry Chef | Columbus, OH"),
    _hn_comment("3", "SumerSports | ML Ops Platform Engineer | REMOTE (US)<p>No visa sponsorship."),
    _hn_comment("4", "reply to someone | ML Engineer | Remote", parent="1"),
    _hn_comment("5", "Lucia | AI Engineer | Berlin, Germany | Onsite"),
]}
HN_JOBS = {"hits": [
    {"objectID": "777", "title": "Quill (YC W25) is hiring an applied AI engineer",
     "url": "https://www.ycombinator.com/companies/quill/jobs/1",
     "created_at_i": int((NOW - timedelta(days=1)).replace(tzinfo=timezone.utc).timestamp())},
    {"objectID": "778", "title": "Bolt (YC S24) is hiring a founding designer", "created_at_i": 1},
]}


def test_pick_hiring_story_takes_the_newest():
    assert d.pick_hiring_story(HN_STORIES["hits"])["objectID"] == "50716606"
    assert d.pick_hiring_story([]) is None


def test_parse_hn_comment():
    p = d.parse_hn_comment(HN_COMMENTS["hits"][0], "50716606")
    assert (p["company"], p["title"]) == ("Oscilar", "Data Scientist")
    assert "Remote (US)" in p["location"] and p["url"].endswith("id=1")
    assert d.parse_hn_comment(HN_COMMENTS["hits"][1], "50716606") is None   # not a DS/ML role
    assert d.parse_hn_comment(HN_COMMENTS["hits"][3], "50716606") is None   # a reply
    berlin = d.parse_hn_comment(HN_COMMENTS["hits"][4], "50716606")
    assert d.drop_reason(berlin, NOW, 14) == "outside US"


def test_run_hn():
    def search(params):
        tags = params.get("tags", "")
        if tags.startswith("story,author"):
            return 200, HN_STORIES
        if tags.startswith("comment,story_50716606"):
            return 200, HN_COMMENTS
        if tags == "job":
            return 200, HN_JOBS
        return 404, None

    result = d.DiscoveryResult()
    d.run_hn(FakeHttp({"hn.algolia.com": search}), result, NOW)
    titles = sorted((c.company, c.job["job_title"]) for c in result.candidates)
    assert titles == [("Oscilar", "Data Scientist"), ("Quill", "an applied AI engineer"),
                      ("SumerSports", "ML Ops Platform Engineer")]
    assert all(c.job[FOUND_BY_KEY] == SOURCE_HN for c in result.candidates)


WORKABLE_PAGE_1 = {"totalSize": 3, "nextPageToken": "t2", "jobs": [
    {"id": "abc", "title": "Data Scientist", "company": {"title": "Northwind"},
     "url": "https://apply.workable.com/northwind/j/ABC/", "created": iso(NOW - timedelta(hours=10)),
     "location": {"city": "Columbus", "subregion": "Ohio", "countryName": "United States"},
     "workplace": "hybrid"},
    {"id": "def", "title": "Machine Learning Engineer", "company": {"title": "Contoso"},
     "url": "https://apply.workable.com/contoso/j/DEF/", "created": iso(NOW - timedelta(days=8)),
     "locations": [{"city": "Austin", "subregion": "Texas", "countryName": "United States"}]},
]}
WORKABLE_PAGE_2 = {"jobs": [
    {"shortcode": "GHI1", "title": "AI Engineer", "company": "Fabrikam", "published": iso(NOW),
     "location": "United States", "workplace": "remote"},
]}


def test_run_workable_pages_and_dedupes():
    def search(params):
        return (200, WORKABLE_PAGE_2) if params.get("pageToken") == "t2" else (200, WORKABLE_PAGE_1)

    result = d.DiscoveryResult()
    http = FakeHttp({"jobs.workable.com": search})
    d.run_workable(http, result, NOW, queries=["data scientist", "ai engineer"])
    ids = sorted(c.job["job_id"] for c in result.candidates)
    assert ids == ["wk-GHI1", "wk-abc"]
    remote = [c for c in result.candidates if c.job["job_id"] == "wk-GHI1"][0]
    assert remote.job["job_url"] == "https://apply.workable.com/j/GHI1" and "Remote" in remote.job["location"]
    assert result.stats[SOURCE_WORKABLE].dropped["too old"] == 1


def test_dedupe_candidates():
    c = d.Candidate("Acme", {"job_url": "https://x/1?src=a", "job_title": "DS", "location": "NY"}, {})
    c2 = d.Candidate("Acme", {"job_url": "https://x/1", "job_title": "Other", "location": "NY"}, {})
    c3 = d.Candidate("ACME", {"job_url": "https://y/2", "job_title": "ds", "location": "ny"}, {})
    assert d.dedupe_candidates([c, c2, c3]) == [c]


def test_fresh_jobs_row_shape():
    p = d.parse_ashby(ASHBY, "gamma")[0]
    row = d.fresh_jobs_row(d.Candidate("Gamma", d.posting_to_job(p), p), NOW)
    assert len(row) == len(d.FRESH_JOBS_HEADER)
    assert row[2:5] == ["Gamma", "LLM Engineer", p["location"]] and row[-1] == "Columbus area"


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------
def _db():
    pytest.importorskip("sqlalchemy")
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.db.models import Base

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _cands():
    out = []
    for p in d.parse_greenhouse(GREENHOUSE, "acmeai")[:1] + d.parse_ashby(ASHBY, "gamma"):
        out.append(d.Candidate(p["company"], d.posting_to_job(p), p))
    return out


def test_add_candidates_inserts_then_skips():
    db = _db()
    from app.db.models import Job

    counts = d.add_candidates(db, _cands(), now=NOW)
    assert counts["added"] == 2
    row = db.query(Job).filter(Job.job_id == "gh-101").one()
    assert row.raw_data[FOUND_BY_KEY] == SOURCE_ATS_SWEEP and row.company == "Acme AI"
    assert row.date_posted == datetime(2026, 12, 24)
    again = d.add_candidates(db, _cands(), now=NOW)
    assert again == {"already in tracker": 2}


def test_add_candidates_matches_greenhouse_host_variants_and_titles():
    db = _db()
    from app.db.models import Job

    db.add(Job(job_id="101", job_title="Something", location="x", company="Acme AI", is_active=True,
               job_url="https://boards.greenhouse.io/acmeai/jobs/101"))
    db.add(Job(job_id="zz", job_title="llm engineer", location="y", company="gamma", is_active=True,
               job_url="https://gamma.com/careers/1"))
    db.commit()
    new = []
    counts = d.add_candidates(db, _cands(), dry_run=True, now=NOW, on_new=new.append)
    assert counts == {"already in tracker": 2} and new == []
    assert db.query(Job).count() == 2


# ---------------------------------------------------------------------------
# Daily feed (Paylocity, BambooHR)
# ---------------------------------------------------------------------------
def _feed_rows():
    return [
        {"ats": "Paylocity", "title": "Data Scientist", "company": "Tanaq", "location": "Silver Spring, MD",
         "url": "https://recruiting.paylocity.com/recruiting/Jobs/Details/111",
         "first_seen": iso(NOW - timedelta(hours=20)), "updated_at": iso(NOW - timedelta(hours=40))},
        {"ats": "BambooHR", "title": "AI Engineer", "company": "Zen", "location": "", "remote": True,
         "url": "https://zen.bamboohr.com/careers/41", "first_seen": iso(NOW - timedelta(hours=5))},
        {"ats": "Workable", "title": "Data Scientist", "url": "https://apply.workable.com/j/X",
         "first_seen": iso(NOW)},
        {"ats": "BambooHR", "title": "Machine Learning Engineer", "url": "https://old.bamboohr.com/careers/1",
         "first_seen": iso(NOW - timedelta(days=30))},
        {"ats": "Paylocity", "title": "Payroll Clerk", "url": "https://recruiting.paylocity.com/x/2",
         "first_seen": iso(NOW)},
    ]


def test_parse_open_feed_row_uses_the_earlier_date_and_skips_other_ats():
    rows = _feed_rows()
    p = d.parse_open_feed_row(rows[0])
    assert p["posted"] == NOW - timedelta(hours=40) and p["job_id"].startswith("feed-")
    assert "Remote" in d.parse_open_feed_row(rows[1])["location"]
    assert d.parse_open_feed_row(rows[2]) is None
    assert d.parse_open_feed_row({"ats": "Paylocity", "url": "javascript:x"}) is None


def test_run_open_feed_reads_once_a_day():
    import gzip
    import io
    import json as _json

    blob = gzip.compress(_json.dumps(_feed_rows()).encode())

    class Resp:
        content = blob

    class Session:
        def get(self, url, timeout=None):
            assert url.endswith("/jobs_chunk_0.json.gz")
            return Resp()

    http = FakeHttp({"jobs_manifest.json": (200, {"chunks": ["jobs_chunk_0.json.gz", "../evil"]})})
    http.session = Session()
    state = d.SweepState()
    result = d.DiscoveryResult()
    d.run_open_feed(http, result, state, NOW)
    assert sorted(c.company for c in result.candidates) == ["Tanaq", "Zen"]
    assert all(c.job[FOUND_BY_KEY] == "open_feed" for c in result.candidates)
    again = d.DiscoveryResult()
    d.run_open_feed(http, again, state, NOW + timedelta(hours=2))
    assert again.candidates == [] and again.stats["open_feed"].errors["read less than a day ago"] == 1


@pytest.mark.parametrize("title, location, reason", [
    ("Director, AI Enablement", "Cleveland, OH", "senior leadership, entry level or non-technical title"),
    ("Product Manager, AI Transformation", "Monroe, WA", "senior leadership, entry level or non-technical title"),
    ("Digital Marketing and AI Coordinator", "Cincinnati, OH", "senior leadership, entry level or non-technical title"),
    ("Senior Data Engineer", "Tampa, Florida", "not DS/ML/AI"),
    ("Data Scientist", "Zagreb", "outside US"),
    ("Data Scientist", "Atlantis Station", "location not recognised as US"),
    ("Data Scientist", "Not specified", None),
    ("AI-First Fullstack Developer, Early Career", "Miami, FL", "senior leadership, entry level or non-technical title"),
    ("AI Engineer III", "Overland Park, KS", None),
    ("Senior Machine Learning Engineer", "New York - Remote", None),
])
def test_drop_reason_title_and_location_rules(title, location, reason):
    posting = {"title": title, "location": location, "posted": NOW, "remote": False}
    assert d.drop_reason(posting, NOW, 3) == reason



def test_dead_boards_rest_longer_each_time_and_old_state_is_upgraded():
    now_ts = NOW.replace(tzinfo=timezone.utc).timestamp()
    old = d.SweepState({"boards": {"lever:x": {"checked": now_ts, "dead_until": now_ts + 7 * 86400}}})
    assert old.boards["lever:x"]["gone"] == 1
    assert old.boards["lever:x"]["dead_until"] == now_ts + 30 * 86400
    old.mark_gone("lever:x", now_ts)
    assert old.boards["lever:x"]["dead_until"] == now_ts + 60 * 86400
    for _ in range(5):
        old.mark_gone("lever:x", now_ts)
    assert old.boards["lever:x"]["dead_until"] == now_ts + 180 * 86400
    old.mark_alive("lever:x", now_ts)
    assert "gone" not in old.boards["lever:x"] and not old.is_dead("lever:x", now_ts)


class FakeClock:
    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def time(self):
        return self.t

    def sleep(self, s):
        self.slept.append(round(s, 3))
        self.t += s


class Resp:
    def __init__(self, status, headers=None):
        self.status_code = status
        self.headers = headers or {}

    def json(self):
        return {"jobs": []}


class Seq:
    def __init__(self, statuses, clock):
        self.statuses = list(statuses)
        self.clock = clock
        self.sent = []
        self.headers = {}

    def get(self, url, params=None, timeout=None):
        self.sent.append(self.clock.t)
        status = self.statuses.pop(0)
        return Resp(status, {"Retry-After": "90"} if status == 429 else {})


def test_http_spaces_requests_per_ats_and_backs_off_after_429():
    clock = FakeClock()
    session = Seq([200, 200, 429, 200, 200], clock)
    http = d.Http(session=session, pace={"greenhouse": 1.0}, sleep=clock.sleep, clock=clock.time)
    assert http.get("u", group="greenhouse")[0] == 200
    assert http.get("u", group="greenhouse")[0] == 200
    assert session.sent == [1000.0, 1001.0]
    assert http.get("u", group="greenhouse")[0] == 429          # sent at 1002, rests 90 s
    assert http.pace["greenhouse"] == 2.0 and http.refusals["greenhouse"] == 1
    assert http.get("u", group="greenhouse")[0] == 429          # no wait allowed: refused at once
    assert len(session.sent) == 3
    assert http.get("u", group="greenhouse", wait_until=2000)[0] == 200   # waits out the rest
    assert session.sent[-1] == 1092.0
    assert http.get("u", group="greenhouse", wait_until=1093)[0] == 429   # next slot 1094 is too late
    assert len(session.sent) == 4


def test_strategy_and_growth_titles_are_dropped():
    for title in ("AI Strategy Lead", "Lifecycle & Agentic Growth Lead", "GenAI Evangelist"):
        assert d.drop_reason({"title": title, "location": "Remote", "posted": NOW}, NOW, 3) \
            == "senior leadership, entry level or non-technical title"
