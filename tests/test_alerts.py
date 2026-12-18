"""New-job alerts: matching, dedupe, failure retry, and each channel's request."""
import json
from datetime import datetime, timedelta
from unittest import mock

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import alerts
from app.alerts import AlertConfig, AlertFlusher, build_sender, send_new_job_alerts
from app.db.models import Base, Job

NOW = datetime(2026, 12, 11, 15, 0, 0)


def _session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def _job(job_id, title="Machine Learning Engineer", seen=NOW - timedelta(minutes=30), **extra):
    values = dict(
        job_id=job_id, job_title=title, location="Austin, TX",
        job_url=f"https://example.com/{job_id}", company="Acme",
        date_posted=datetime(2026, 12, 11), first_seen=seen, is_active=True,
    )
    values.update(extra)
    return Job(**values)


def _config(tmp_path, **values):
    base = {"JOB_ALERTS_CHANNEL": "ntfy", "NTFY_TOPIC": "t",
            "JOB_ALERTS_STATE": str(tmp_path / "state.json")}
    base.update(values)
    return AlertConfig(base)


class Recorder:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def __call__(self, title, text, jobs):
        if self.fail:
            raise RuntimeError("boom")
        self.calls.append((title, text, [j["job_id"] for j in jobs]))


def test_disabled_without_channel(tmp_path):
    sender = Recorder()
    config = AlertConfig({"JOB_ALERTS_STATE": str(tmp_path / "s.json")})
    assert not config.enabled
    assert send_new_job_alerts(db=_session(), config=config, sender=sender, now=NOW) == 0
    assert sender.calls == []


def test_load_reads_file_but_env_wins_and_testing_skips_file(tmp_path):
    env_file = tmp_path / "alerts.env"
    env_file.write_text("# comment\nJOB_ALERTS_CHANNEL=slack\nexport SLACK_WEBHOOK_URL='https://h'\n"
                        "JOB_ALERT_FAMILIES=MLOps, LLM / GenAI\n")
    config = AlertConfig.load({"JOB_ALERTS_CONFIG": str(env_file), "JOB_ALERTS_CHANNEL": "ntfy"})
    assert config.channel == "ntfy"
    assert config.get("SLACK_WEBHOOK_URL") == "https://h"
    assert config.families == ["MLOps", "LLM / GenAI"]

    testing = AlertConfig.load({"JOB_ALERTS_CONFIG": str(env_file), "TESTING": "True"})
    assert not testing.enabled


def test_matches_families_keywords_exclusions_and_location(tmp_path):
    config = _config(tmp_path, JOB_ALERT_KEYWORDS="quant developer",
                     JOB_ALERT_EXCLUDE="intern, director")
    assert config.matches("Senior Data Scientist", "Remote")
    assert config.matches("Quant Developer", "New York, NY")          # keyword
    assert not config.matches("Machine Learning Intern", "Austin, TX")  # excluded word
    assert not config.matches("Director of AI", "Austin, TX")
    assert not config.matches("Data Analyst", "Austin, TX")            # not a default family
    assert not config.matches("Data Scientist", "London, UK")          # us_unclear scope
    assert _config(tmp_path, JOB_ALERT_LOCATION_SCOPE="any").matches("Data Scientist", "London, UK")


def test_sends_new_matching_jobs_once(tmp_path):
    db = _session()
    db.add_all([
        _job("ml"),
        _job("ds", "Data Scientist", location="Remote"),
        _job("pm", "Product Manager"),
        _job("seen_earlier", seen=NOW - timedelta(days=3)),
        _job("old_posting", date_posted=datetime(2026, 11, 1)),  # new scraper backfill
        _job("closed", is_active=False),
    ])
    db.commit()
    config = _config(tmp_path)
    sender = Recorder()

    assert send_new_job_alerts(db=db, config=config, sender=sender, now=NOW) == 2
    title, text, ids = sender.calls[0]
    assert ids == ["ml", "ds"]
    assert title == "2 new DS/ML/AI jobs"
    assert "Machine Learning Engineer — Acme" in text
    assert "Austin, TX · posted 2026-12-11 (today)" in text
    assert "https://example.com/ml" in text

    # Same jobs again (e.g. overlapping check): nothing resent.
    assert send_new_job_alerts(db=db, config=config, sender=sender, now=NOW + timedelta(minutes=1)) == 0

    # A job first seen later alerts on its own, with a single-job title.
    db.add(_job("later", "LLM Engineer", seen=NOW + timedelta(minutes=10)))
    db.commit()
    assert send_new_job_alerts(db=db, config=config, sender=sender, now=NOW + timedelta(minutes=20)) == 1
    assert sender.calls[-1][0] == "New job: LLM Engineer at Acme"
    assert len(sender.calls) == 2

    state = json.loads((tmp_path / "state.json").read_text())
    assert set(state["sent"]) == {"Acme|ml", "Acme|ds", "Acme|later"}


def test_failed_send_is_retried_next_check(tmp_path):
    db = _session()
    db.add(_job("ml"))
    db.commit()
    config = _config(tmp_path)

    assert send_new_job_alerts(db=db, config=config, sender=Recorder(fail=True), now=NOW) == 0
    state = json.loads((tmp_path / "state.json").read_text())
    assert state["watermark"] is None and state["sent"] == {}

    sender = Recorder()
    assert send_new_job_alerts(db=db, config=config, sender=sender, now=NOW + timedelta(hours=1)) == 1
    assert sender.calls[0][2] == ["ml"]


def test_chunks_messages(tmp_path):
    db = _session()
    db.add_all([_job(f"j{i}", seen=NOW - timedelta(minutes=50 - i)) for i in range(5)])
    db.commit()
    sender = Recorder()
    send_new_job_alerts(db=db, config=_config(tmp_path, JOB_ALERT_MAX_PER_MESSAGE="2"),
                        sender=sender, now=NOW)
    assert [ids for _, _, ids in sender.calls] == [["j0", "j1"], ["j2", "j3"], ["j4"]]


def test_first_run_uses_cycle_start(tmp_path):
    db = _session()
    db.add_all([_job("before_cycle", seen=NOW - timedelta(hours=2)), _job("in_cycle")])
    db.commit()
    sender = Recorder()
    send_new_job_alerts(db=db, config=_config(tmp_path), sender=sender, now=NOW,
                        first_run_since=NOW - timedelta(hours=1))
    assert sender.calls[0][2] == ["in_cycle"]


def test_flusher_throttles(tmp_path):
    clock = [0.0]
    config = _config(tmp_path, JOB_ALERT_FLUSH_MINUTES="15")
    with mock.patch.object(alerts, "send_new_job_alerts", return_value=3) as send:
        flusher = AlertFlusher(NOW, config=config, clock=lambda: clock[0])
        assert flusher.maybe_flush() == 0
        clock[0] = 16 * 60
        assert flusher.maybe_flush() == 3
        assert flusher.maybe_flush() == 0
        assert flusher.flush() == 3
    assert send.call_count == 2
    assert send.call_args.kwargs["first_run_since"] == NOW


def _one_job():
    return [{"job_title": "AI Engineer", "company": "Acme", "job_url": "https://example.com/1"}]


def test_ntfy_sender_request(tmp_path):
    config = _config(tmp_path, NTFY_TOPIC="my-topic", NTFY_TOKEN="tk")
    with mock.patch.object(alerts.requests, "post") as post:
        build_sender(config)("New job", "body", _one_job())
    url = post.call_args.args[0]
    headers = post.call_args.kwargs["headers"]
    assert url == "https://ntfy.sh/my-topic"
    assert headers["Click"] == "https://example.com/1"
    assert headers["Authorization"] == "Bearer tk"
    assert post.call_args.kwargs["data"] == b"body"


def test_telegram_and_slack_sender_requests(tmp_path):
    telegram = _config(tmp_path, JOB_ALERTS_CHANNEL="telegram",
                       TELEGRAM_BOT_TOKEN="123:abc", TELEGRAM_CHAT_ID="42")
    slack = _config(tmp_path, JOB_ALERTS_CHANNEL="slack", SLACK_WEBHOOK_URL="https://hooks/x")
    with mock.patch.object(alerts.requests, "post") as post:
        build_sender(telegram)("T", "body", _one_job())
        build_sender(slack)("T", "body", _one_job())
    tg_call, slack_call = post.call_args_list
    assert tg_call.args[0] == "https://api.telegram.org/bot123:abc/sendMessage"
    assert tg_call.kwargs["json"]["chat_id"] == "42"
    assert tg_call.kwargs["json"]["text"] == "T\n\nbody"
    assert slack_call.args[0] == "https://hooks/x"
    assert slack_call.kwargs["json"] == {"text": "*T*\n\nbody"}


def test_email_sender(tmp_path):
    config = _config(tmp_path, JOB_ALERTS_CHANNEL="email", SMTP_HOST="smtp.example.com",
                     SMTP_PORT="587", SMTP_USER="u", SMTP_PASSWORD="p", ALERT_EMAIL_TO="me@x")
    with mock.patch.object(alerts.smtplib, "SMTP") as smtp:
        build_sender(config)("Subject", "body", _one_job())
    server = smtp.return_value.__enter__.return_value
    smtp.assert_called_once_with("smtp.example.com", 587, timeout=alerts.HTTP_TIMEOUT)
    server.starttls.assert_called_once()
    server.login.assert_called_once_with("u", "p")
    message = server.send_message.call_args.args[0]
    assert message["Subject"] == "Subject" and message["To"] == "me@x"


def test_missing_credentials_never_raise(tmp_path):
    db = _session()
    db.add(_job("ml"))
    db.commit()
    config = _config(tmp_path, JOB_ALERTS_CHANNEL="telegram")  # no token / chat id
    assert send_new_job_alerts(db=db, config=config, now=NOW) == 0


def test_last_visit_store(tmp_path):
    from dashboard_components.last_visit import mark_all_seen, read_last_visit, session_baseline

    path = tmp_path / "visits.json"
    first, second = {}, {}
    t1, t2 = datetime(2026, 12, 10, 9), datetime(2026, 12, 11, 9)
    assert session_baseline(first, "me", now=t1, path=path) is None
    assert session_baseline(first, "me", now=t2, path=path) is None  # stable within a session
    assert session_baseline(second, "me", now=t2, path=path) == t1   # next visit sees the last
    assert read_last_visit("me", path) == t2
    assert mark_all_seen(second, "me", now=t2 + timedelta(hours=1), path=path) == t2 + timedelta(hours=1)
    assert session_baseline(second, "me", path=path) == t2 + timedelta(hours=1)


def test_ntfy_sender_carries_fast_lane_tags_and_buttons(tmp_path):
    config = _config(tmp_path, NTFY_TOPIC="my-topic")
    job = dict(_one_job()[0], ntfy_tags="fastjob,queued",
               ntfy_actions="view, Apply, https://example.com/1; view, Recruiter, https://www.linkedin.com/x")
    with mock.patch.object(alerts.requests, "post") as post:
        build_sender(config)("New job", "body", [job])
        build_sender(config)("Job watcher problem", "body", [{"job_url": "", "ntfy_tags": "warning"}])
    first, second = (call.kwargs["headers"] for call in post.call_args_list)
    assert first["Tags"] == "fastjob,queued"
    assert first["Actions"].decode().startswith("view, Apply, https://example.com/1")
    assert second["Tags"] == "warning" and "Click" not in second
