# Fast lane: new postings within minutes

The full scraper cycle runs at 4, 7, 10 AM and 1 PM ET on weekdays, so a
posting that lands at 2 PM waits until the next morning. `app/fast_watch.py`
closes that gap for every board with a free public job feed (Greenhouse,
Lever, Ashby, SmartRecruiters; about 210 of the scrapers): one request per
board every 10 minutes, 7 AM to 10 PM ET, every day.

For each posting it has not seen before whose title is in the alert families,
whose location is in scope and that was posted in the last 48 hours, it:

1. reads the posting text and runs `detect_sponsorship`. A posting that rules
   sponsorship out is alerted as "Skip (no sponsorship)" and not queued;
2. queues the link at row 2 of the "New Jobs" sheet through the Apps Script
   connector from the Job Apply Extension (`action: "queue"`). That script
   already refuses links that are queued or in "Applied Jobs". The note is
   `FAST <time> <Company> - <Title>`;
3. sends one alert with the apply link, the sponsorship verdict, the queue
   result and an outreach pack (three LinkedIn people searches and two notes
   under 290 characters). On ntfy the message is tagged `fastjob` and has
   Apply / Recruiter / Manager buttons;
4. optionally posts the job to a Clay webhook table, which can find named
   contacts and write them to your outreach sheet.

It never applies, never sends a message to anyone but you, and never writes to
the database. The regular cycle stores the job later and does not alert it
again: `app/alerts.py` skips keys the fast watcher already handled.

The first read of each board only records the jobs that are there, so turning
it on does not alert the backlog.

## Commands

```bash
python -m app.fast_watch --list-boards        # what it would watch
python -m app.fast_watch --check              # settings and sheet connector check (read-only, sends nothing)
python -m app.fast_watch --once --dry-run     # one pass, print alerts, change nothing
python -m app.fast_watch --once               # one real pass (first one only records)
python -m app.fast_watch --loop               # the service
```

Service: on the Oracle server use `scripts/job-tracker-fastwatch.service` (real user and paths; install steps at its top). Elsewhere copy `job-tracker-fastwatch.service` to `/etc/systemd/system/`, set
the user and paths, then `sudo systemctl enable --now job-tracker-fastwatch`.

## Sheet-only mode (no phone alerts)

Leave `JOB_ALERTS_CHANNEL` unset and set only `SHEET_CONNECTOR_URL` and
`SHEET_CONNECTOR_KEY`. Each new job is then handled once: it counts as done as
soon as the sheet answers (added, already queued, already applied) or the job
is skipped on purpose (no sponsorship, low match). Only a failed sheet push is
tried again, on up to 3 passes. Problems and the morning summary go to the
service log (`journalctl -u job-tracker-fastwatch`). To enter the link and key
at hidden prompts on the server:

```
ssh -t oracle "cd /home/ubuntu/job-tracker && venv/bin/python scripts/fastwatch_set_sheet.py"
```

## Settings (`~/.job_tracker/alerts.env`)

The alert channel and title filters are the same as docs/job_alerts.md
(`JOB_ALERTS_CHANNEL`, `NTFY_TOPIC`, `JOB_ALERT_FAMILIES`, `JOB_ALERT_EXCLUDE`,
`JOB_ALERT_LOCATION_SCOPE`).

| Setting | Default | Meaning |
|---|---|---|
| `FAST_WATCH_INTERVAL_MINUTES` | `10` | Minutes between passes (2 minimum) |
| `FAST_WATCH_HOURS` | `7-22` | Hours to run, in `FAST_WATCH_TZ` |
| `FAST_WATCH_DAYS` | `mon-sun` | Days to run (`mon-fri` for weekdays) |
| `FAST_WATCH_TZ` | `America/New_York` | Time zone of the window |
| `FAST_WATCH_MAX_POSTED_AGE_HOURS` | `48` | Ignore new-to-us jobs posted earlier (0 = off) |
| `FAST_WATCH_SKIP_NO_SPONSOR` | `true` | Do not queue postings that rule out sponsorship |
| `FAST_WATCH_ATS` | all four | Limit to some of `greenhouse,ashby,lever,smartrecruiters` |
| `FAST_WATCH_EXTRA_BOARDS` | empty | Boards with no scraper: `greenhouse:acme:Acme Inc,lever:foo` |
| `FAST_WATCH_EXCLUDE_BOARDS` | empty | Board names (or `ats:board`) to skip |
| `FAST_WATCH_FAIL_ALERT_AFTER` | `6` | One problem alert after this many failed checks in a row |
| `FAST_WATCH_HEALTHCHECK_URL` | empty | Pinged after every pass (healthchecks.io alerts you if pings stop) |
| `FAST_WATCH_WORKERS` | `8` | Boards fetched at once |
| `FAST_WATCH_PACE_SECONDS` | `0.3` | Least gap between two board reads on the same ATS (all workers together); ~270 Greenhouse boards take about 80 s |
| `SHEET_CONNECTOR_URL` | empty | The Apps Script web app URL (the one in the extension popup) |
| `SHEET_CONNECTOR_KEY` | empty | Its key (from `setup()`); sent in the POST body, never the URL |
| `CLAY_WEBHOOK_URL` | empty | A Clay table's webhook URL |
| `CLAY_WEBHOOK_TOKEN` | empty | Its auth token, if the table has one |
| `CLAY_WEBHOOK_AUTH_HEADER` | `x-clay-webhook-auth` | Header name for the token |
| `OUTREACH_NAME` | empty | Your first name, for the sign-off |
| `OUTREACH_PITCH` | empty | One plain line about you, e.g. `data scientist who builds ML and LLM products` |
| `OUTREACH_NOTE_LIMIT` | `290` | Character limit for each note |
| `FAST_WATCH_OUTREACH_TAB` | `true` | Write each queued job's drafts to the sheet's Outreach tab (needs connector version 3, job-apply-extension PR 2) |
| `FAST_WATCH_REPOST_DAYS` | `30` | A new id with the same title and location on the same board within this many days counts as a repost and is skipped |
| `FAST_WATCH_MIN_SCORE` | `0` | Profile match score (config/profile.yaml, 0-100) below which a job alerts as "Low match" and is not queued. The profile's own bar is 55 |
| `FAST_WATCH_SKIP_EXCLUDED` | `true` | A job your profile excludes (manager titles, clearance, "no sponsorship" wording) alerts as "Low match" and is not queued |
| `FAST_WATCH_DAILY_SUMMARY` | `true` | On the first check of each day, one message with yesterday's counts and any failing boards. No message in the morning means the watcher is not running |
| `FAST_WATCH_WORKDAY` | empty (off) | Workday sites to watch too: scraper names, tenants or company names, comma separated, or `all`. Start with your top 10 to 20 |
| `FAST_WATCH_WORKDAY_EVERY_PASSES` | `4` | Read Workday sites on every Nth check (every 40 min at the default 10) |
| `FAST_WATCH_WORKDAY_SEARCH` | `data scientist,machine learning` | Search terms; each costs one request per site per read, newest 20 results each |
| `FAST_WATCH_WORKDAY_WORKERS` | `2` | Workday sites read at once |
| `FAST_WATCH_429_PAUSE_MINUTES` | `120` | A board that answers 429 (too many requests) is skipped for this long |
| `FAST_WATCH_STATE` | `~/.job_tracker/fast_watch_state.json` | Seen jobs, failures, handled keys |
| `FAST_WATCH_EVENTS` | `~/.job_tracker/fast_watch_events.jsonl` | One line per handled job |

## Limits it respects

- LinkedIn is never fetched or automated. The searches and notes are for you
  to open and send yourself.
- Public feeds only, one request per board per pass, plus one per new matching
  Greenhouse or SmartRecruiters job for its text. Workday stays on the regular,
  proxy-paced cycle.
- A board that fails is retried next pass; after 6 failures in a row you get
  one alert, and another only after it recovers and fails again.

## Dedupe, Outreach tab and Clay contacts

- **Same job, new id.** Each board keeps the title and location of every posting it has shown. A new id under a title and
  location seen in the last `FAST_WATCH_REPOST_DAYS` days is logged as `repost` in the events file and not alerted or queued.
- **Already applied.** The queue call sends company and title, and the connector answers `logged-similar` when the same
  company and role is in "Applied Jobs" from the last 30 days, even under a different link. The alert says so and the job
  is not sent to Clay.
- **Outreach tab.** For each job it adds to "New Jobs", the watcher writes one Outreach row: LinkedIn searches, two notes
  and an email draft, Status `Draft`. You send them and change Status yourself. If that write fails the job is still
  queued and alerted (the drafts are in the alert too).
- **Clay contacts.** With the sheet connector set, only jobs newly added to "New Jobs" go to Clay, which saves credits.
  The payload carries `sheet_match_url`; a Clay HTTP column can post the people it finds back with the connector's
  `contacts` action (see the job-apply-extension README).

## Workday (off by default)

Workday limits each client IP, and the regular cycle already uses proxies to stay under it. The fast lane reads Workday
directly from the server, so keep it small: name your top companies in `FAST_WATCH_WORKDAY`, leave it at every 4th check,
and watch the daily summary for failing sites. Any board that answers 429 pauses for two hours. Each read asks
Workday's search for the newest matches to each term (20 per term), so a new posting that ranks below 20 older matches
for both terms is missed until the regular cycle finds it.

## Priority

Each new job gets a priority: its profile match score (app/matching.py, 0-100) plus 10 when the posting offers
sponsorship and 10 when it is under 2 hours old (5 under a day). Jobs found in the same check are queued lowest first,
so the best one sits at row 2 of "New Jobs", where the fast apply run starts. The note reads
`FAST p87 12-12 15:10Z Company - Title`, and the alert shows the match score and the reason.
