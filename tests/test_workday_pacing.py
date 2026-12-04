"""Tests for the shared Workday request pacing budget."""
import pytest
import requests

import app.scrapers as scrapers


@pytest.fixture(autouse=True)
def _reset_budget():
    scrapers._workday_blocked_until.clear()
    scrapers.set_workday_proxy("")
    yield
    scrapers.set_workday_budget(None)
    scrapers.set_workday_proxy("")
    scrapers._workday_blocked_until.clear()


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
    status_code = 200
    content = b""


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


def test_set_workday_slots_is_concurrency_only():
    scrapers.set_workday_slots(None)
    assert scrapers._workday_rate == 0.0
    assert scrapers._workday_next is None
    scrapers.set_workday_budget(None, 1.5, _FakeValue(0.0), _FakeLock())
    assert scrapers._workday_rate == 1.5
