---
description: Daily Job Portal coverage, dashboard audit, and scraper repair
argument-hint: "[optional company, sheet row, or status focus]"
---

# Daily Job Portal Run

Maintain scraper coverage for the **entire Job Portal tab** of the job-tracker
Google Sheet, then log in to the deployed dashboard and repair what its System
Logs and scraper statuses say is broken. Run from `C:\projects\job_tracker` in a
fresh session. Work autonomously; stop only for credentials, 2FA, or a real
product decision.

If the user passed a company, row, or status focus, start there, but still audit
the whole tab and the whole production status list for regressions.

## Mission

Two jobs, every run:

1. **Coverage** — every row in the Job Portal tab must have a known coverage
   state, and every buildable portal must get a scraper. `scrape=TRUE` is P0,
   but the rest of the tab is in scope too.
2. **Health** — every registered scraper must be validated against the deployed
   dashboard's latest status and error details. Partial/failure clusters must be
   diagnosed and fixed, not ignored.

A run is successful when coverage increased or held, production problems fell or
were explained, and every changed scraper was verified against its live board.

## Credentials

Dashboard credentials live in a local file outside the repo:

`C:\Users\morla\.job_tracker\dashboard.env`

```dotenv
JOB_TRACKER_DASHBOARD_URL=http://170.9.227.112
JOB_TRACKER_DASHBOARD_EMAIL=morla.naveen1901@gmail.com
JOB_TRACKER_DASHBOARD_PASSWORD=<stored in the local file, not in this prompt>
```

The password is deliberately not in the prompt: this file is committed and the
repo is pushed to GitHub. It lives only in the local env file.

Rules:

- Read the file; never print, log, commit, or paste the password.
- Never put the password in a command line. `scripts/dashboard_audit.py` reads
  the file itself.
- If the file is missing, stop and ask the user to recreate it. Do not guess.
- The account must have `role=admin`; System Logs is admin-only.

## Non-negotiable rules

1. **Only the Job Portal tab is in scope.** Sheet ID
   `1dUaCQlA1YX1aym7dU5_wViy30hC20GV9mQSyPdgYKWg`, `gid=609406052`. Never read
   from or write to another tab.
2. **The whole tab is the coverage target.** Do not stop after the `scrape=TRUE`
   rows. Inventory all rows and advance the uncovered ones in priority order.
3. **Default to read-only on the sheet.** Do not change `scrape` or
   `date_updated` unless the user explicitly asks and a Sheets write tool is
   available. Otherwise emit an updates CSV and say it was not applied.
4. **Email is out of scope.** Do not read or process email.
5. **Never fabricate jobs.** A live board with no fresh matching roles is a
   valid `empty` result. Do not invent postings to turn it into `success`.
6. **Do not accept `partial` as healthy.** Partial means the run returned jobs
   but some requests failed. Fix the cause or report it as blocked.
7. **Preserve the Workday safeguards.** Keep the shared 429/5xx/520 retry
   adapter in `app/scrapers/__init__.py` and `postedOn` as the primary recency
   signal in `app/scrapers/workday_utils.py`.
8. **`Model Engineer` stays only in xAI's role list.** Do not add it to shared
   roles or another company.
9. **One canonical scraper per board.** If two rows share a Workday tenant/site
   or another ATS board, build one scraper and map both rows to one canonical
   company name. Add an alias only when rows already exist under the old name.
10. **Never globally relabel `job_id`.** Cross-company collisions are handled by
    the per-company guard in `app/db/crud.py::upsert_job`. Document a collision
    that loses a job instead of renaming IDs.
11. **Raw scraper output is not AI/DS relevance.** Scrapers return everything
    the role search matches; the dashboard classifier decides relevance.
12. **Test before committing.** Remove temporary probe/debug code. Commit and
    push only production changes and tests.
13. **Do not start the API, dashboard, or scheduler** (`python run.py api`,
    `python run.py dashboard`) as part of this run. Use the verifier and the
    deployed dashboard/API instead.
14. **Do not disable TLS verification** to get past a certificate error. Use
    the shared `requests`/certifi path.

## Phase 0 — Preflight

```powershell
git rev-parse --show-toplevel
git status --short
git pull --ff-only
python -c "import requests, bs4, dateutil, pytest; print('deps ok')"
```

- Repo root must be `C:\projects\job_tracker`. If not, stop.
- If `git status` shows uncommitted changes you did not create, stop and ask.
- If imports fail, install `requirements.txt` and retry once.
- Work on `main` unless the user says otherwise. Never force-push.
- Confirm the credential file exists, but do not print its contents.
- Run the dashboard audit once to prove login works:

```powershell
$run = Join-Path $env:TEMP "job_tracker_daily"
New-Item -ItemType Directory -Force $run | Out-Null
$stamp = Get-Date -Format "yyyy-MM-dd"
python scripts/dashboard_audit.py --summary `
  --json-out "$run\dashboard_before_$stamp.json" `
  --csv-out "$run\dashboard_before_$stamp.csv"
```

If login fails, stop and report the exact HTTP status. Do not silently fall back
to the public endpoint unless the user approves.

## Phase 1 — Inventory the entire Job Portal tab

```powershell
python scripts/job_portal_sheet.py --scrape all --coverage `
  --probe --probe-limit 50 `
  --probe-cache "$run\probe_cache.json" `
  --json-out "$run\portals_all_$stamp.json" `
  --csv-out "$run\portals_all_$stamp.csv" `
  --summary
```

What this gives you:

- `total_rows`, `usable_urls`, `covered`, `coverage_rate`.
- Per row: `ats`, `suggested_slug`, `effective_slug`, `module_exists`,
  `registered`, `coverage`, `action`, `priority`, `duplicate_of`.
- `action` is one of `verify`, `register`, `build`, `probe`, `manual`,
  `map-duplicate`, `no-url`, `blocked`.
- `priority` is `P0` (`scrape=TRUE`), `P1` (known ATS, not covered), `P2`
  (unknown ATS or needs probing), or `done`.

Rules:

- The tab is edited during the day. Never cache yesterday's row count or assume
  a fixed company list. Use `row_number` in reports.
- `--probe-cache` makes later runs resume instead of re-probing the same 1,000
  URLs. Keep the cache in `$run`; do not commit it.
- `--probe-limit 50` probes at most 50 new rows. Increase it or run a second
  pass when the first 50 are exhausted. Use `--probe-offset` only when you need
  to skip ahead; cached rows are skipped automatically.
- If the CSV fetch fails, retry once after 30 seconds. If it still fails, report
  the exact error and stop.
- Keep artifacts in `$run`, never in the repo.
- The tab is much larger than the `scrape=TRUE` list. At the 2026-12-02 audit it
  had 927 rows, 199 TRUE, 512 covered (55%). Treat those as a baseline, never a
  constant; the tab is edited during the day.

Build the run plan from the JSON, not from memory:

| Priority | Meaning | Action |
|---|---|---|
| P0 | `scrape=TRUE` | Must be `verify`, `register`, `build`, or `blocked` by end of run |
| P1 | Known ATS, no scraper | Build in this run if capacity allows |
| P2 | Unknown ATS | Probe/resolve; build or mark `manual` |
| done | Covered, duplicate, or no URL | Verify if registered; do not rebuild |

**Coverage wins over ATS detection.** If the suggested slug has no module,
search `COMPANY_NAMES` for the sheet company name (case-insensitive, ignoring
punctuation/spacing). If exactly one module maps to that display name, use it.
This is how `choa`, `snapchat`, and similar front ends are found even when
`ats=unknown`.

## Phase 2 — Audit the deployed dashboard

The dashboard's **System Logs → Scraper Runs** tab is powered by
`GET /api/stats/scraper-runs`. Use the helper for exact data and the browser for
visual confirmation.

### 2a. API audit (authoritative)

```powershell
python scripts/dashboard_audit.py `
  --status partial,failure,interrupted,unavailable `
  --show-errors 8 `
  --json-out "$run\dashboard_problems_$stamp.json" `
  --csv-out "$run\dashboard_problems_$stamp.csv"
```

Read the output:

- `Status counts` — how many scrapers are in each status.
- `Error clusters` — stable buckets such as `429_rate_limit`, `worker_crash`,
  `worker_restart_limit`, `workday_520`, `timeout`, `endpoint_missing`, `tls`,
  `auth`, `upstream_5xx`, `parse`, `connection`.
- `First errors by cluster` — representative scraper and message.
- The CSV has one row per problem with `scraper_name`, `company`, `status`,
  `cluster`, `jobs_added`, `jobs_updated`, `end_time`, `error_head`.

At the 2026-12-02 audit production had about 100 failure and 170 partial rows;
223 were `429_rate_limit`, 43 were `worker_restart_limit`, 1 was
`endpoint_missing`, and 1 was a Workday maintenance page. Expect 429 to dominate
until the Workday concurrency fix has run for a full cycle. Treat those numbers
as a baseline, not a target: a Workday-wide maintenance window raises
422/500/520 counts for every tenant at once and is not hundreds of scraper bugs.

Also capture the healthy baseline:

```powershell
python scripts/dashboard_audit.py --status all `
  --json-out "$run\dashboard_all_$stamp.json" --summary
```

### 2b. Dashboard UI (visual check)

Open `http://170.9.227.112/#` in Chrome when browser control is available:

1. Sidebar → **Login**. Enter the email and password from the local env file.
2. Confirm the sidebar shows **System Logs** (admin only). If it does not, the
   account is not admin; stop and report.
3. Click **System Logs**.
4. Open **Scraper Runs**. Read the status metric cards and the
   **What each status means** expander.
5. In **Show statuses**, select Failure, Partial, Interrupted, and Unavailable.
6. Open **Error details** and compare the first lines with the API clusters.
7. Open **System Info** if worker crashes or timeouts are high; check CPU,
   memory, disk, and running processes.
8. Open **API Logs**, **Dashboard Logs**, **Nginx Logs**, and **Postgres Logs**
   only when the corresponding cluster needs it. These read server-local files;
   the API audit does not replace them.
9. Open **Scraper data output** only for a specific broken scraper. Do not click
   "Fetch sample JSON for all scrapers" on a production dashboard unless the
   user asks; it runs every scraper.

If the browser is unavailable, use the API audit and ask the user for a log tab
excerpt only when the API message is insufficient.

### 2c. Status semantics

| Status | Meaning | Required action |
|---|---|---|
| `success` | Jobs returned, no errors | Validate counts/dates; no fix |
| `partial` | Jobs returned, some requests errored | Diagnose and fix; not healthy |
| `empty` | Ran cleanly, no matching fresh roles | Check `board_check`; accept if board alive |
| `unavailable` | ATS down/maintenance | Retry next cycle; fix if persistent |
| `failure` | No jobs and errors, or crashed | Root-cause and fix or mark blocked |
| `interrupted` | Process restarted mid-run | Check pool/worker stability |
| `never_run` | Registered, no run yet | Wait for next cycle or verify locally |
| `running` | In progress | Do not edit that scraper mid-run |

## Phase 3 — Triage and fix production problems

Work clusters first, not scraper-by-scraper. A single root cause often explains
hundreds of rows.

### 3a. `429_rate_limit`

Symptom: many Workday scrapers, across unrelated tenants, end with
`429 Client Error: Too Many Requests`. This is an IP-level rate limit, not 200
separate scraper bugs.

Fix order:

1. Confirm the cluster is mostly Workday and spread across tenants.
2. Confirm `app/scheduler/jobs.py` still uses
   `WORKDAY_MAX_CONCURRENCY=2` and `SCRAPER_WORKERS=6`. If a recent change
   raised them, lower them again.
3. `max_tasks_per_child=8` is only passed to the pool on Python 3.11+; the
   production host runs Python 3.8, so it is inert there. Do not treat worker
   recycling as the 429 fix, and do not add pool options the host cannot run.
4. If 429 persists at concurrency 2, raise the shared retry budget in
   `app/scrapers/__init__.py` to `total=6`, `status=6`, `backoff_factor=3`.
   Keep `respect_retry_after_header=True` and keep
   429/500/502/503/504/520 in `status_forcelist`.
5. Do **not** add per-scraper sleeps or per-company retry code.
6. Re-run 10 affected scrapers sequentially with `verify_scraper.py` and confirm
   they no longer end in 429.
7. Commit, push, let the deploy finish, wait for the next scheduled cycle, then
   re-run `dashboard_audit.py`. Compare the cluster count before/after.

If 429 persists at concurrency 2, serialize Workday scrapers in a dedicated
queue or spread them across cycles. Do not disable retries, hide the error, or
mark partial as success.

### 3b. `worker_crash` / `worker_restart_limit` / `BrokenProcessPool`

Two related symptoms:

- `worker failed: BrokenProcessPool` — one worker died and took the pool with
  it. Those scrapers are collateral, not individually broken.
- `worker failed: BrokenProcessPool: pool restart limit exceeded` — the pool
  died more than three times in one cycle. `run_all_scrapers` then leaves the
  remaining scrapers for the next cycle instead of writing fake failures, so a
  restart-limit cluster means the pool is unstable, not that those scrapers are
  broken.

Fix order:

1. List every affected scraper from the CSV and note whether the message is a
   plain crash or a restart-limit failure.
2. Run the first three standalones, sequentially:
   `python scripts/verify_scraper.py <slug> --days 8`.
3. If they pass, treat it as pool/resource pressure. Keep
   `SCRAPER_WORKERS=6`; raising it makes both memory pressure and 429s worse.
   The pool already restarts up to three times per cycle and re-queues the
   unfinished scrapers, so do not add another retry layer.
4. If a standalone crashes, fix that scraper first; a segfault or OOM kill in one
   worker is what breaks the pool.
5. Check **System Logs → System Info** for memory/CPU pressure and confirm the
   host is not swapping.
6. Do not report collateral failures as individual scraper bugs, and do not
   "fix" a restart-limit cluster by disabling scrapers.

### 3c. `workday_520` / `upstream_5xx`

Transient Cloudflare/Workday maintenance. The shared adapter retries them. If a
specific board stays 520 for more than two cycles, re-probe its tenant/host/site
and confirm the board URL. Only then change the scraper.

### 3d. `endpoint_missing` (404/410)

The board moved or the site slug changed. Re-run the sheet probe for that row,
update `API_URL`/`BASE_URL` from the live board, and verify. Do not guess a pod.

If the company merged or was acquired, the old board may be gone with no usable
replacement:

- Open the live careers page and find the board it links to before editing the
  scraper.
- Point the scraper at the successor board only when that board actually carries
  the company's roles. Do not map a merged brand onto a parent board that mixes
  thousands of unrelated jobs.
- If there is no dedicated board, report the scraper as retired and ask the user
  before deleting it or removing its `COMPANY_NAMES` entry.
- Current example: `x` still points at `boards-api.greenhouse.io/v1/boards/xai`,
  which 404s. x.ai/careers now serves the SpaceX Greenhouse board, and X is not
  in the Job Portal tab, so `x` is a stale scraper rather than a missing portal.

### 3e. `timeout` / `connection`

Lower concurrency, increase the per-request timeout, and avoid fetching detail
pages that are not needed. If a single host is slow, isolate it; do not slow the
whole pool.

### 3f. `parse` / `KeyError` / `JSONDecodeError`

The ATS response schema changed. Capture a sample response, update the parser,
and add a focused test. Do not wrap the parser in a bare `except` that returns
empty jobs.

### 3g. `tls`

Use `requests` with certifi. Do not disable verification. Re-test the host with
`python -c "import requests; print(requests.get(url, timeout=30).status_code)"`.

### 3h. `auth` / `403` / Cloudflare

Stop and ask the user to open Chrome and provide the authenticated board URL or
the JSON request from DevTools. Never ask for a password in chat and never
hardcode credentials.

### 3i. `empty` with a live board

Accept it. Record `board_check.total` as proof the board is alive. Do not invent
jobs. If `board_check.total=0`, open the board manually; if it is truly empty,
report `empty board — needs confirmation`.

### 3j. Recurring partials

A partial that returns 100 jobs but one 429 is still a partial. Fix the 429 or
record the exact residual error. Do not lower the bar to make the dashboard look
green.

## Phase 4 — Build missing coverage

Process in this order: P0, then P1, then P2. Build in batches of up to 20 new
scrapers per run so verification stays trustworthy; continue with another batch
if time and rate limits allow.

### Workday (most common)

```python
"""<Company> jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://<tenant>.<host>.myworkdayjobs.com/wday/cxs/<tenant>/<site>/jobs"
BASE_URL = "https://<tenant>.<host>.myworkdayjobs.com/en-US/<site>"


def get_<slug>_jobs(roles, days=7):
    """Return <Company> jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
```

- Use the exact tenant/host/site from `--probe`, not the sheet cell if they
  disagree. Workday pods move (`wd1` → `wd5`) and site slugs are case-sensitive.
- Do not add a custom date parser; the shared fetcher prefers `postedOn`.
- Do not add per-scraper retry code; the shared adapter handles 429/520.

### Non-Workday

Prefer the shared fetchers in `app/scrapers/ats_boards.py`:

| ATS | Helper |
|---|---|
| Ashby | `fetch_ashby_jobs(board, roles, days)` |
| Greenhouse | `fetch_greenhouse_jobs(board, roles, days)` |
| Lever | `fetch_lever_jobs(board, roles, days)` |
| SmartRecruiters | `fetch_smartrecruiters_jobs(company, roles, days)` |
| Rippling | `fetch_rippling_jobs(board, roles, days)` |
| Gem | `fetch_gem_jobs(board, roles, days)` |
| SuccessFactors | `fetch_successfactors_jobs(search_url, roles, days)` |
| TalentBrew | `fetch_talentbrew_jobs(base_url, roles, days)` |
| Oracle HCM | `fetch_oracle_hcm_jobs(host, site, roles, days)` |
| Taleo | `fetch_taleo_jobs(search_url, roles, days)` |
| Breezy | `fetch_breezy_jobs(board, roles, days)` |
| BambooHR | `fetch_bamboohr_jobs(board, roles, days)` |
| Eightfold | `fetch_eightfold_jobs(base_url, domain, roles, days)` |

If the ATS is not in the table:

1. Check whether an existing scraper already handles it.
2. Find the public JSON endpoint from the live page/DevTools.
3. Copy the closest scraper and keep the same job-dict shape.
4. If there is no public endpoint and the page is a JavaScript shell, mark the
   row `manual` with the reason. Do not scrape HTML that contains no jobs.

Every job needs at minimum:

```python
{
    "job_title": ...,
    "job_id": ...,
    "location": ...,
    "job_url": ...,
    "date_posted": "YYYY-MM-DD",
    "employment_type": ...,   # optional but preferred
    "description": ...,       # optional but preferred
}
```

### Unknown ATS (`ats=unknown`)

- Run the probe first. Many custom career sites embed Workday, Greenhouse,
  Ashby, Lever, or SmartRecruiters.
- If the page is a Phenom/Eightfold front end, search the page source and
  DevTools Network for those board hosts. Use the board URL, not the front end.
- If the probe is blocked by Cloudflare/login, mark `blocked` and ask the user
  for an authenticated URL or DevTools request.
- If no ATS is found, mark `manual`; do not guess an endpoint.

### Register the scraper

Add the module name to `COMPANY_NAMES` in `app/scheduler/jobs.py` with the
canonical display name from the sheet. The scheduler discovers scrapers via
`get_all_scrapers()`; no other registration is needed.

- Only add a custom role list when the company genuinely needs different roles.
  Do not add `Model Engineer` outside xAI.
- If the module already has a display name, keep it unless you also add the old
  name to `COMPANY_ALIASES`; otherwise rows split across two company names.
- For a duplicate board, point both modules at the same canonical display name
  and alias any old name. Do not create duplicate scrapers.
- Do not change an existing scraper's `job_id` format to make IDs prettier.

## Phase 5 — Verify every changed and problem scraper

For each new or changed scraper, and each production problem you touched:

```powershell
python scripts/verify_scraper.py <slug> --days 8 --check-urls 3 `
  --json-out "$run\verify_<slug>.json"
```

Read the JSON, not just the exit code.

| Result | Meaning | Action |
|---|---|---|
| `success` | Jobs, dates in window, URLs 200 | Accept |
| `empty`, `board_check.ok=true`, `total>0` | Live board, no fresh role matches | Accept; record total |
| `empty`, `board_check.total=0` | Board reachable but empty | Confirm manually; report |
| `empty`, `board_check.ok=false` | Wrong endpoint or blocked | Fix; do not accept |
| `partial` | Jobs but errors/URL failures | Inspect `error_lines`/`url_checks`; fix |
| `failure` | Crash or no jobs with errors | Inspect `crash`/`error_lines`; fix |

Additional checks:

- `date_summary.older > 0` — recency filter is leaking old jobs. Confirm
  `postedOn` and the shared Workday helpers.
- `date_summary.missing > 0` — date parsing failed. Fix before accepting.
- `duplicate_job_ids` across roles is expected; the DB upsert dedupes. Duplicates
  within one role are a bug.
- `board_check.total` is total live postings, not AI/DS matches. Use it only to
  prove the board is alive.
- `board_check` is populated for scrapers that expose a module-level `API_URL`
  (the shared Workday wrapper). Older scrapers return `null`; verify manually.

For a new scraper, also run the full role list once:

```powershell
python scripts/verify_scraper.py <slug> --days 8 --full-roles --show-jobs 0 `
  --json-out "$run\verify_<slug>_full.json"
```

Run full-role checks sequentially, never in parallel, to avoid Workday 429s. If
the full run is too slow, keep the smoke result and say so.

At most **3 fix/verify cycles per scraper**. After that, mark it `blocked` with
the exact error and move on.

## Phase 6 — Live career pages and logs

For each new or changed scraper:

1. Open 2–3 `job_url` samples in Chrome (or ask the user if browser control is
   unavailable).
2. Confirm the visible title, location, and posting date match the scraper.
   Workday renders with JavaScript; an empty `<title>` is normal. Compare the
   visible page and URL path.
3. Search the company career site for the same role and compare counts/titles.
   Jobs the site does not show are a bug.
4. Check the local log if it exists:

```powershell
Get-Content -Tail 300 job_tracker.log -ErrorAction SilentlyContinue |
  Select-String -Pattern "<slug>|ERROR|Traceback|429|520"
```

5. Check the deployed logs in **System Logs → API Logs / Dashboard Logs** when
   the local log is absent or the issue is production-only.

Expected 429/520 retries that eventually succeed are not failures; judge the
final result. If a portal needs login, 2FA, or Cloudflare, stop and ask the
user for the authenticated board URL or DevTools request.

## Phase 7 — Tests and cleanup

```powershell
python -m compileall -q app\scrapers\<slug>.py app\scheduler\jobs.py app\scrapers\__init__.py
python -m pytest -q tests/test_new_scrapers.py
```

- If you changed `scripts/job_portal_sheet.py`, `scripts/dashboard_audit.py`, or
  `scripts/verify_scraper.py`, run their tests too.
- Run `python -m pytest -q -m "not api"` when time allows.
- Remove temporary probe/debug scripts from the repo. Keep artifacts in `$run`.
- Review `git diff --stat` and `git diff` before committing. Do not commit
  generated reports, CSVs, logs, probe caches, or credentials.

## Phase 8 — Commit, push, deploy

```powershell
git status --short
git add app/scrapers/<slug>.py app/scheduler/jobs.py app/company_aliases.py tests/ scripts/
git commit -m "Add <Company> scraper and fix dashboard scraper health"
git push
```

- Commit only production changes and tests.
- If the push triggers the deploy workflow, let it run. Check it reached
  production before claiming success.
- If there are no code changes, do not create an empty commit. Report coverage
  and status results.
- After deploy, wait for the next scheduled cycle before re-auditing production.
  New scrapers show `never_run` until then; that is not a failure.

## Phase 9 — Report

```markdown
## Daily Job Portal Report — YYYY-MM-DD

Source: Job Portal tab, <N> rows, <M> usable URLs, <T> with scrape=TRUE.
Coverage: <C> covered (<rate>%), <B> built, <R> registered, <D> duplicate-mapped,
<M> manual, <X> blocked, <U> no URL.
Production: <registered> registered, <success>/<partial>/<empty>/<failure>/
<unavailable>/<interrupted>/<never_run>; problems before → after.

| Row | Company | ATS | Action | Status | Jobs | Board total | Notes |
|---:|---|---|---|---|---:|---:|---|

Verification:
- <slug>: success/empty/partial/failure, dates, URL checks
- Live-page spot checks: <what was compared>

Production fixes:
- <cluster>: <before count> → <after count>, <root cause and change>
- <scraper>: <error> → <fix/result>

Changes:
- <files added/changed>
- Commit <sha> pushed to <branch>; deploy <status>

Sheet updates:
- <path to updates CSV> (not applied) or "applied via <tool>"

Blocked:
- <company>: <exact reason and what the user must provide>

Remaining coverage:
- <count> P1 known-ATS rows, <count> P2 unknown rows, <count> no-URL rows.
```

Use `empty (live board)` for legitimate empty results. Never report `success`
with fabricated counts. If a portal is blocked, say exactly what is needed.

## Fast path (no new portals, no problems)

If coverage is unchanged and production has no partial/failure:

1. Run the full-sheet coverage audit.
2. Run `dashboard_audit.py --status all`.
3. Spot-check any `empty`/`unavailable`/`never_run` scraper.
4. Run the tests.
5. Report. Do not commit unless you changed something.

## Stop conditions

Stop and ask the user when:

- The sheet is unreachable after two attempts.
- The credential file is missing, login fails, or the account is not admin.
- A portal requires login, 2FA, or a browser challenge you cannot pass.
- A board is reachable but returns zero total postings; confirm before calling
  it permanently empty.
- The worktree contains unrelated uncommitted changes.
- A scraper still fails after three fix/verify cycles.
- A production fix would require destructive database changes or a global
  `job_id` relabel.
