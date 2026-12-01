---
description: Daily Job Portal scraper maintenance
argument-hint: "[optional company name or sheet row to focus on]"
---

# Daily Job Portal Scraper Run

You are maintaining scraper coverage for the **Job Portal** tab of the job-tracker
Google Sheet. Run from `C:\projects\job_tracker` in a fresh session. Work
autonomously and iterate until each portal is verified or explicitly blocked.
Stop only for credentials, 2FA, or a real product decision.

If the user passed a company name or row number, focus on that portal but still
check the rest of the `scrape=TRUE` rows for regressions.

## Non-negotiable rules

1. **Only the Job Portal tab is in scope.** Sheet ID
   `1dUaCQlA1YX1aym7dU5_wViy30hC20GV9mQSyPdgYKWg`, `gid=609406052`.
   Never read from or write to another tab.
2. **Only rows with `scrape=TRUE` are in scope.** Do not process `FALSE` rows
   unless the user explicitly asks.
3. **Default to read-only on the sheet.** Do not change `scrape` or
   `date_updated` unless the user explicitly asks and a Sheets write tool is
   available. Otherwise emit an updates CSV and say it was not applied.
4. **Email is out of scope.** Do not read or process email.
5. **Never fabricate jobs.** A live board with no fresh matching roles is a
   valid `empty` result, not a failure to fix by inventing data.
6. **Preserve the Workday safeguards.** Do not remove the shared
   429/5xx/520 retry adapter in `app/scrapers/__init__.py`, and keep
   `postedOn` as the primary recency signal in `app/scrapers/workday_utils.py`.
7. **`Model Engineer` stays only in xAI's role list.** Do not add it to the
   shared roles or to another company.
8. **One canonical company per board.** If two sheet rows point at the same ATS
   tenant/site, map both to one scraper and one canonical display name. Do not
   create duplicate scrapers.
9. **Never globally relabel `job_id`.** Cross-company collisions are handled by
   the per-company guard in `app/db/crud.py::upsert_job`. Document any collision
   that loses a job instead of renaming IDs.
10. **Raw scraper output is not AI/DS relevance.** Scrapers return everything
    the role search matches; the dashboard classifier decides relevance. Do not
    filter a scraper down to AI/DS titles.
11. **Test before committing, remove temporary code, commit and push.**
12. **Do not start the API, dashboard, or scheduler** (`python run.py api`,
    `python run.py dashboard`) as part of this run. They are long-running
    services. Use the verification script instead.

## Phase 0 — Preflight

```powershell
git rev-parse --show-toplevel
git status --short
git pull --ff-only
python -c "import requests, bs4, dateutil, pytest; print('deps ok')"
```

- The repo root must be `C:\projects\job_tracker`. If not, stop.
- If `git status` shows uncommitted changes you did not create, stop and ask the
  user before touching anything.
- If imports fail, install dependencies (`python -m pip install -r requirements.txt`)
  and retry once.
- Work on `main` unless the user says otherwise. Never force-push.

## Phase 1 — Read the Job Portal tab

```powershell
$run = Join-Path $env:TEMP "job_tracker_daily"
New-Item -ItemType Directory -Force $run | Out-Null
$stamp = Get-Date -Format "yyyy-MM-dd"
python scripts/job_portal_sheet.py --scrape true --probe --summary `
  --json-out "$run\portals_$stamp.json" `
  --snapshot "$run\job_portal_$stamp.csv"
```

- `--probe` resolves front-end URLs (Phenom, custom career sites) to the
  underlying ATS and resolves bare Workday tenant hosts via `robots.txt`.
- The tab is edited during the day, so never cache yesterday's row count or
  assume a fixed company list. Use the `row_number` in the JSON for reporting.
- If the fetch fails, retry once after 30 seconds. If it still fails, report the
  exact error and stop.
- Keep all artifacts in `$run`, not in the repo.

## Phase 2 — Build the coverage map

Read `$run\portals_$stamp.json`. For every selected portal determine:

| Check | How |
|---|---|
| Scraper module | `app/scrapers/<slug>.py` exists and exports `get_<slug>_jobs` |
| Registered | `<slug>` is a key in `COMPANY_NAMES` in `app/scheduler/jobs.py` |
| ATS | `portal.ats`; for Workday use `portal.workday.tenant/host/site` |
| Duplicate board | same Workday tenant+host+site, or same Greenhouse/Ashby/Lever board as another row |

Build a table with: row, company, ATS, slug, module?, registered?, action.
Actions are `verify`, `register`, `build`, `map-duplicate`, or `blocked`.

**Coverage wins over ATS detection.** If `<suggested_slug>.py` does not exist,
search `COMPANY_NAMES` for the sheet company name (case-insensitive, ignoring
punctuation/spacing). If exactly one module maps to that display name, use that
module. This is how an existing scraper such as `choa` is found even when its
Phenom front end leaves `ats=unknown`. Only build a new scraper when no module
covers the company.

- If `ats` is `unknown` **and no module covers the company**, inspect the
  official page in Chrome (see Phase 5). Do not guess an endpoint and do not
  scrape a JavaScript shell.
- The sheet URL can be stale about the Workday pod. Trust the `--probe` result
  (`workday.host`/`workday.site`), not the URL in the cell. For example, a sheet
  URL on `wd1` may actually live on `wd5`, and a bare tenant host may resolve to
  a different pod.
- If the official URL is a Phenom/Eightfold front end, find the underlying ATS
  from the page source or DevTools Network (filter for
  `myworkdayjobs.com`, `greenhouse.io`, `ashbyhq.com`, `lever.co`,
  `smartrecruiters.com`). Use the board URL, not the front end.

## Phase 3 — Implement missing or broken coverage

### Workday (most common)

Create `app/scrapers/<slug>.py`:

```python
"""<Company> jobs from its Workday board."""
from app.scrapers.workday_utils import fetch_workday_board_jobs

API_URL = "https://<tenant>.<host>.myworkdayjobs.com/wday/cxs/<tenant>/<site>/jobs"
BASE_URL = "https://<tenant>.<host>.myworkdayjobs.com/en-US/<site>"


def get_<slug>_jobs(roles, days=7):
    """Return <Company> jobs posted in the last `days` days, grouped by role."""
    return fetch_workday_board_jobs(API_URL, BASE_URL, roles, days)
```

Rules:

- Use the exact tenant/host/site from `--probe`. Workday site slugs are
  case-sensitive in URLs even when the API accepts a variant.
- Do not add a custom date parser. The shared fetcher already prefers
  `postedOn`, falls back to JSON-LD `datePosted`, and drops stale postings.
- Do not add per-scraper retry code. The shared adapter handles 429/520.
- If the board uses a non-default country/location facet, copy the pattern from
  a recent scraper that needs it; otherwise keep `appliedFacets` empty.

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

If the ATS is not listed, copy the closest existing scraper and keep the same
job-dict shape. Every job needs at minimum:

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

### Register the scraper

Add the module name to `COMPANY_NAMES` in `app/scheduler/jobs.py` with the
canonical display name from the sheet. The scheduler discovers scrapers
automatically via `get_all_scrapers()`; no other registration is needed.

- Only add the scraper to `companies_with_custom_roles` if it genuinely needs a
  role list different from the default 22. Do not add `Model Engineer` there.
- If the module already has a display name, keep it unless you also add the old
  name to `COMPANY_ALIASES`; otherwise existing rows split across two company
  names.
- For a duplicate board, point both module names at the same canonical display
  name. If rows already exist under the old name, add the alias to
  `app/company_aliases.py::COMPANY_ALIASES` so startup can heal them.
- Do not change an existing scraper's `job_id` format just to make IDs prettier.

## Phase 4 — Verify every selected portal

For each new or changed scraper, and for every already-covered portal as a
regression check:

```powershell
python scripts/verify_scraper.py <slug> --days 8 --check-urls 3 `
  --json-out "$run\verify_<slug>.json"
```

Read the JSON, not just the exit code.

| Result | Meaning | Action |
|---|---|---|
| `success` | Jobs returned, dates in window, URLs 200 | Accept |
| `empty`, `board_check.ok=true`, `board_check.total>0` | Live board, no fresh role matches | Accept; record board total; do not invent jobs |
| `empty`, `board_check.total=0` | Board reachable but empty | Verify the site manually; if truly empty, report as "empty board — needs confirmation" |
| `empty`, `board_check.ok=false` | Endpoint/site wrong or blocked | Fix the endpoint; do not mark verified |
| `partial` | Jobs returned but errors or all URL checks failed | Inspect `error_lines` and `url_checks`; fix |
| `failure` | Crash or no jobs with errors | Inspect `crash`, `error_lines`; fix |

Additional checks:

- `date_summary.older > 0` means the recency filter is leaking old jobs. Check
  that the scraper uses `postedOn` and the shared Workday helpers.
- `date_summary.missing > 0` means date parsing failed. Fix before accepting.
- `duplicate_job_ids` across roles is expected: the same posting matches
  multiple role searches and the DB upsert dedupes it. Duplicates within one
  role are a bug.
- `board_check.total` is the total live postings on the board, not the number
  of AI/DS matches. Use it only to prove the board is alive. It is populated
  for scrapers that expose a module-level `API_URL` (the shared Workday
  wrapper); older scrapers return `null`, so verify those manually.
- At most **3 fix/verify cycles per scraper**. After that, mark it `blocked`
  with the exact error and move on.

For a new scraper, also run the full role list once:

```powershell
python scripts/verify_scraper.py <slug> --days 8 --full-roles --show-jobs 0 `
  --json-out "$run\verify_<slug>_full.json"
```

Run full-role checks sequentially, never in parallel, to avoid Workday rate
limits. If the full run is too slow or rate-limited, keep the smoke-role result
and say so in the report.

## Phase 5 — Check live career pages and logs

For each new or changed scraper:

1. Open 2–3 `job_url` samples in Chrome (or ask the user to open them if
   Chrome control is unavailable).
2. Confirm the visible title, location, and posting date match the scraper
   output. Workday pages render with JavaScript, so an empty `<title>` is
   normal; compare the visible page and URL path instead.
3. Search the company career site for the same role and compare the result
   count/titles. A scraper returning jobs the site does not show is a bug.
4. Check the logs:

```powershell
Get-Content -Tail 300 job_tracker.log -ErrorAction SilentlyContinue |
  Select-String -Pattern "<slug>|ERROR|Traceback|429|520"
```

- Expected 429/520 retries that eventually succeed are not failures; judge the
  final result.
- If the log file does not exist, say so and rely on `verify_scraper` output.
- If a portal needs login, 2FA, or a Cloudflare challenge, stop and ask the
  user to open Chrome and provide the authenticated board URL or the JSON
  request from DevTools. Never ask for a password in chat and never hardcode
  credentials.

## Phase 6 — Tests and cleanup

```powershell
python -m compileall -q app\scrapers\<slug>.py app\scheduler\jobs.py
python -m pytest -q tests/test_new_scrapers.py
```

- If you changed `scripts/job_portal_sheet.py` or `scripts/verify_scraper.py`,
  run their tests too.
- Run `python -m pytest -q -m "not api"` when time allows.
- Remove any temporary probe/debug scripts from the repo. Keep artifacts in
  `$run`.
- Review `git diff --stat` and `git diff` before committing. Do not commit
  generated reports, CSVs, logs, or credentials.

## Phase 7 — Commit and push

```powershell
git status --short
git add app/scrapers/<slug>.py app/scheduler/jobs.py app/company_aliases.py tests/
git commit -m "Add <Company> scraper from Job Portal sheet"
git push
```

- Commit only the production changes and tests. Do not commit `$run` artifacts.
- If the push triggers a deploy workflow, let it run; do not manually deploy
  unless the user asks.
- If there are no code changes, do not create an empty commit. Report "no new
  portals" and the verification results.

## Phase 8 — Report

Return a concise report in this shape:

```markdown
## Daily Job Portal Report — YYYY-MM-DD

Source: Job Portal tab, <N> rows, <M> with scrape=TRUE.
Coverage: <C> covered, <B> built, <R> registered, <D> duplicate-mapped, <X> blocked.

| Row | Company | ATS | Action | Status | Jobs | Board total | Notes |
|---:|---|---|---|---|---:|---:|---|
| 1724 | ... | Workday | verify | success | 13 | 240 | ... |

Verification:
- <slug>: success/empty/partial/failure, date summary, URL checks
- Live-page spot checks: <what was compared>

Changes:
- <files added/changed>
- Commit <sha> pushed to <branch>

Sheet updates:
- <path to sheet_updates.csv> (not applied) or "applied via <tool>"

Blocked:
- <company>: <exact reason and what the user must provide>
```

Use `empty (live board)` for legitimate empty results, never "success" with
fabricated counts. If a portal is blocked, say exactly what is needed (Chrome
session, authenticated URL, credentials via environment variable, etc.).

## Fast path (no new portals)

If every `scrape=TRUE` row already has a registered scraper:

1. Run `verify_scraper.py` for all selected portals with the smoke roles.
2. Spot-check any scraper that returns `empty`, `partial`, or `failure`.
3. Run the tests.
4. Report. Do not commit unless you changed something.

## Stop conditions

Stop and ask the user when:

- The sheet is unreachable after two attempts.
- A portal requires login, 2FA, or a browser challenge you cannot pass.
- A board is reachable but returns zero total postings; confirm with the user
  before declaring it permanently empty.
- The worktree contains unrelated uncommitted changes.
- A scraper still fails after three fix/verify cycles.
