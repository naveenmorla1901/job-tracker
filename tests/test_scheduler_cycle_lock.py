"""The scheduled scraper cycle must never run twice on one host at the same time."""
import sys

import pytest

from app.scheduler import jobs


def test_run_all_scrapers_skips_when_another_cycle_holds_the_lock(monkeypatch):
    ran = []
    monkeypatch.setattr(jobs, "_acquire_cycle_lock", lambda: None)
    monkeypatch.setattr(jobs, "_run_scraper_cycle", lambda days, include_workday: ran.append(days))

    jobs.run_all_scrapers()

    assert ran == []


def test_run_all_scrapers_releases_the_lock_when_a_cycle_raises(monkeypatch):
    released = []
    monkeypatch.setattr(jobs, "_acquire_cycle_lock", lambda: "handle")
    monkeypatch.setattr(jobs, "_release_cycle_lock", released.append)

    def boom(days, include_workday):
        raise RuntimeError("cycle failed")

    monkeypatch.setattr(jobs, "_run_scraper_cycle", boom)

    with pytest.raises(RuntimeError):
        jobs.run_all_scrapers()

    assert released == ["handle"]


@pytest.mark.skipif(sys.platform == "win32", reason="fcntl is POSIX-only")
def test_cycle_lock_is_exclusive_and_reusable():
    first = jobs._acquire_cycle_lock()
    assert first not in (None, True)
    try:
        assert jobs._acquire_cycle_lock() is None
    finally:
        jobs._release_cycle_lock(first)

    second = jobs._acquire_cycle_lock()
    assert second not in (None, True)
    jobs._release_cycle_lock(second)
