---
description: Repair failing dashboard scrapers one portal at a time
argument-hint: "[optional scraper or company to start with]"
---

# Scraper Repair Run

Work through the deployed dashboard's broken scrapers **one portal at a time**:
pick the worst failure, find the real cause on the live board, patch the Python
scraper, verify it locally, deploy it, confirm it in production, then move to the
next one. Progress is kept in a local ledger so the next run resumes where this
one stopped.

**The Google Sheet is out of scope.** Do not read or update the Job Portal tab,
`date_updated`, or `scrape`. This run only touches scraper code, tests, and the
local repair ledger.

If the user named a scraper or company, start there, but still build the full
queue from the latest dashboard audit so nothing is hidden.

## Mission

The dashboard's **System Logs → Scraper Runs** tab is the source of truth. Every
`failure`, `partial`, `unavailable`, and `interrupted` row is a lead. For each
one, in order:

1. Prove what failed, from the dashboard and the logs.
2. Check the live careers board: did it move, change ATS, change markup, or
   change its JSON schema?
3. Fix the Python scraper for that one portal.
4. Test it locally and compare its output with the live site.
5. Deploy that one change and confirm the deployed scraper now succeeds.
6. Record the outcome in the ledger and pick the next portal.

A run is successful when the open queue fell, every claimed portal was either
fixed with production proof or blocked with an exact reason, and nothing was
marked fixed on faith.

## Credentials

Dashboard credentials live in a local file outside the repo:

`C:\Users\morla\.job_tracker\dashboard.env`

```dotenv
JOB_TRACKER_DASHBOARD_URL=http://170.9.227.112
JOB_TRACKER_DASHBOARD_EMAIL=morla.naveen1901@gmail.com
JOB_TRACKER_DASHBOARD_PASSWORD=<stored in the local file, not in this prompt>
```

Rules:

- Read the file; never print, log, commit, or paste the password.
- Never put the password on a command line. `scripts/dashboard_audit.py` reads
  the file itself.
- If the file is missing, stop and ask the user to recreate it. Do not guess.
- The account must have `role=admin`; System Logs is admin-only.

## Progress ledger

The ledger is local state, not a report. It lives at:

`daily_reports/scraper_repair/ledger.json`

That directory is gitignored, so progress survives between runs without adding
noise to commits. Never edit the JSON by hand; use the helper.

```powershell
# Merge the latest audit: new problems become pending, fixed ones reopen on regression.
python scripts/scraper_repair_state.py sync --audit "$run\dashboard_all.json"

# Show open work, or every entry.
python scripts/scraper_repair_state.py show
python scripts/scraper_repair_state.py show --all

# Pick and claim exactly one portal.
python scripts/scraper_repair_state.py next
python scripts/scraper_repair_state.py claim <slug>

# Record the outcome.
python scripts/scraper_repair_state.py finish <slug> --status fixed `
  --commit <sha> --deployed --verified success `
  --diagnosis "<root cause>" --note "<what changed>"
python scripts/scraper_repair_state.py finish <slug> --status blocked `
  --note "<exact blocker and what the user must provide>"

# Put a blocked/fixed portal back in the queue only with new evidence.
python scripts/scraper_repair_state.py reopen <slug> --note "<new information>"
```

States:

| State | Meaning | Next run |
|---|---|---|
| `pending` | Known problem, not started | Work it |
| `in_progress` | Claimed, not finished | Resume it first |
| `fixed` | Deployed and confirmed in production | Skip unless it regresses |
| `blocked` | Cannot fix without user input or an outage | Skip until re-opened |
| `skipped` | Recovered on its own or out of scope | Skip |

Rules:

- Claim **one** scraper. Do not claim a second until the first is `fixed` or
  `blocked`.
- `next` returns the oldest `in_progress` entry first, then `failure` before
  `unavailable` before `interrupted` before `partial`, then untried before
  retried.
- A `fixed` entry that fails again is reopened automatically by `sync`.
- Never mark `fixed` without a deployed commit and a production run that
  succeeded after the deploy.
- After three claimed attempts, `claim` refuses. Mark it `blocked` with the exact
  error instead of looping forever.
- Keep audit and verification artifacts under
  `daily_reports/scraper_repair/artifacts/<stamp>/`. They are gitignored too.

## Non-negotiable rules

1. **No spreadsheet work.** Do not read or write the Job Portal Google Sheet.
2. **One portal at a time.** Finish or block the claimed scraper before touching
   another one.
3. **Fix the cause, not the symptom.** A retry, a longer timeout, or an empty
   fallback is not a fix when the board moved or the schema changed.
4. **Never fabricate jobs.** A live board with no matching roles is a valid
   `empty` result. Do not invent postings or loosen the role filter to get green.
5. **`partial` is not healthy.** Jobs plus errors is still broken. Fix the error
   or record it as blocked.
6. **One scraper per commit.** Commit only that scraper, its test, and (only if
   the display name changed) `COMPANY_NAMES`. No drive-by refactors.
7. **Test before deploying.** No push without a local verification run and the
   focused tests passing.
8. **Never globally relabel `job_id`.** Cross-company collisions are handled by
   the per-company guard in `app/db/crud.py::upsert_job`. Report a collision
   instead of renaming IDs.
9. **Preserve the Workday safeguards.** Keep the shared 429/5xx/520 retry
   adapter in `app/scrapers/__init__.py` and `postedOn` as the primary recency
   signal in `app/scrapers/workday_utils.py`.
10. **Do not start the local API, dashboard, or scheduler** (`python run.py api`,
    `python run.py dashboard`). Use `verify_scraper.py` and the deployed
    dashboard/API.
11. **Do not disable TLS verification** to get past a certificate error.
12. **No destructive database commands** (`reset_db`, `purge`, `cleanup`) and no
    schema changes.
13. **Do not delete scrapers or remove `COMPANY_NAMES` entries.** If a company
    stopped hiring or merged, mark it blocked and report; let the user decide.
14. **Do not mark `fixed` on faith.** Production proof is required.
15. **Do not commit credentials, audit JSON, CSVs, logs, or the ledger.**

## Phase 0 — Preflight

```powershell
git rev-parse --show-toplevel
git status --short
git pull --ff-only
python -c "import requests, bs4, dateutil, pytest; print('deps ok')"
```

- Repo root must be `C:\projects\job_tracker`. If not, stop.
- If `git status` shows uncommitted changes you did not create, stop and ask.
- Work on `main`. Never force-push.
- Confirm the credential file exists, but do not print its contents.
- Create the artifact directory and prove login:

```powershell
$stamp = Get-Date -Format "yyyy-MM-dd_HHmm"
$run = "daily_reports\scraper_repair\artifacts\$stamp"
New-Item -ItemType Directory -Force $run | Out-Null
python scripts/dashboard_audit.py --summary `
  --json-out "$run\dashboard_before.json"
```

If login fails, stop and report the exact HTTP status. Do not silently fall back
to the public endpoint.

- Load the existing ledger before doing anything else:

```powershell
python scripts/scraper_repair_state.py show
```

If an entry is `in_progress` from a previous run, resume it first. Check whether
its commit was pushed and deployed before redoing the work.

## Phase 1 — Audit the dashboard and build the queue

### 1a. API audit (authoritative)

```powershell
python scripts/dashboard_audit.py --status all --show-errors 8 `
  --json-out "$run\dashboard_all.json" `
  --csv-out "$run\dashboard_all.csv"
python scripts/scraper_repair_state.py sync --audit "$run\dashboard_all.json"
python scripts/scraper_repair_state.py show
```

Read the output:

- `Status counts` — success / partial / empty / failure / unavailable /
  interrupted / never_run.
- `Error clusters` — `429_rate_limit`, `worker_crash`, `worker_restart_limit`,
  `workday_520`, `timeout`, `endpoint_missing`, `tls`, `auth`, `upstream_5xx`,
  `parse`, `connection`.
- `First errors by cluster` — a representative scraper and message.
- `problems` in the JSON — one row per broken scraper with `scraper_name`,
  `company`, `status`, `cluster`, `jobs_added`, `jobs_updated`, `end_time`,
  `error_head`.

Baseline from 2026-12-02, for context only: about 100 failure and 170 partial
rows, mostly `429_rate_limit` (223) and `worker_restart_limit` (43), plus one
dead board (`x`) and one Workday maintenance page. A Workday-wide outage can
inflate 422/500/520 counts for every tenant at once; that is not hundreds of
separate bugs.

### 1b. Dashboard UI (visual confirmation)

Open `http://170.9.227.112/#` in Chrome when browser control is available:

1. Sidebar → **Login**. Use the email and password from the local env file.
2. Confirm the sidebar shows **System Logs** (admin only). If it does not, the
   account is not admin; stop and report.
3. Click **System Logs → Scraper Runs**.
4. Read the status metric cards and the **What each status means** expander.
5. In **Show statuses**, select Failure, Partial, Interrupted, and Unavailable.
6. Find the claimed scraper and open **Error details**. Copy the first lines.
7. Open **Scraper data output** only for that scraper. Do not click "Fetch
   sample JSON for all scrapers" on production.
8. Open **System Info** when `worker_crash`/`worker_restart_limit` is high.
9. Open **API Logs**, **Dashboard Logs**, **Nginx Logs**, or **Postgres Logs**
   only when the API message is truncated or the cause is production-only.
   Search around the run's `end_time`.

If the browser is unavailable, use the API audit and ask the user for the
specific log lines you need.

### 1c. Build the queue

`sync` fills the queue; `next` orders it. Confirm with:

```powershell
python scripts/scraper_repair_state.py show
```

Priority is by severity, then `failure` before `partial`. If the user named a
scraper, `claim` it directly, but only if it is in the ledger.

## Phase 2 — Systemic gate

Before working portal-by-portal, check whether the top cluster is one shared
cause. Fixing 200 scrapers one at a time when Workday is rate-limiting the whole
IP is wasted work.

| Cluster | Action |
|---|---|
| `429_rate_limit` | Shared Workday limit. Confirm `WORKDAY_MAX_CONCURRENCY=2` and `SCRAPER_WORKERS=6`; keep the shared retry adapter. Fix once, deploy, then resume the queue. |
| `worker_crash` / `worker_restart_limit` | Pool collateral. `run_all_scrapers` already restarts the pool up to three times and re-queues unfinished scrapers. Do not chase individual scrapers; check **System Info** for memory pressure and keep the worker count at 6. |
| `workday_520` / `upstream_5xx` | Transient outage. Wait for the next cycle; do not patch scrapers against a maintenance page. |
| `auth` / `403` / Cloudflare | Stop and ask the user for an authenticated board URL or the DevTools request. Never ask for a password in chat. |
| `endpoint_missing` / `parse` / `timeout` / `connection` / `tls` | Per-portal work. Continue to Phase 3. |

If you make a systemic fix, commit it separately, deploy it, and re-audit before
claiming a portal. Do not mix a cluster fix into a scraper commit.

## Phase 3 — Repair one portal

Repeat this phase until the queue is empty, the run budget is spent, or a stop
condition applies.

### 3.1 Claim the portal

```powershell
python scripts/scraper_repair_state.py next
python scripts/scraper_repair_state.py claim <slug>
```

Write down the claim time. If the entry is `in_progress` from an earlier run,
check its `commit` and whether that commit is already on `main` and deployed
before redoing the diagnosis.

### 3.2 Collect the evidence

```powershell
python scripts/dashboard_audit.py --scraper <slug> --status all `
  --show-errors 20 --json-out "$run\<slug>_before.json"
```

Read:

- `status` and `error_head` — the exact failure.
- `jobs_added` / `jobs_updated` — did it return anything at all?
- `end_time` — when it happened.
- `company` — the display name production uses.

If `problems` is empty for this scraper, read `statuses` instead: `success=1`
means the latest run recovered, so verify it locally and do not invent a code
change.

Then, in the dashboard:

1. Open the scraper's **Error details** and copy the first lines.
2. Open **Scraper data output** for that scraper and inspect the sample JSON:
   did it return `{}` because the parser found nothing, or because the board
   returned nothing?
3. If the message is truncated, open **API Logs** and search around `end_time`
   for the scraper name, `Traceback`, `429`, `520`, `404`, or `KeyError`.

If the latest status is already `success` or `empty` with a live board, the
failure was transient. Verify locally, then record `skipped` with the evidence;
do not invent a code change.

If the status is `unavailable` and the live board is in maintenance, record
`blocked` with "ATS maintenance; retry next run" and move to the next portal.
Do not fix code against an outage.

### 3.3 Reproduce locally

```powershell
python scripts/verify_scraper.py <slug> --days 8 --check-urls 3 --show-jobs 3 `
  --json-out "$run\<slug>_repro.json"
```

Read the JSON, not just the exit code:

- `result` — success / partial / empty / failure.
- `error_lines` and `crash` — the same error as production?
- `board_check.ok` and `board_check.total` — is the board alive?
- `date_summary.older` / `date_summary.missing` — recency or date parsing leaks.
- `url_checks` — do sample job URLs resolve?
- `duplicate_job_ids` — duplicates inside one role are a bug.

If it passes locally but fails in production, suspect the pool, rate limits, or
environment before changing code. Record that evidence in the ledger.

### 3.4 Inspect the live board

Find the board URL from the scraper module: `API_URL`, `BASE_URL`, `BOARD`,
`SEARCH_URL`, or the host inside the fetch call. Then:

```powershell
python scripts/probe_board.py <careers_url> `
  --json-out "$run\<slug>_probe.json"
```

Read `status`, `final_url`, `ats`, `slug`, and `workday`:

- **404/410 or a redirect to a different host** — the board moved. Use the new
  URL; for Workday take the exact tenant/host/site from the probe.
- **200 but zero postings** — wrong site slug, wrong locale, or a JavaScript
  shell. Open the page and find the real JSON endpoint in DevTools → Network.
- **200 with postings but the scraper returns none** — the parser or the search
  contract changed; compare the raw response with what the code expects.
- **500/520, or a redirect to `community.workday.com/maintenance-page`** — the
  ATS is down. Stop; do not patch code.

Open the careers page in Chrome and search for a role the scraper should match.
If the site shows postings the scraper misses, that is the bug to fix.

### 3.5 Patch the scraper

Use the shared helpers; do not fork a new HTTP stack.

**Workday**

```python
"""<Company> jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://<tenant>.<host>.myworkdayjobs.com/wday/cxs/<tenant>/<site>/jobs"
BASE_URL = "https://<tenant>.<host>.myworkdayjobs.com/en-US/<site>"


def get_<slug>_jobs(roles, days=7):
    """Return <Company> jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
```

- Workday pods move (`wd1` → `wd5`) and site slugs are case-sensitive.
- Do not add a custom date parser; the shared fetcher prefers `postedOn`.
- Do not add per-scraper retry code; the shared adapter handles 429/520.

**Other ATS boards**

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

For an HTML board whose markup changed (TalentBrew, SuccessFactors, iCIMS),
capture the new page, update the selectors, and add a fixture test. Do not
regex the whole page or scrape a JavaScript shell that contains no jobs.

Every job dict needs at least:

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

Rules:

- Keep the existing `job_id` format. Do not relabel IDs to make them prettier.
- Keep the existing `COMPANY_NAMES` display name unless the company was renamed;
  if it was, add the old name to `COMPANY_ALIASES` so history does not split.
- Add or update one focused test with a saved fixture. No network in tests.
- Do not change unrelated scrapers or shared helpers in this commit.

### 3.6 Verify locally

```powershell
python -m compileall -q app\scrapers\<slug>.py
python -m pytest --noconftest -q tests/test_<slug>.py tests/test_new_scrapers.py
python scripts/verify_scraper.py <slug> --days 8 --check-urls 3 --show-jobs 3 `
  --json-out "$run\<slug>_after.json"
```

Then run the full role list once, sequentially:

```powershell
python scripts/verify_scraper.py <slug> --days 8 --full-roles --show-jobs 0 `
  --json-out "$run\<slug>_full.json"
```

Accept only when:

- `result` is `success`, or `empty` with `board_check.ok=true` and `total>0`.
- `date_summary.older == 0` and `date_summary.missing == 0`.
- `url_checks` samples resolve (or the site itself returns the same error).
- No duplicate job IDs inside a single role.

At most three fix/verify cycles for this portal. After that, record `blocked`
with the exact error.

### 3.7 Confirm visually against the live site

1. Open 2–3 `job_url` samples from the scraper output in Chrome.
2. Confirm the visible title, location, and posting date match the scraper.
   Workday renders with JavaScript; an empty `<title>` is normal, so compare the
   visible page and URL path.
3. Search the company career site for the same role and compare presence and
   count. Jobs the site shows but the scraper misses are a bug.
4. If the site is behind login, 2FA, or Cloudflare, stop and ask the user for an
   authenticated URL or the DevTools request.

Do not deploy until the local output and the live site agree.

### 3.8 Deploy this one portal

```powershell
git status --short
git diff --stat
git add app/scrapers/<slug>.py tests/test_<slug>.py
# add app/scheduler/jobs.py only if COMPANY_NAMES changed
git diff --cached
git commit -m "Fix <Company> scraper: <root cause>"
$env:GIT_SSH_COMMAND = "C:/Windows/System32/OpenSSH/ssh.exe"
git push
```

- One scraper per commit. No unrelated files.
- Let the deploy workflow finish; do not claim success before it does:

```powershell
gh run list --limit 3
gh run watch <run-id> --exit-status
(Invoke-WebRequest -UseBasicParsing http://170.9.227.112/api/health).Content
```

Then confirm the scraper on the deployed host. Prefer a single-scraper kick so
you do not wait for the hourly cycle:

```powershell
gh workflow run kick-scrapers.yml -f mode=columbus -f scraper=<slug>
```

Poll the dashboard until a run newer than the kick finishes:

```powershell
python scripts/dashboard_audit.py --scraper <slug> --status all `
  --show-errors 5 --json-out "$run\<slug>_prod.json"
```

Record `dashboard_summary.last_run` before the kick and stop polling when it
advances. Expected: `success`, or `empty` with a live board. If the kick input
is unavailable, wait for the next scheduled cycle and keep the entry
`in_progress` until it runs.

- If production still fails with the same error, the fix is not done. Iterate
  within the three-cycle limit.
- If production shows a different error, diagnose that error before calling it
  fixed.
- Do not edit the ledger to `fixed` before this step passes.

### 3.9 Record and move on

```powershell
python scripts/scraper_repair_state.py finish <slug> --status fixed `
  --commit <sha> --deployed --verified success `
  --diagnosis "<board moved to wd5 / parser expected old JSON / ...>" `
  --note "<files and behavior changed>"
```

Or:

```powershell
python scripts/scraper_repair_state.py finish <slug> --status blocked `
  --note "<exact error and what the user must provide>"
```

Then `python scripts/scraper_repair_state.py next` and start the next portal.
Do not batch several fixes into one deploy.

## Phase 4 — Report

```markdown
## Scraper Repair Run — YYYY-MM-DD

Dashboard: http://170.9.227.112 (admin login ok)
Queue before: <N> open — <F> failure, <U> unavailable, <I> interrupted, <P> partial.
Queue after: <N> open — <fixed> fixed, <blocked> blocked, <skipped> skipped.

| Scraper | Company | Before | Cause | Fix | Commit | Production |
|---|---|---|---|---|---|---|
| <slug> | <Company> | failure / 404 | board moved to wd5 | updated API_URL/BASE_URL | <sha> | success |

Verification:
- <slug>: smoke + full roles, dates, URL checks, live-page spot checks.

Systemic fixes:
- <cluster>: <before → after>, <root cause and change>.

Blocked:
- <scraper>: <exact reason and what the user must provide>.

Next run:
- <first 5 scrapers from `scraper_repair_state.py show`>.
```

Use `empty (live board)` for legitimate empty results. Never report `success`
with fabricated counts. If a portal is blocked, say exactly what is needed.

## Fast path (no broken scrapers)

If the audit shows no `partial`, `failure`, `unavailable`, or `interrupted`:

1. Run `dashboard_audit.py --status all`.
2. Spot-check any `empty` or `never_run` scraper with `verify_scraper.py`.
3. Run the focused tests.
4. Report. Do not commit unless you changed something.

## Stop conditions

Stop and ask the user when:

- The dashboard is unreachable after two attempts, or login fails.
- The credential file is missing or the account is not admin.
- A portal requires login, 2FA, or a browser challenge you cannot pass.
- A board is reachable but returns zero total postings; confirm before calling
  it permanently empty.
- A company merged or the board is gone; do not delete the scraper or its
  `COMPANY_NAMES` entry without approval.
- A scraper still fails after three fix/verify cycles.
- The worktree contains unrelated uncommitted changes.
- A fix would require a destructive database change or a global `job_id`
  relabel.
- Workday or the ATS is in a wide maintenance window; wait instead of patching.
