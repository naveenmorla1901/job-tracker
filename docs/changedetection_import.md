# Change detection finds on the tracker site

changedetection.io runs on the Oracle server beside the tracker
(`/home/ubuntu/apps/changedetection`, port 5000 on localhost only). It watches
the Workday boards the tracker's scrapers keep failing on: each watch posts to
the board's CXS search endpoint a few times a day and keeps the newest 20
postings as JSON (`[{title, externalPath, postedOn, locationsText}]`). The
watch title is the tracker's scraper name.

`scripts/import_changedetection.py` (hourly cron, `scripts/job-tracker-changedetection.cron`)
reads each Workday watch's latest snapshot through changedetection's REST API
and adds the postings the tracker doesn't have yet:

- only DS / ML / AI titles (the same families as the Newest page) posted in the
  last 7 days (`--days`);
- a posting counts as already in the tracker when its job id and company, its
  link, or its company + title + location match a row; those rows are never
  changed;
- new rows get `raw_data.found_by = "changedetection"`; a later scrape of the
  same job keeps that marker (`keep_found_by` in `app/db/crud.py`);
- it never calls Workday itself and never marks jobs inactive.

On the site, **Newest DS/ML/AI** shows a teal **CHANGE DETECTION** tag on those
rows, a count under the heading, and a sidebar checkbox **Only change detection
finds**. The API equivalent is `/api/jobs/latest?source=changedetection`; every
row from `/api/jobs/latest` has a `found_by` field.

New rows also go out in job alerts (if alerts are on) at the next scraper cycle,
like any other new job.

## Settings

`~/.job_tracker/changedetection.env` (mode 600), never in the repo:

    CHANGEDETECTION_API_KEY=...        # changedetection Settings > API
    CHANGEDETECTION_URL=http://127.0.0.1:5000   # optional

## Commands

    venv/bin/python scripts/import_changedetection.py --dry-run   # read and print, write nothing
    venv/bin/python scripts/import_changedetection.py             # add the new jobs
    venv/bin/python scripts/import_changedetection.py --errors    # failing watches by cause
    journalctl -t cd-import --since today                         # cron output

## Why watches fail

`--errors` groups failing Workday watches. The usual cause is **"blocked by
Workday (429 / security check)"**: Workday refuses the server's IP address, the
same throttling that stops the scrapers. changedetection retries on its next
check; the jobs from the last good snapshot are still imported.
