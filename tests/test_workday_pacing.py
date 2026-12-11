"""Tests for the shared Workday request pacing budget."""
import pytest
import requests

import app.scrapers as scrapers


@pytest.fixture(autouse=True)
def _reset_budget():
    scrapers._workday_blocked_until.clear()
    scrapers.set_workday_proxy("")
    scrapers.end_scraper_run()
    yield
    scrapers.set_workday_budget(None)
    scrapers.set_workday_proxy("")
    scrapers._workday_blocked_until.clear()
    scrapers.end_scraper_run()


class _FakeValue:
    def __init__(self, value=0.0):
        self.value = value


class _FakeLock:
    def __init__(self):
        self.depth = 0
        self.acquired = 0

    def acquire(self):
        self.depth += 1
        self.acquired += 1

    def release(self):
        self.depth -= 1


def test_workday_budget_paces_requests(monkeypatch):
    now = [100.0]
    sleeps = []
    monkeypatch.setattr(scrapers.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(scrapers.time, "sleep", sleeps.append)

    next_time = _FakeValue(0.0)
    lock = _FakeLock()
    scrapers.set_workday_budget(None, 2.0, next_time, lock)

    scrapers._wait_for_workday_slot()
    assert sleeps == []
    assert next_time.value == 100.5
    assert lock.depth == 0
    assert lock.acquired == 1

    # The second request at the same instant must wait for the reserved slot.
    scrapers._wait_for_workday_slot()
    assert sleeps == [0.5]
    assert next_time.value == 101.0


def test_workday_budget_disabled_does_not_touch_clock(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("pacing should be disabled")

    monkeypatch.setattr(scrapers.time, "sleep", fail)
    scrapers.set_workday_budget(None, 0.0, _FakeValue(0.0), _FakeLock())
    scrapers._wait_for_workday_slot()


def test_rate_limit_blocks_host_for_cooldown(monkeypatch):
    now = [500.0]
    monkeypatch.setattr(scrapers.time, "monotonic", lambda: now[0])
    host = "abbott.wd5.myworkdayjobs.com"

    scrapers._workday_note_rate_limit(host)
    assert scrapers._workday_is_blocked(host)
    assert not scrapers._workday_is_blocked("other.wd5.myworkdayjobs.com")

    now[0] += scrapers._WORKDAY_429_COOLDOWN + 1
    assert not scrapers._workday_is_blocked(host)


class _FakeResponse:
    content = b""

    def __init__(self, status_code=200):
        self.status_code = status_code


def test_workday_proxy_only_applies_to_workday_hosts(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        calls.append((request.url, kwargs.get("proxies")))
        return _FakeResponse()

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    scrapers.set_workday_proxy("http://user:pass@proxy.example:8080")
    adapter = requests.Session().get_adapter("https://acme.wd1.myworkdayjobs.com/")

    adapter.send(
        requests.Request(
            "GET",
            "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/EXT/jobs",
        ).prepare()
    )
    adapter.send(requests.Request("GET", "https://example.com/jobs").prepare())

    assert calls[0][1] == {
        "http": "http://user:pass@proxy.example:8080",
        "https": "http://user:pass@proxy.example:8080",
    }
    assert calls[1][1] is None


def test_parse_workday_proxies_splits_commas_and_newlines():
    assert scrapers._parse_workday_proxies(
        "http://a:1, http://b:2\nhttp://c:3,, "
    ) == ["http://a:1", "http://b:2", "http://c:3"]


def test_workday_proxy_pool_retries_on_next_ip_after_429(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        chosen = kwargs.get("proxies", {}).get("https")
        calls.append(chosen)
        # p1 is hot; every other IP answers.
        return _FakeResponse(status_code=429 if chosen == "http://p1:1" else 200)

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    scrapers.set_workday_proxy("http://p1:1,http://p2:2")
    adapter = requests.Session().get_adapter("https://acme.wd1.myworkdayjobs.com/")

    first = adapter.send(
        requests.Request("GET", "https://acme.wd1.myworkdayjobs.com/a").prepare()
    )
    second = adapter.send(
        requests.Request("GET", "https://acme.wd1.myworkdayjobs.com/b").prepare()
    )

    # The first request retried on p2 and succeeded; p1 is cooling, so the
    # second request also uses p2.
    assert calls == ["http://p1:1", "http://p2:2", "http://p2:2"]
    assert [first.status_code, second.status_code] == [200, 200]


def test_workday_proxy_pool_all_cooling_falls_back_to_direct(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        calls.append(kwargs.get("proxies"))
        return _FakeResponse(status_code=429)

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    scrapers.set_workday_proxy("http://p1:1,http://p2:2")
    adapter = requests.Session().get_adapter("https://acme.wd1.myworkdayjobs.com/")

    first = adapter.send(
        requests.Request("GET", "https://acme.wd1.myworkdayjobs.com/a").prepare()
    )
    second = adapter.send(
        requests.Request("GET", "https://acme.wd1.myworkdayjobs.com/b").prepare()
    )

    # Both attempts for the first request hit the network and cooled the pool;
    # the request then tried direct egress once before the host cooled down.
    assert calls == [
        {"http": "http://p1:1", "https": "http://p1:1"},
        {"http": "http://p2:2", "https": "http://p2:2"},
        None,
    ]
    assert first.status_code == 429
    # The second request is skipped locally because the host itself is cooling.
    assert second.status_code == 429
    assert b"cooling down" in second.content


def test_workday_proxy_pool_stops_after_attempt_limit(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        calls.append(kwargs.get("proxies", {}).get("https"))
        return _FakeResponse(status_code=429)

    monkeypatch.setattr(scrapers, "_WORKDAY_PROXY_ATTEMPTS", 2)
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    scrapers.set_workday_proxy("http://p1:1,http://p2:2,http://p3:3")
    adapter = requests.Session().get_adapter("https://acme.wd1.myworkdayjobs.com/")

    response = adapter.send(
        requests.Request("GET", "https://acme.wd1.myworkdayjobs.com/a").prepare()
    )

    # A board-level throttle must not burn the entire pool; after the two
    # attempts the request tries direct egress once.
    assert response.status_code == 429
    assert calls == ["http://p1:1", "http://p2:2", None]
    assert scrapers._workday_proxy_is_blocked("http://p1:1")
    assert scrapers._workday_proxy_is_blocked("http://p2:2")
    assert not scrapers._workday_proxy_is_blocked("http://p3:3")


def test_workday_proxy_auth_failure_disables_pool(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        chosen = (kwargs.get("proxies") or {}).get("https")
        calls.append(chosen)
        if chosen:
            raise requests.exceptions.ProxyError(
                "Tunnel connection failed: 407 Proxy Authentication Required"
            )
        return _FakeResponse()

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    scrapers.set_workday_proxy("http://p1:1,http://p2:2")
    adapter = requests.Session().get_adapter("https://acme.wd1.myworkdayjobs.com/")

    first = adapter.send(
        requests.Request("GET", "https://acme.wd1.myworkdayjobs.com/a").prepare()
    )
    second = adapter.send(
        requests.Request("GET", "https://acme.wd1.myworkdayjobs.com/b").prepare()
    )

    # 407 is a credential problem shared by the whole pool: stop proxying and
    # answer from direct egress for the rest of the process.
    assert calls == ["http://p1:1", None, None]
    assert [first.status_code, second.status_code] == [200, 200]
    assert scrapers._workday_proxy_disabled
    assert scrapers.workday_proxy_count() == 2


def test_workday_proxy_tunnel_failure_cools_proxy_and_retries(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        chosen = (kwargs.get("proxies") or {}).get("https")
        calls.append(chosen)
        if chosen == "http://p1:1":
            raise requests.exceptions.ProxyError("Unable to connect to proxy")
        return _FakeResponse()

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    scrapers.set_workday_proxy("http://p1:1,http://p2:2")
    adapter = requests.Session().get_adapter("https://acme.wd1.myworkdayjobs.com/")

    response = adapter.send(
        requests.Request("GET", "https://acme.wd1.myworkdayjobs.com/a").prepare()
    )

    assert calls == ["http://p1:1", "http://p2:2"]
    assert response.status_code == 200
    assert scrapers._workday_proxy_is_blocked("http://p1:1")
    assert not scrapers._workday_proxy_disabled


def test_workday_proxy_pool_leaves_other_hosts_direct(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        calls.append(kwargs.get("proxies"))
        return _FakeResponse()

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    scrapers.set_workday_proxy("http://p1:1,http://p2:2")
    adapter = requests.Session().get_adapter("https://example.com/")

    adapter.send(requests.Request("GET", "https://example.com/jobs").prepare())

    assert calls == [None]


def test_workday_proxy_cooldown_is_per_proxy(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(scrapers.time, "monotonic", lambda: now[0])
    scrapers.set_workday_proxy("http://p1:1,http://p2:2")

    scrapers._note_workday_proxy_rate_limit("http://p1:1")
    assert scrapers._workday_proxy_is_blocked("http://p1:1")
    assert not scrapers._workday_proxy_is_blocked("http://p2:2")

    now[0] += scrapers._WORKDAY_PROXY_COOLDOWN + 1
    assert not scrapers._workday_proxy_is_blocked("http://p1:1")


def test_pool_disables_429_retry_only_for_workday_hosts():
    scrapers.set_workday_proxy("http://p1:1,http://p2:2")
    session = requests.Session()

    workday = session.get_adapter(
        "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/EXT/jobs"
    )
    eightfold = session.get_adapter("https://careers.lamresearch.com/api/pcsx/search")

    # The pool rotates the same request to the next IP itself; a same-IP retry
    # would only burn that proxy's budget.
    assert 429 not in workday.max_retries.status_forcelist
    # Non-Workday boards still rely on the adapter's 429 retry.
    assert 429 in eightfold.max_retries.status_forcelist


def test_workday_keeps_429_retry_without_a_pool():
    for value in ("", "http://p1:1"):
        scrapers.set_workday_proxy(value)
        adapter = requests.Session().get_adapter("https://acme.wd1.myworkdayjobs.com/")
        assert 429 in adapter.max_retries.status_forcelist


def test_set_workday_slots_is_concurrency_only():
    scrapers.set_workday_slots(None)
    assert scrapers._workday_rate == 0.0
    assert scrapers._workday_next is None
    scrapers.set_workday_budget(None, 1.5, _FakeValue(0.0), _FakeLock())
    assert scrapers._workday_rate == 1.5


def test_known_workday_job_detail_skips_network(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        calls.append(request.url)
        return _FakeResponse()

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    key = ("acme.wd1.myworkdayjobs.com", "/job/engineer")
    scrapers.begin_scraper_run(
        7,
        {
            key: {
                "datePosted": "2026-12-01",
                "employmentType": "Full time",
            }
        },
    )
    adapter = requests.Session().get_adapter("https://acme.wd1.myworkdayjobs.com/")

    response = adapter.send(
        requests.Request(
            "GET",
            "https://acme.wd1.myworkdayjobs.com/en-US/EXT/job/engineer",
        ).prepare()
    )

    assert calls == []
    assert response.status_code == 200
    assert b"2026-12-01" in response.content
    assert b"Full time" in response.content


def test_unknown_workday_job_detail_still_hits_network(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        calls.append(request.url)
        return _FakeResponse()

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    scrapers.begin_scraper_run(7, {})
    adapter = requests.Session().get_adapter("https://acme.wd1.myworkdayjobs.com/")

    adapter.send(
        requests.Request(
            "GET",
            "https://acme.wd1.myworkdayjobs.com/en-US/EXT/job/new-role",
        ).prepare()
    )

    assert calls == [
        "https://acme.wd1.myworkdayjobs.com/en-US/EXT/job/new-role"
    ]
