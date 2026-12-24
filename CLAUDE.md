# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Start API server (port 8001)
python run.py api

# Start Streamlit dashboard (port 8501)
python run.py dashboard

# Database management
python run.py reset_db       # DESTRUCTIVE: wipes all data
python run.py update_db      # Run schema migrations
python run.py purge          # Delete records older than 7 days
python run.py cleanup        # Remove duplicates and fix issues

# Utilities
python run.py create_admin EMAIL PASSWORD
python run.py free           # Free port 8000 if occupied

# Run tests
pytest                        # All tests
pytest tests/test_api.py     # Single file
pytest -m api                # By marker (api, scrapers, integration, unit)
pytest -m "not api"          # Exclude marker

# Alembic migrations
alembic upgrade head
alembic revision --autogenerate -m "description"
```

**Environment**: copy `.env` with `DATABASE_URL=postgresql://postgres:YOUR_DB_PASSWORD@localhost/job_tracker`. Tests use `ENVIRONMENT=test` and SQLite by default (`DATABASE_URL` in `pytest.ini`).

## Daily Job Portal Maintenance

Run `/daily-job-portals` in a fresh session, or paste
`.claude/commands/daily-job-portals.md`. It reads only the Job Portal tab,
inventories every portal (`scrape=TRUE` first), audits the deployed dashboard's
scraper statuses, and adds or updates scraper coverage.

Run `/repair-scrapers` for dashboard-only repair. It skips the sheet, works one
failed portal at a time from diagnosis through deploy, and stores progress in
`daily_reports/scraper_repair/ledger.json` (local, gitignored) so the next run
resumes.

When the user says **"continue"** (or asks to resume the scraper repair run),
read `docs/scraper_repair/ORIGINAL_PROMPT.md` and follow its "What 'continue'
means" loop: re-audit the deployed dashboard, then fix the failing scrapers one
at a time through deploy and production proof. The ledger is bookkeeping only —
the fresh audit is the list of record.

Helper commands:

```bash
python scripts/job_portal_sheet.py --scrape all --coverage --probe --summary
python scripts/dashboard_audit.py --summary
python scripts/verify_scraper.py <slug> --days 8 --check-urls 3
python scripts/probe_board.py <careers-url>
python scripts/scraper_repair_state.py show
python scripts/run_one_scraper.py <slug> --dry-run
```

Dashboard credentials are read from `~/.job_tracker/dashboard.env`; never
commit that file.

## Architecture

Four main layers:

### 1. FastAPI Backend (`main.py`, `app/api/`)
- Entry point: `main.py` — registers routers, CORS, rate limiter, startup scheduler
- Routers: `app/api/endpoints/jobs.py`, `stats.py`, `health.py`, `auth/routes.py`, `user_jobs.py`
- Middleware: `app/api/middleware/rate_limiter.py` (5 req/min auth, 60 req/min general)
- Auth: JWT via `python-jose`, bcrypt passwords in `app/auth/`

### 2. Streamlit Dashboard (`dashboard.py`, `dashboard_components/`)
- Entry: `dashboard.py` — page routing via `st.sidebar`
- Pages: `dashboard_components/jobs_page.py` (all jobs), `ai_jobs_page.py` (DS/ML filtered), `app/dashboard/logs.py`, `app/dashboard/admin.py`
- Connects to API at `JOB_TRACKER_API_URL` env var (defaults to `http://localhost:8001/api`)

### 3. Scrapers (`app/scrapers/`)
- **150+ scrapers**, one file per company (e.g. `app/scrapers/salesforce.py`)
- Each exposes `get_{company}_jobs(roles, days)` returning `Dict[role_name, List[job_dict]]`
- `BaseScraper` in `app/scrapers/base.py` provides helpers; scrapers mostly use `requests`/`aiohttp` directly against company career APIs
- `app/scrapers/__init__.py` exports `get_all_scrapers()` — discovers scrapers by listing the module

### 4. Scheduler (`app/scheduler/jobs.py`)
- Uses APScheduler `BackgroundScheduler` (UTC)
- Weekdays America/New_York via `run_all_scrapers()`: all scrapers at 04:00 and 13:00 (`WORKDAY_SCHEDULE_HOURS`), non-Workday only at 07:00 and 10:00; an overrunning cycle skips the next trigger
- `run_all_scrapers` fans scrapers out to a spawn-based process pool (`SCRAPER_WORKERS`, default 10); each worker runs `fetch_scraper_output(name)` (no DB access) and the parent writes results one at a time with `record_scraper_result()`
- Run status comes from `classify_run()`: success / partial / empty / skipped / failure, based on jobs returned, error lines the scraper printed, and Workday requests never sent because no proxy was free
- `COMPANY_NAMES` dict maps module name → display name used when writing to DB
- Workday boards (`is_workday_scraper()`) search 7 broad role queries (`WORKDAY_ROLE_QUERIES`: Data Scientist, ML Engineer, AI Engineer, AI Researcher, Generative AI, LLM Engineer, MLOps Engineer) instead of the 22-role default; Workday caps each search at 20 hits and throttles hard. Other boards keep their full role lists.
- Workday detail pages already stored in the DB are served from a local cache (`known_jobs`), so only new postings spend proxy requests; `upsert_job()` preserves an existing description when the cached page carries no body.
- Every Workday request gets browser-style headers at the adapter (`browser_headers_for_workday`: current Chrome user agent `WORKDAY_USER_AGENT`, JSON Accept, Origin and the board's Referer); Workday's edge refuses old agents with no Origin. Requests from a single address (direct, or one proxy) are spaced `WORKDAY_DIRECT_GAP_SECONDS` (default 5) apart across all workers. Workday requests never get urllib3's quick 429 retry; a 429 rests that board for `WORKDAY_429_COOLDOWN_SECONDS` or Retry-After, whichever is longer.
- **Workday lane** (`app/workday_lane.py`, `scripts/job-tracker-workday-lane.service`): visits one Workday board at a time all day, 2 of the 7 role searches per visit (rotating), requests 30 s apart, resting 10-60 min after a 429. While its state file (`~/.job_tracker/workday_lane.json`) is fresh, cycles skip Workday boards; `python -m app.workday_lane --status` shows how it's going.
- Workday proxies rotate round-robin; a 429 parks that IP for that board's host only (60s doubling to 300s). If 3 different boards refuse one IP with no success in between, it is parked for all boards (shared by all workers). A request waits for the next free proxy instead of falling back to direct egress, which Workday also throttles; if none frees up it is counted as skipped, not reported as a 429. A read timeout rotates to the next proxy. `scripts/probe_workday_proxies.py` measures per-proxy recovery.
- `app/scrapers/__init__.py` mounts HTTP retries (429/5xx/timeouts) on every https request the scrapers make, plus a default 5s connect / 20s read timeout and proxy rotation for Workday
- `app/scrapers/ats_boards.py` has shared fetchers for public job-board APIs (Ashby, Greenhouse)

### Database (`app/db/`)
- SQLAlchemy ORM; PostgreSQL in prod, SQLite in tests
- Models: `Job`, `Role`, `ScraperRun`, `User`, `UserJob` (all in `app/db/models.py`)
- `Job` deduplicated on `(job_id, company)` unique constraint
- `app/db/crud.py`: `upsert_jobs()`, `mark_inactive_jobs()` — core write path
- Alembic handles schema migrations; `python run.py update_db` wraps it

## Adding a New Scraper

1. Create `app/scrapers/{company}.py` with function `get_{company}_jobs(roles, days) -> Dict[str, List[dict]]`
2. Each job dict needs at minimum: `job_id`, `job_title`, `job_url`, `location`, `date_posted`
3. Add company to `COMPANY_NAMES` in `app/scheduler/jobs.py`
4. The scheduler auto-discovers it via `get_all_scrapers()` — no registration needed

## Key Config

- `app/config.py`: reads `.env`, sets `SQLALCHEMY_DATABASE_URL`, `ENVIRONMENT`
- `ENVIRONMENT=test` skips DB init and scheduler startup in `main.py`
- API always binds port **8001** (not 8000); dashboard binds **8501**
