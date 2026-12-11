"""Workday role-query routing tests."""

from app.scrapers import is_workday_scraper
from app.scheduler.jobs import WORKDAY_ROLE_QUERIES, resolve_roles_for_scraper


def test_workday_scraper_detected_from_source():
    assert is_workday_scraper("abbott") is True
    assert is_workday_scraper("amazon") is False


def test_alias_module_inherits_workday_detection():
    assert is_workday_scraper("hartfordfinancial") is True


def test_workday_scrapers_use_broad_role_queries():
    roles = resolve_roles_for_scraper("abbott")
    assert roles == WORKDAY_ROLE_QUERIES
    assert len(roles) == 7


def test_non_workday_scrapers_keep_the_full_role_list():
    roles = resolve_roles_for_scraper("amazon")
    assert len(roles) == 22
    assert "Data Analyst" in roles
    assert "Data Engineer" in roles
