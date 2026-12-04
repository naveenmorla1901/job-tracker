# Scraper Repair Run — Saved Brief

This file stores the request that started the scraper repair run and the rules
that must survive across sessions. If the user says "continue", keep repairing
the live dashboard from here — not just the saved queue.

## The request

Run the `/repair-scrapers` workflow: repair the deployed dashboard's failing
scrapers one portal at a time, with local verification, deployment, and
production proof, tracking progress in a local ledger.

- Dashboard: http://170.9.227.112 (admin login required)
- Credentials: `C:\Users\morla\.job_tracker\dashboard.env`
  (read it, never print it, never commit it)
- The Google Sheet (Job Portal tab, `date_updated`, `scrape`) is **out of scope**.

## Rules

1. Claim **one** portal at a time; finish or block it before touching the next.
2. One scraper per commit: the scraper, its test, and `COMPANY_NAMES` only if the
   display name changed.
3. Never mark `fixed` without a deployed commit **and** a production run that
   succeeded after the deploy.
4. Never fabricate jobs, loosen role filters, delete scrapers, remove
   `COMPANY_NAMES`, or globally relabel `job_id`.
5. Do not start the local API, dashboard, or scheduler. Do not disable TLS
   verification. No destructive DB commands or schema changes.
6. Do not read or write the Google Sheet.
7. Keep **7 days** of jobs. The scheduler asks scrapers for 8 days and then
   `filter_jobs_to_window` trims to 7; the extra day is only a boundary buffer.
8. Commit message: `Fix <Company> scraper: <root cause>`.
9. `429_rate_limit` is a shared Workday per-IP limit. Do not chase individual
   portals inside that cluster; convert wasteful scrapers to the shared helper
   (`fetch_workday_board_jobs`) so they stop making needless requests.
10. `worker_crash` / `worker_restart_limit` is pool collateral. Check memory and
    keep `SCRAPER_WORKERS=6`; run the cleanup script before blaming a scraper.

## Current state (2026-12-04)

The ledger is the source of truth:

```powershell
python scripts/scraper_repair_state.py show
python scripts/scraper_repair_state.py next
```

Snapshot at the time of writing:

- Fixed: `x` (xAI moved to SpaceX's SpaceXSI program), `elford` (Greenhouse -> Workable).
- Blocked: `nxp` (Workday maintenance), `ashland` (shared helper deployed, but the
  tenant 429s even the first request from the server IP), and the Workday
  conversions `abercrombie`, `adobe`, `agilent`, `airliquide`, `amerilife`
  (helper deployed; production still throttled).
- Systemic work already landed:
  - `87f6517` one scraper cycle per host (flock).
  - `f176fc0` kill orphaned pool workers before a kick; `cleanup` mode in the
    "Kick scraper cycle" workflow.
  - `99672a9` keeps the SpaceXSI (xAI) program out of the SpaceX scraper.
- Known environment: production logs/processes are only reachable through the
  GitHub Actions workflows (`deploy.yml`, `kick-scrapers.yml`, `diagnose-api.yml`);
  there is no direct SSH from this machine.

## What "continue" means

"Continue" is the standing task, not a one-shot resume:

> Audit the deployed dashboard, find every scraper whose last run did not work
> properly, and repair them one at a time — diagnosis, fix the cause, local
> verification, tests, commit, deploy, production proof — until nothing
> actionable is left.

The ledger is bookkeeping, **not** the list of record. The dashboard audit is the
list of record: a scraper that was fine yesterday can break today, and one that
was blocked yesterday may work now.

Keep looping:

1. `python scripts/dashboard_audit.py --status all --json-out <artifact>.json`
   (the live dashboard is the source of truth).
2. `python scripts/scraper_repair_state.py sync --audit <artifact>.json`
   (adds new problems, reopens regressions, refreshes stale entries).
3. `python scripts/scraper_repair_state.py next` and `claim <slug>`.
4. Follow `.claude/commands/repair-scrapers.md` Phase 3 end to end: evidence,
   root cause, fix, `verify_scraper.py`, focused tests, one-scraper commit,
   push, deploy, production kick, confirm the dashboard status.
5. `finish <slug> --status fixed|blocked|skipped` with the exact evidence.
6. Go back to step 1 after each fix (fresh audit; do not batch several fixes).

Rules of thumb for the recurring loop:

- A `partial` run is still broken: jobs plus errors is not success.
- `429_rate_limit`: the established fix is to stop the scraper making needless
  requests — move it to the shared `fetch_workday_board_jobs` helper so it skips
  out-of-window postings before fetching detail pages. Only mark it `blocked`
  when the tenant throttles even a single request, and re-check it on the next
  audit instead of leaving it parked.
- `worker_crash` / `worker_restart_limit`: run
  `scripts/cleanup_scraper_cycles.sh` and check memory before blaming the
  scraper.
- Do not stop after one portal unless the user asked for "just one" or a stop
  condition applies.
