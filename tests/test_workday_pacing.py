"""Tests for the shared Workday request pacing budget."""
import pytest
import requests

import app.scrapers as scrapers


@pytest.fixture(autouse=True)
def _reset_budget():
    scrapers.set_workday_budget(None)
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


def test_workday_proxy_pool_all_cooling_waits_instead_of_direct(monkeypatch):
    calls = []
    now = [100.0]
    sleeps = []

    def fake_sleep(seconds):
        sleeps.append(seconds)
        now[0] += seconds

    def fake_send(self, request, **kwargs):
        chosen = (kwargs.get("proxies") or {}).get("https")
        calls.append(chosen)
        # Both IPs are hot until the first cooldown expires at t=160.
        return _FakeResponse(status_code=429 if now[0] < 160 else 200)

    monkeypatch.setattr(scrapers.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(scrapers.time, "sleep", fake_sleep)
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    scrapers.set_workday_proxy("http://p1:1,http://p2:2")
    adapter = requests.Session().get_adapter("https://acme.wd1.myworkdayjobs.com/")

    response = adapter.send(
        requests.Request("GET", "https://acme.wd1.myworkdayjobs.com/a").prepare()
    )

    # p1 and p2 are parked, then the request waits out the shorter cooldown
    # and succeeds on p1. Direct egress is never tried: Workday throttles it.
    assert calls == ["http://p1:1", "http://p2:2", "http://p1:1"]
    assert None not in calls
    assert sleeps == [pytest.approx(60.0)]
    assert response.status_code == 200
    # A pool 429 is one IP's problem, not the host's: other boards on the same
    # host must keep using the healthy proxies.
    assert not scrapers._workday_is_blocked("acme.wd1.myworkdayjobs.com")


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

    # Two different IPs throttled means the board is the problem; report the
    # 429 without burning the rest of the pool or trying direct egress.
    assert response.status_code == 429
    assert calls == ["http://p1:1", "http://p2:2"]
    host = "acme.wd1.myworkdayjobs.com"
    assert scrapers._workday_proxy_is_blocked("http://p1:1", host)
    assert scrapers._workday_proxy_is_blocked("http://p2:2", host)
    assert not scrapers._workday_proxy_is_blocked("http://p3:3", host)
    # Parked for this board only: other boards keep the whole pool.
    assert not scrapers._workday_proxy_is_blocked("http://p1:1")
    assert not scrapers._workday_proxy_is_blocked("http://p2:2")
    assert not scrapers._workday_is_blocked("acme.wd1.myworkdayjobs.com")


def test_workday_proxy_auth_failure_parks_only_that_proxy(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        chosen = (kwargs.get("proxies") or {}).get("https")
        calls.append(chosen)
        if chosen == "http://p1:1":
            raise requests.exceptions.ProxyError(
                "Tunnel connection failed: 407 Proxy Authentication Required"
            )
        return _FakeResponse()

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    scrapers.set_workday_proxy("http://p1:1,http://p2:2,http://p3:3")
    adapter = requests.Session().get_adapter("https://acme.wd1.myworkdayjobs.com/")

    responses = [
        adapter.send(
            requests.Request("GET", f"https://acme.wd1.myworkdayjobs.com/{n}").prepare()
        )
        for n in "abc"
    ]

    # One stale credential must not push the healthy proxies onto direct
    # egress, which Workday throttles: park p1 and keep rotating the rest.
    assert calls == ["http://p1:1", "http://p2:2", "http://p3:3", "http://p2:2"]
    assert [r.status_code for r in responses] == [200, 200, 200]
    assert None not in calls
    assert not scrapers._workday_proxy_disabled
    assert scrapers._workday_proxy_is_blocked("http://p1:1")


def test_workday_proxy_parse_merges_and_dedupes(monkeypatch):
    assert scrapers._parse_workday_proxies("http://a:1,http://b:2\nhttp://a:1\n") == [
        "http://a:1",
        "http://b:2",
    ]


def test_workday_proxy_auth_failure_on_every_proxy_disables_pool(monkeypatch):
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

    # Every proxy rejected its credentials: direct egress is the last resort
    # for the rest of the process.
    assert calls == ["http://p1:1", "http://p2:2", None, None]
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


def test_workday_proxy_429_backoff_doubles_on_repeat(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(scrapers.time, "monotonic", lambda: now[0])
    scrapers.set_workday_proxy("http://p1:1")

    scrapers._note_workday_proxy_rate_limit("http://p1:1")
    first = scrapers._workday_proxy_blocked_for("http://p1:1") - now[0]
    scraper_429_cooldown = scrapers._WORKDAY_PROXY_COOLDOWN

    scrapers._note_workday_proxy_rate_limit("http://p1:1")
    second = scrapers._workday_proxy_blocked_for("http://p1:1") - now[0]

    assert first == pytest.approx(scraper_429_cooldown)
    assert second == pytest.approx(min(scraper_429_cooldown * 2, scrapers._WORKDAY_PROXY_COOLDOWN_MAX))


def test_workday_proxy_success_resets_backoff(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(scrapers.time, "monotonic", lambda: now[0])
    scrapers.set_workday_proxy("http://p1:1")

    scrapers._note_workday_proxy_rate_limit("http://p1:1")
    scrapers._note_workday_proxy_rate_limit("http://p1:1")
    scrapers._note_workday_proxy_ok("http://p1:1")
    now[0] += scrapers._WORKDAY_PROXY_COOLDOWN + 1
    scrapers._note_workday_proxy_rate_limit("http://p1:1")

    # After a success the next 429 is treated as the first strike again.
    cooldown = scrapers._workday_proxy_blocked_for("http://p1:1") - now[0]
    assert cooldown == pytest.approx(scrapers._WORKDAY_PROXY_COOLDOWN)


def test_shared_proxy_state_parks_proxy_for_every_worker(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(scrapers.time, "monotonic", lambda: now[0])
    scrapers.set_workday_proxy("http://p1:1,http://p2:2")
    until = [0.0, 0.0]
    counts = [0, 0, 0, 0]
    scrapers.set_workday_budget(None, 0.0, None, None, until, counts)

    # This worker has not seen a 429, but another worker already parked p1.
    until[0] = now[0] + 60
    counts[0] = 1

    assert scrapers._workday_proxy_is_blocked("http://p1:1")
    assert not scrapers._workday_proxy_is_blocked("http://p2:2")


def test_shared_proxy_cooldown_survives_worker_side_success(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(scrapers.time, "monotonic", lambda: now[0])
    scrapers.set_workday_proxy("http://p1:1,http://p2:2")
    until = [0.0, 0.0]
    counts = [0, 0, 0, 0]
    scrapers.set_workday_budget(None, 0.0, None, None, until, counts)

    scrapers._note_workday_proxy_rate_limit("http://p1:1")

    assert until[0] > now[0]
    assert counts[0] == 1
    assert scrapers._workday_proxy_is_blocked("http://p1:1")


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


def test_workday_never_gets_the_quick_429_retry():
    # A quick retry after a 429 sent a refusing board four more requests in
    # half a minute, past the spacing; the adapter rests the board instead.
    for value in ("", "http://p1:1", "http://p1:1,http://p2:2"):
        scrapers.set_workday_proxy(value)
        adapter = requests.Session().get_adapter("https://acme.wd1.myworkdayjobs.com/")
        assert 429 not in adapter.max_retries.status_forcelist
        other = requests.Session().get_adapter("https://boards.greenhouse.io/acme")
        assert 429 in other.max_retries.status_forcelist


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


# --- per-board parking, skipped requests, read timeouts ---------------------

def _pool(monkeypatch, send, proxies=8):
    now = [100.0]

    def fake_sleep(seconds):
        now[0] += seconds

    monkeypatch.setattr(scrapers.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(scrapers.time, "sleep", fake_sleep)
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    scrapers.set_workday_proxy(
        ",".join("http://p{0}:{0}".format(n) for n in range(1, proxies + 1))
    )
    return now


def _get(host, path="a"):
    url = "https://{}.wd1.myworkdayjobs.com/{}".format(host, path)
    adapter = requests.Session().get_adapter(url)
    return adapter.send(requests.Request("GET", url).prepare())


def test_one_throttled_board_does_not_drain_the_pool(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        calls.append(request.url)
        return _FakeResponse(status_code=429 if "badco" in request.url else 200)

    _pool(monkeypatch, fake_send)
    bad = [_get("badco", str(n)).status_code for n in range(7)]
    del calls[:]
    good = _get("goodco")

    assert set(bad) == {429}
    assert good.status_code == 200
    assert len(calls) == 1
    assert not any(
        scrapers._workday_proxy_is_blocked(p) for p in scrapers._WORKDAY_PROXIES
    )


def test_throttled_board_gets_single_attempts_until_it_answers(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        calls.append(request.url)
        return _FakeResponse(status_code=429)

    _pool(monkeypatch, fake_send)
    _get("badco", "a")
    assert len(calls) == 3
    _get("badco", "b")
    assert len(calls) == 4


def test_proxy_refused_by_several_boards_is_parked_for_all(monkeypatch):
    def fake_send(self, request, **kwargs):
        return _FakeResponse(status_code=429)

    _pool(monkeypatch, fake_send, proxies=2)
    for proxy in scrapers._WORKDAY_PROXIES:
        for host in ("one", "two"):
            scrapers._note_workday_proxy_host_rate_limit(proxy, host)
        assert not scrapers._workday_proxy_is_blocked(proxy)
        scrapers._note_workday_proxy_host_rate_limit(proxy, "three")
        assert scrapers._workday_proxy_is_blocked(proxy)


def test_refusing_boards_are_shared_between_workers(monkeypatch):
    _pool(monkeypatch, lambda self, request, **kwargs: _FakeResponse(), proxies=2)
    hosts = [0] * scrapers.workday_proxy_host_slots()
    scrapers.set_workday_budget(None, 0.0, None, None, [0.0, 0.0], [0, 0, 0, 0], hosts)
    try:
        scrapers._note_workday_proxy_host_rate_limit("http://p1:1", "one")
        scrapers._note_workday_proxy_host_rate_limit("http://p1:1", "two")
        scrapers._workday_proxy_refusers.clear()  # a different worker process
        scrapers._note_workday_proxy_host_rate_limit("http://p1:1", "three")
        assert scrapers._workday_proxy_is_blocked("http://p1:1")
        assert not scrapers._workday_proxy_is_blocked("http://p2:2")
    finally:
        scrapers.set_workday_budget(None)


def test_busy_pool_is_reported_as_skipped_not_429(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        calls.append(request.url)
        return _FakeResponse()

    now = _pool(monkeypatch, fake_send, proxies=2)
    for proxy in scrapers._WORKDAY_PROXIES:
        scrapers._block_workday_proxy(proxy, now[0] + 3600)
    scrapers.begin_scraper_run(7)
    response = _get("goodco")

    assert calls == []
    assert response.status_code == scrapers.WORKDAY_SKIPPED_STATUS
    assert scrapers.workday_skipped_count() == 1
    with pytest.raises(requests.HTTPError, match="request skipped"):
        response.raise_for_status()


def test_request_waits_for_a_parked_pool(monkeypatch):
    now = _pool(monkeypatch, lambda self, request, **kwargs: _FakeResponse(), proxies=2)
    for proxy in scrapers._WORKDAY_PROXIES:
        scrapers._block_workday_proxy(proxy, now[0] + 250)

    assert _get("goodco").status_code == 200
    assert now[0] >= 350


def test_read_timeout_rotates_to_the_next_proxy(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        chosen = kwargs["proxies"]["https"]
        calls.append(chosen)
        if chosen == "http://p1:1":
            # What requests raises for a read timeout with read retries off.
            raise requests.exceptions.ConnectionError("Read timed out.")
        return _FakeResponse()

    _pool(monkeypatch, fake_send, proxies=2)

    assert _get("acme").status_code == 200
    assert calls == ["http://p1:1", "http://p2:2"]
    assert not scrapers._workday_proxy_is_blocked("http://p1:1")


def test_read_timeout_on_every_proxy_raises_the_timeout(monkeypatch):
    def fake_send(self, request, **kwargs):
        raise requests.exceptions.ReadTimeout("Read timed out.")

    _pool(monkeypatch, fake_send, proxies=2)

    with pytest.raises(requests.exceptions.ReadTimeout):
        _get("acme")


def _zone_get(host, zone, path="a"):
    url = "https://{}.{}.myworkdayjobs.com/{}".format(host, zone, path)
    adapter = requests.Session().get_adapter(url)
    return adapter.send(requests.Request("GET", url).prepare())


def test_wd3_refusal_parks_the_proxy_for_every_wd3_board(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        calls.append((request.url.split("/")[2], kwargs["proxies"]["https"]))
        return _FakeResponse(status_code=429 if "badco" in request.url else 200)

    now = _pool(monkeypatch, fake_send, proxies=3)
    zones = [0.0] * scrapers.workday_zone_slots()
    scrapers.set_workday_budget(None, 0.0, None, None, None, None, None, zones)
    try:
        assert _zone_get("badco", "wd3").status_code == 429
        assert len({proxy for _, proxy in calls}) == 3
        scrapers._workday_zone_blocked_until.clear()  # another worker process
        scrapers._workday_host_blocked_until.clear()
        del calls[:]

        # The same proxies still serve boards in other data centers at once...
        assert _zone_get("otherco", "wd1").status_code == 200
        assert len(calls) == 1 and now[0] == 100.0
        # ...but a second EU board waits out the parking instead of asking again.
        assert _zone_get("otherco", "wd3").status_code == 200
        assert len(calls) == 2 and now[0] >= 160.0
    finally:
        scrapers.set_workday_budget(None)


def test_wd3_success_clears_the_zone_parking(monkeypatch):
    now = _pool(monkeypatch, lambda self, request, **kwargs: _FakeResponse(), proxies=2)
    scrapers._note_workday_proxy_host_rate_limit("http://p1:1", "badco.wd3.myworkdayjobs.com")
    assert scrapers._workday_proxy_is_blocked("http://p1:1", "otherco.wd3.myworkdayjobs.com")
    assert not scrapers._workday_proxy_is_blocked("http://p1:1", "otherco.wd5.myworkdayjobs.com")

    scrapers._note_workday_proxy_ok("http://p1:1", "otherco.wd3.myworkdayjobs.com")

    assert not scrapers._workday_proxy_is_blocked("http://p1:1", "badco2.wd3.myworkdayjobs.com")
    assert now[0] == 100.0


def test_dead_pool_goes_direct_on_the_first_request(monkeypatch):
    calls = []

    def send(self, request, **kwargs):
        proxy = (kwargs.get("proxies") or {}).get("https")
        calls.append((proxy, kwargs["timeout"]))
        if proxy:
            raise requests.exceptions.ProxyError("Tunnel connection failed: 402")
        return _FakeResponse(200)

    _pool(monkeypatch, send)
    host = "abbott.wd5.myworkdayjobs.com"

    assert _get(host).status_code == 200
    assert [proxy for proxy, _ in calls].count(None) == 1
    assert len(calls) == 9
    assert calls[0][1][0] <= scrapers._WORKDAY_PROXY_CONNECT_TIMEOUT

    calls.clear()
    assert _get(host, "b").status_code == 200
    assert [proxy for proxy, _ in calls] == [None]
    assert scrapers.workday_skipped_count() == 0


def test_dead_pool_is_probed_again_after_the_cooldown(monkeypatch):
    broken = [True]
    calls = []

    def send(self, request, **kwargs):
        proxy = (kwargs.get("proxies") or {}).get("https")
        calls.append(proxy)
        if proxy and broken[0]:
            raise requests.exceptions.ConnectTimeout("timed out")
        return _FakeResponse(200)

    now = _pool(monkeypatch, send)
    host = "abbott.wd5.myworkdayjobs.com"
    assert _get(host).status_code == 200

    broken[0] = False
    now[0] += scrapers._WORKDAY_PROXY_FAILURE_COOLDOWN_MAX + 1
    calls.clear()
    assert _get(host, "b").status_code == 200
    assert calls[0] is not None and len(calls) == 1



# --- browser-style headers and direct spacing (Dec 2026 Oracle diagnosis) ---
def _capture(monkeypatch):
    sent = []

    def fake_send(self, request, **kwargs):
        sent.append((request, kwargs.get("proxies")))
        return _FakeResponse()

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    return sent


def _send(method, url, **kwargs):
    request = requests.Request(method, url, **kwargs).prepare()
    return requests.Session().get_adapter(url).send(request)


def test_workday_search_gets_browser_headers(monkeypatch):
    sent = _capture(monkeypatch)
    url = "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs"
    _send("POST", url, json={"searchText": "Data Scientist"},
          headers={"User-Agent": "Mozilla/5.0 Chrome/91.0", "Referer": "https://evil.example/"})
    request = sent[0][0]
    assert request.headers["User-Agent"] == scrapers.WORKDAY_USER_AGENT
    assert "Chrome/91" not in request.headers["User-Agent"]
    assert request.headers["Accept"] == "application/json"
    assert request.headers["Content-Type"] == "application/json"
    assert request.headers["Origin"] == "https://acme.wd5.myworkdayjobs.com"
    assert request.headers["Referer"] == "https://acme.wd5.myworkdayjobs.com/en-US/External"
    assert request.headers["Accept-Language"].startswith("en-US")


def test_workday_keeps_the_scrapers_own_board_referer(monkeypatch):
    sent = _capture(monkeypatch)
    _send("GET", "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Columbus/DS_R1",
          headers={"Referer": "https://acme.wd5.myworkdayjobs.com/en-US/External"})
    request = sent[0][0]
    assert request.headers["Referer"] == "https://acme.wd5.myworkdayjobs.com/en-US/External"
    assert request.headers["User-Agent"] == scrapers.WORKDAY_USER_AGENT
    assert "Origin" not in request.headers  # a page GET from a browser sends none


def test_other_hosts_keep_their_headers(monkeypatch):
    sent = _capture(monkeypatch)
    _send("GET", "https://boards.greenhouse.io/acme", headers={"User-Agent": "mine"})
    assert sent[0][0].headers["User-Agent"] == "mine"
    assert "Origin" not in sent[0][0].headers


def test_board_root_for_each_url_shape():
    root = scrapers._workday_board_root
    assert root("https://a.wd1.myworkdayjobs.com/wday/cxs/a/Ext/jobs") == \
        ("https://a.wd1.myworkdayjobs.com", "https://a.wd1.myworkdayjobs.com/en-US/Ext")
    assert root("https://a.wd1.myworkdayjobs.com/Ext/job/x_R1")[1] == "https://a.wd1.myworkdayjobs.com/en-US/Ext"
    assert root("https://a.wd1.myworkdayjobs.com/")[1] == "https://a.wd1.myworkdayjobs.com/"


def test_direct_workday_requests_are_spaced_by_the_direct_gap(monkeypatch):
    now = [100.0]
    sleeps = []
    monkeypatch.setattr(scrapers.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(scrapers.time, "sleep", sleeps.append)
    monkeypatch.setattr(scrapers, "_WORKDAY_DIRECT_GAP", 5.0)
    next_time = _FakeValue(0.0)
    scrapers.set_workday_budget(None, 0.3, next_time, _FakeLock())

    scrapers._wait_for_workday_slot(direct=True)
    scrapers._wait_for_workday_slot(direct=True)
    assert sleeps == [5.0]  # the gap wins over 0.3 req/s (3.33 s)

    # through a proxy only the requests-per-second budget applies
    now[0] = next_time.value
    scrapers._wait_for_workday_slot(direct=False)
    scrapers._wait_for_workday_slot(direct=False)
    assert sleeps[-1] == pytest.approx(1 / 0.3)


def test_direct_gap_applies_even_without_a_rate(monkeypatch):
    now = [0.0]
    sleeps = []
    monkeypatch.setattr(scrapers.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(scrapers.time, "sleep", sleeps.append)
    monkeypatch.setattr(scrapers, "_WORKDAY_DIRECT_GAP", 5.0)
    scrapers.set_workday_budget(None, 0.0, _FakeValue(0.0), _FakeLock())
    scrapers._wait_for_workday_slot(direct=True)
    scrapers._wait_for_workday_slot(direct=True)
    assert sleeps == [5.0]


def test_standalone_runs_are_not_paced(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("no budget set, so no pacing")

    monkeypatch.setattr(scrapers.time, "sleep", fail)
    scrapers._wait_for_workday_slot(direct=True)


def test_adapter_uses_the_direct_gap_without_proxies(monkeypatch):
    sent = _capture(monkeypatch)
    calls = []
    monkeypatch.setattr(scrapers, "_wait_for_workday_slot", lambda direct=False: calls.append(direct))
    _send("POST", "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs", json={})
    scrapers.set_workday_proxy("http://u:p@proxy.example:8080")
    _send("POST", "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs", json={})
    assert calls == [True, True]  # one proxy is still one address
    assert sent[1][1] is not None
    scrapers.set_workday_proxy("http://u:p@a.example:1,http://u:p@b.example:2")
    _send("POST", "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs", json={})
    assert calls == [True, True, False]  # a pool keeps the per-second budget only


class _Resp429:
    status_code = 429
    content = b""

    def __init__(self, retry_after=None):
        self.headers = {"Retry-After": retry_after} if retry_after else {}


def test_a_429_rests_the_board_for_the_cooldown_or_retry_after(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(scrapers.time, "monotonic", lambda: now[0])
    scrapers._workday_note_rate_limit("a.wd5.myworkdayjobs.com", _Resp429())
    assert scrapers._workday_blocked_until["a.wd5.myworkdayjobs.com"] == 1000 + scrapers._WORKDAY_429_COOLDOWN
    scrapers._workday_note_rate_limit("b.wd5.myworkdayjobs.com", _Resp429("7200"))
    assert scrapers._workday_blocked_until["b.wd5.myworkdayjobs.com"] == 1000 + 7200
    scrapers._workday_note_rate_limit("c.wd5.myworkdayjobs.com", _Resp429("Wed, 23 Dec 2026 10:00:00 GMT"))
    assert scrapers._workday_blocked_until["c.wd5.myworkdayjobs.com"] == 1000 + scrapers._WORKDAY_429_COOLDOWN


def test_direct_429_sends_one_request_and_rests_the_board(monkeypatch):
    calls = []

    def fake_send(self, request, **kwargs):
        calls.append(request.url)
        return _Resp429()

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", fake_send)
    url = "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs"
    first = _send("POST", url, json={})
    second = _send("POST", url, json={})
    assert first.status_code == 429 and second.status_code == 429
    assert len(calls) == 1  # the second was answered locally, nothing sent


def test_home_proxy_replaces_the_pool(monkeypatch):
    import importlib
    monkeypatch.setenv("WORKDAY_PROXY_URLS", "http://dead1:1,http://dead2:2")
    monkeypatch.setenv("WORKDAY_HOME_PROXY_URL", "http://127.0.0.1:3128")
    try:
        reloaded = importlib.reload(scrapers)
        assert reloaded._WORKDAY_PROXIES == ["http://127.0.0.1:3128"]
    finally:
        monkeypatch.delenv("WORKDAY_HOME_PROXY_URL")
        monkeypatch.delenv("WORKDAY_PROXY_URLS")
        importlib.reload(scrapers)
