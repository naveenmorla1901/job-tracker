"""Screens on the fast watcher's path into New Jobs (Dec 29 review, before its first live day)."""
from datetime import datetime, timezone

import pytest

from app import fast_watch

OFF_TARGET = ["AI Product Designer", "Writing Expert - AI Training", "AI Content Writer",
              "Deployment Strategist, AI", "Generalist - AI training (freelance)", "AI Marketing Specialist",
              "Content Strategist (AI)", "Copywriter - Generative AI", "AI Data Annotator",
              "Bilingual AI Trainer", "AI Evangelist", "Developer Advocate, AI", "Customer Success Engineer, AI",
              "Math Tutor for AI"]
ON_TARGET = ["Machine Learning Engineer", "Senior Data Scientist", "AI Engineer", "Staff Data Scientist",
             "Machine Learning Engineer, Content Understanding", "Marketing Data Scientist",
             "Data Scientist, Marketing Mix Modeling", "Applied Scientist", "MLOps Engineer", "LLM Engineer",
             "Computer Vision Engineer", "Prompt Engineer"]


@pytest.fixture(scope="module")
def matcher():
    pytest.importorskip("yaml")
    from app.matching import get_matcher
    return get_matcher()


@pytest.mark.parametrize("title", OFF_TARGET)
def test_ai_adjacent_non_technical_titles_are_excluded(matcher, title):
    assert matcher.score(title, "", "Remote, US").excluded


@pytest.mark.parametrize("title", ON_TARGET)
def test_hands_on_titles_stay_in(matcher, title):
    result = matcher.score(title, "", "Remote, US")
    assert not result.excluded, result.exclusion_reason


def test_posting_dates_python_38_cannot_read_still_parse(monkeypatch):
    pytest.importorskip("dateutil")

    class Py38Datetime(datetime):
        @classmethod
        def fromisoformat(cls, text):  # what 3.8 does with 2-digit fractions or "+0000"
            raise ValueError(text)

    monkeypatch.setattr(fast_watch, "datetime", Py38Datetime)
    assert fast_watch._parse_time("2026-12-29T15:00:00.12+00:00") == datetime(2026, 12, 29, 15, 0, 0, 120000,
                                                                              tzinfo=timezone.utc)
    assert fast_watch._parse_time("2026-12-29T10:00:00-0500") == datetime(2026, 12, 29, 15, tzinfo=timezone.utc)
    assert fast_watch._parse_time("not a date") is None
