"""Tests for the shared Workday request pacing budget."""
import pytest

import app.scrapers as scrapers


@pytest.fixture(autouse=True)
def _reset_budget():
    scrapers._workday_blocked_until.clear()
    yield
    scrapers.set_workday_budget(None)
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


def test_set_workday_slots_is_concurrency_only():
    scrapers.set_workday_slots(None)
    assert scrapers._workday_rate == 0.0
    assert scrapers._workday_next is None
    scrapers.set_workday_budget(None, 1.5, _FakeValue(0.0), _FakeLock())
    assert scrapers._workday_rate == 1.5
