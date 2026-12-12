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
python -m app.fast_watch --once --dry-run     # one pass, print alerts, change nothing
python -m app.fast_watch --once               # one real pass (first one only records)
python -m app.fast_watch --loop               # the service
```

Service: copy `job-tracker-fastwatch.service` to `/etc/systemd/system/`, set
the user and paths, then `sudo systemctl enable --now job-tracker-fastwatch`.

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
| `SHEET_CONNECTOR_URL` | empty | The Apps Script web app URL (the one in the extension popup) |
| `SHEET_CONNECTOR_KEY` | empty | Its key (from `setup()`); sent in the POST body, never the URL |
| `CLAY_WEBHOOK_URL` | empty | A Clay table's webhook URL |
| `CLAY_WEBHOOK_TOKEN` | empty | Its auth token, if the table has one |
| `CLAY_WEBHOOK_AUTH_HEADER` | `x-clay-webhook-auth` | Header name for the token |
| `OUTREACH_NAME` | empty | Your first name, for the sign-off |
| `OUTREACH_PITCH` | empty | One plain line about you, e.g. `data scientist who builds ML and LLM products` |
| `OUTREACH_NOTE_LIMIT` | `290` | Character limit for each note |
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
