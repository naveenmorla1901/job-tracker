# New-job alerts

During every scraper cycle the scheduler checks for jobs the tracker saw for
the first time, keeps the DS / ML / AI ones by **title** (never by resume match
score), and sends them to one channel. It checks every
`JOB_ALERT_FLUSH_MINUTES` (default 15) while scrapers finish, and once more at
the end of the cycle. Each job alerts once: alerted keys and a watermark live in
`~/.job_tracker/alert_state.json`, saved only after a message is delivered, so
a failed send is retried at the next check.

Alerts stay off until `JOB_ALERTS_CHANNEL` is set. Settings come from the
process environment first, then from `~/.job_tracker/alerts.env` (`KEY=VALUE`
lines, on the API/scheduler host). Keep secrets there or in the service
environment and never commit them. Restart the API after changing settings.

## Channel settings

| Channel | Settings |
|---|---|
| `ntfy` (phone push, no account) | `NTFY_TOPIC` (a long random name, since anyone who knows it can read it); optional `NTFY_SERVER` (default `https://ntfy.sh`), `NTFY_TOKEN` |
| `telegram` | `TELEGRAM_BOT_TOKEN` (from @BotFather), `TELEGRAM_CHAT_ID` |
| `slack` | `SLACK_WEBHOOK_URL` (an incoming webhook) |
| `email` | `SMTP_HOST`, `SMTP_PORT` (587 STARTTLS or 465 SSL), `SMTP_USER`, `SMTP_PASSWORD` (Gmail: an app password), `ALERT_EMAIL_TO`, optional `ALERT_EMAIL_FROM` |

## What gets alerted

| Setting | Default | Meaning |
|---|---|---|
| `JOB_ALERT_FAMILIES` | `Data Science,Machine Learning,AI Engineer,MLOps,LLM / GenAI` | Title families from `app/role_families.py`; add `Data / Analytics` for data engineering and analyst roles |
| `JOB_ALERT_KEYWORDS` | empty | Extra comma-separated title phrases that also qualify (`quant developer, recommender`) |
| `JOB_ALERT_EXCLUDE` | empty | Comma-separated title phrases to drop (`intern, director, principal`) |
| `JOB_ALERT_LOCATION_SCOPE` | `us_unclear` | `us`, `us_unclear` (US plus "Remote" / multi-location), or `any` |
| `JOB_ALERT_MAX_POSTED_AGE_DAYS` | `3` | Skip newly found jobs whose board posting date is older (stops a new scraper's backlog flooding you); `0` turns it off |
| `JOB_ALERT_MAX_PER_MESSAGE` | `10` | Jobs per message |
| `JOB_ALERT_FLUSH_MINUTES` | `15` | Minimum gap between checks during a cycle |
| `JOB_ALERTS_STATE` | `~/.job_tracker/alert_state.json` | Dedupe state file |
| `JOB_ALERTS_CONFIG` | `~/.job_tracker/alerts.env` | Settings file |

On its very first check (no state file yet) only jobs found since the current
cycle started are sent, so turning alerts on does not replay the backlog.

## Example `~/.job_tracker/alerts.env` (ntfy)

```
JOB_ALERTS_CHANNEL=ntfy
NTFY_TOPIC=jobs-<long-random-string>
JOB_ALERT_EXCLUDE=intern
```

Then install the ntfy app on your phone and subscribe to the same topic.

## Fast lane

The regular alerts follow the scraper cycle. For alerts within about 10 minutes
on boards with public feeds, plus sheet queueing and an outreach pack, see
[fast_watch.md](fast_watch.md). Jobs the fast lane alerted are not alerted again here.
