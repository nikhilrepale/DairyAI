# DairyAI k6 load tests

This suite calls the current FastAPI routes and keeps synthetic data separate from application code. It does not claim that the proposed Render plan meets these targets; only a controlled staging run can measure that.

## Requirements and safety

- Install Grafana k6 and Python 3.10+; the seed script also needs the backend requirements installed. On Windows, install k6 with `winget install k6 --source winget` (see [Grafana's k6 installation guide](https://grafana.com/docs/k6/latest/set-up/install-k6/)).
- From the repository root, install the backend Python dependencies for seeding with `python -m pip install -r backend/requirements.txt`.
- Use an isolated staging deployment and dedicated test accounts. The runner requires an HTTPS `-BaseUrl`, `-StagingConfirmed`, and `PRODUCTION_URL`; the script and common k6 helper both refuse the configured production URL.
- For one dairy, set `OWNER_TOKEN`, `COLLECTOR_TOKEN`, and (for dashboard scenario) `FARMER_TOKEN` from dedicated test logins. For the 10-dairy target, copy `config/tenants.example.json` to ignored `config/tenants.local.json`, replace sample IDs with all 100 generated farmer IDs per dairy, set two collector JWTs and the farmer JWT for each tenant, and pass `-TenantConfigPath`. The runner rejects configs without 10 unique dairies, two collectors, farmer access, and 100 unique farmer IDs per dairy. It distributes VUs across dairies and alternates the two collector accounts. Login is the actual `POST /api/auth/login` contract (`identifier`, `password`, optional `dairy_code`); `authLogin()` can obtain tokens without logging them. The smoke test exercises successful password login when both `AUTH_IDENTIFIER` and `AUTH_PASSWORD` are set (and `DAIRY_CODE` if needed). Never paste tokens into source or commit them.
- For the single-dairy mode, set `FARMER_IDS` to a JSON array of synthetic IDs, e.g. `[1001,1002,...]`; `FARMER_ID` is required for farmer dashboard reads. Smoke needs at least two IDs, batch sync needs at least `SYNC_ENTRIES`, rush/spike need 25+, and endurance should use all 100 fixture IDs to keep its 2–4 hour writes inside the unique slot window. Use non-finalized collection dates and a clean fixture window.
- Use `TERM_START` and `TERM_END` (YYYY-MM-DD) for read/report windows. Optional: `MAX_VUS` (1..25, defaults to 25), `THINK_TIME_SECONDS` (0.5..10, defaults to 2), `BILLING_PERIOD_ID` (single-dairy) or tenant-specific `billing_period_id`, `SYNC_ENTRIES` (1..100), `REQUEST_TIMEOUT`, `RAMP_DURATION`, and `DURATION` (`2h` or `4h`). Think time and VU caps keep request generation bounded.
- The `reports` scenario requires a finalized period ID. Use the value written to `scripts/fixtures.local.json` as `BILLING_PERIOD_ID` for one dairy, or copy each dairy's value into its tenant's `billing_period_id` field. The dashboard scenario also needs `FARMER_TOKEN` and `FARMER_ID` in single-dairy mode.
- Write scenarios allocate deterministic, unique farmer/date/shift slots per run in a future window sized for the longest supported 4-hour run (up to 9,000 days), separate from seeded history and finalized terms. They do not collide within a run. These dates are synthetic load-test data; clean up the dedicated test database before repeating write-heavy runs so earlier rows cannot conflict.
- A scenario defaults to bounded VU ramps. Do not increase `maxVUs`, durations, or batch size without checking staging capacity and Render/database telemetry.

## Synthetic local fixture

The fixture script accepts a local PostgreSQL `dairyai_load` database or a separate staging PostgreSQL service whose database is named `dairyai_load`. For hosted seeding it requires `DAIRYAI_ENV=staging`, `LOAD_TEST_CONFIRM=ISOLATED_STAGING_DATABASE`, a separate host from `PRODUCTION_DATABASE_URL`, and the explicit staging `DATABASE_URL`. It blocks production's host even if the database name differs. Apply migrations first. For local PostgreSQL:

```powershell
$env:DATABASE_URL = 'postgresql://...@localhost:5432/dairyai_load'
$env:LOAD_TEST_CONFIRM = 'LOCAL_TEST_DATABASE_ONLY'
$env:LOAD_TEST_PASSWORD = 'use-a-dedicated-long-random-password'
python .\load-tests\scripts\seed-test-data.py seed --days 30
```

For the isolated staging database, use its direct Postgres connection string without printing or committing it:

```powershell
$env:DATABASE_URL = '<separate staging PostgreSQL URL for database dairyai_load>'
$env:PRODUCTION_DATABASE_URL = '<production PostgreSQL URL>'
$env:DAIRYAI_ENV = 'staging'
$env:LOAD_TEST_CONFIRM = 'ISOLATED_STAGING_DATABASE'
$env:LOAD_TEST_PASSWORD = 'use-a-dedicated-long-random-password'
python .\load-tests\scripts\seed-test-data.py seed --days 30
```

This creates 10 `K6TESTxx` dairies, 100 synthetic farmers per dairy (1,000 total), two collectors per dairy, one farmer login per dairy, one center per dairy, and two milk rows per farmer per day. It creates synthetic quality/valuation records and a recent finalized billing period using DairyAI's `SettlementService`, so report, PDF and Excel endpoints have representative snapshots. It prints no database URLs or passwords; IDs and synthetic test logins are written to ignored `scripts/fixtures.local.json`, including each tenant's billing period ID. Roles are real and authentication is not bypassed. Use those synthetic accounts to obtain per-dairy tokens via `/api/auth/login` on the staging service, then fill the ignored tenant config. Never point the seeder at the production database. The separate-host and separate-database checks, environment confirmation, and `K6TEST` cleanup scope are deliberate safeguards.

To remove only the prefixed synthetic fixture, point `DATABASE_URL` to the same dedicated test DB, set the matching confirmation variables above, and run:

```powershell
python .\load-tests\scripts\seed-test-data.py cleanup
```

Cleanup matches only `K6TEST` dairy codes and `k6test-*@example.invalid` logins. It does not truncate tables. Keep the test DB disposable; don't load real names, phone numbers, or bank information.

## Run

From the repository root, set staging credentials and IDs in the current PowerShell session, then start with smoke:

```powershell
$env:PRODUCTION_URL = 'https://your-production-host.example'
$env:OWNER_TOKEN = '<staging owner bearer token>'
$env:COLLECTOR_TOKEN = '<staging collector bearer token>'
$env:FARMER_TOKEN = '<staging farmer bearer token>'
$env:FARMER_ID = '101'
$env:BILLING_PERIOD_ID = '123'
$env:FARMER_IDS = '[101,102,103,104,105,106,107,108,109,110,111,112,113,114,115,116,117,118,119,120,121,122,123,124,125]'
$env:BASE_URL = 'https://your-staging-host.example'
./load-tests/run-load-tests.ps1 -Scenario smoke -BaseUrl 'https://your-staging-host.example' -StagingConfirmed
```

Then execute the scenario you need:

```powershell
./load-tests/run-load-tests.ps1 -Scenario rush -BaseUrl $env:BASE_URL -StagingConfirmed
./load-tests/run-load-tests.ps1 -Scenario offline-sync -BaseUrl $env:BASE_URL -StagingConfirmed
./load-tests/run-load-tests.ps1 -Scenario dashboard -BaseUrl $env:BASE_URL -StagingConfirmed
./load-tests/run-load-tests.ps1 -Scenario reports -BaseUrl $env:BASE_URL -StagingConfirmed
./load-tests/run-load-tests.ps1 -Scenario spike -BaseUrl $env:BASE_URL -StagingConfirmed
$env:DURATION = '2h'
./load-tests/run-load-tests.ps1 -Scenario endurance -BaseUrl $env:BASE_URL -StagingConfirmed
```

For the full 10-dairy mapping, add `-TenantConfigPath .\load-tests\config\tenants.local.json` to the selected run command. Each run requires `-BaseUrl`, which must be an HTTPS origin with no path, and an explicit distinct `PRODUCTION_URL`. Run `./load-tests/scripts/validate-k6.ps1` before stress scenarios to initialize each script without sending requests.

The PowerShell launcher writes a k6 summary JSON and raw per-request JSON stream under `load-tests/results/`, then prints percentile and threshold summaries. It can run the local smoke only if you deliberately change the HTTPS gate; do not weaken the default safety gate. k6 reports request rate, latency distributions, failed requests, checks and dropped iterations. `validate-results.py` exits nonzero when a threshold failed.

## Scenarios and actual API coverage

| Scenario | Existing endpoints | Load shape |
| --- | --- | --- |
| `smoke` | `GET /api/v3/collector/offline/bootstrap`, `/api/v2/home`, `/api/v3/owner/workflow/term`, `/farmers/{id}/recent`, `POST /api/v3/collector/collections/batch` twice with the same UUID | 1→2→5 VUs; checks persisted confirmation and idempotent retry |
| `rush` | collector shift progress and batch writes; owner home/register and farmer recent | gradual 1→10→25 VUs; first 20 VUs act as the 20 collectors, last 5 as owners; hold then brief repeat burst |
| `offline-sync` | `POST /api/v3/collector/collections/batch` and `/collections/reconcile` | 1→20 VUs; 25 entries per request by default; repeat same batch to simulate lost response |
| `dashboard` | `/api/v2/home`, `/api/v2/term-board`, owner term/recent, `/api/v3/farmer/dashboard`, summary, bills | 1→25 VUs; up to 20 owners plus 5 farmer accounts |
| `reports` | `/api/v2/billing/preview`, history, reports, optional finalized settlement PDF/XLSX, and concurrent collector writes | up to 5 owner VUs and 20 collector VUs, ramped concurrently (25 total by default) |
| `spike` | collector shift progress and 10-entry batch sync; owner home/register | 2→25 VUs in 10 seconds; simultaneous batches then recovery period; repeated spike |
| `endurance` | collector shift progress and batch sync; owner home/register | 25 VUs for 2h by default (20 collector accounts and 5 owner-only accounts; set 4h for longer run) |

The collector application persists offline rows in IndexedDB, but k6 runs at the HTTP boundary. It exercises the server-side batch/idempotency/reconciliation behavior; it cannot prove browser IndexedDB durability, service-worker behavior, or that a browser preserves unsent local rows during a crash. Those need browser/device tests against the same staging release. Sync uses existing `client_request_id` UUIDs and `reconcile`; conflicting natural-key writes are expected to be returned as conflicts, not silently adopted. Partial row successes are explicit. No business logic is altered to make results pass.

With `-TenantConfigPath`, all 10 dairies are exercised concurrently and each VU receives credentials and farmer IDs scoped to its assigned tenant. Without it, the standard single-dairy environment variables keep the initial smoke setup convenient. A token from one dairy cannot be used to impersonate another.

## Thresholds and reading results

Initial thresholds match the requested engineering targets: overall HTTP failure rate below 1%; checks above 99%; milk batch p95 below 700 ms; normal owner/farmer read p95 below 500 ms; sync p95 below 3 seconds; report p95 below 30 seconds. They are targets for controlled staging, not Render guarantees. Review p50 (`med`), p90, p95, p99, request rate, failures, dropped iterations, and per-API tagged latency together. A passing threshold is not evidence of 2–4 hour stability unless that exact endurance run completed.

The k6 JSON summary does not measure PostgreSQL CPU/memory or SQL timings. Compare run timestamps with Render service metrics and database graphs. Watch API CPU/memory/restarts, Postgres CPU/memory/storage, active connections, pool timeouts, HTTP 4xx/5xx, p95/p99, and query latency. Use PostgreSQL `pg_stat_activity` for current/waiting sessions and `pg_stat_statements` (if enabled) for cumulative query time/rows; enable `log_min_duration_statement` only through a controlled staging setting and reset it after diagnosis. Correlate connection saturation with SQLAlchemy pool checkout/timeout logs and the configured `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, and worker count. The possible pool connections equal `(pool_size + max_overflow) * worker_processes` per API service instance; current defaults are 5+5 per process, so one worker can open up to 10. On a 256 MB database, avoid increasing these values without evidence.

Findings from code inspection: the sync endpoint processes entries sequentially and commits through the existing collection service; partial failures are returned per entry, and `/reconcile` checks request IDs and values. V3 milk rows have unique dairy/request ID and dairy/farmer/date/shift/milk-type constraints plus farmer/day/workflow indexes. Owner workflow register is bounded to at most 100 rows; collector bootstrap is paginated and bounded. The existing engine config defaults to a small 5-connection pool plus 5 overflow per process. These are useful safeguards, but sequential row commits mean large sync batches can accumulate request time and transaction overhead. Optional OTLP instrumentation records aggregate statement durations and DB errors when configured, but does not label SQL statements, count queries, or expose pool-wait histograms. Use staging SQL telemetry to establish whether any N+1 behavior or missing indexes exists before changing schema/pool settings.

## Potential optimizations not implemented

- Keep the current pool defaults until Render connection and query telemetry demonstrates pool wait or exhaustion. On a 256 MB database, increasing connections can add memory pressure without improving throughput.
- If the sequential per-row sync commits miss the 3 second target at representative batch sizes, evaluate transaction/bulk-write changes while preserving per-row conflicts, idempotency, and partial receipts. No write semantics were changed for this test suite.
- PDF and Excel exports are generated synchronously in request handlers. If measured report p95 approaches 30 seconds or competes with collection traffic, evaluate a background export job with the same finalized snapshots and download permissions. No reporting or financial code was changed.
- Enable `DAIRYAI_API_LOG_REQUESTS=all` for request-level logs during a controlled staging run (the default logs server errors only). Optional OTLP export records API histograms and aggregate SQL duration/error metrics when `OTEL_EXPORTER_OTLP_ENDPOINT` and headers are configured. Neither mode exports SQL text, query counts, or connection-pool wait histograms; use Render/Postgres metrics and logs for those signals.

## Render operations checklist

For each run, note the deploy SHA, staging URL, start/end time, scenario, VUs, seed dairy code and test-data window. In Render, open the API service and PostgreSQL instance metrics for that exact interval; capture CPU, memory, restarts, active connections and storage. Inspect application logs for 5xx, timeout, SQLAlchemy pool timeout/invalidations and slow query logs. Compare before, peak and recovery windows. A growing latency tail with low API CPU but saturated database connections/query time points toward database/pool/query limits; high API CPU or memory with healthy database points toward application/report work. Report results with measurements; this repository has no Render credentials/telemetry access, so no infrastructure capacity conclusion is claimed here.

## Validation

Run `python -m py_compile load-tests/scripts/seed-test-data.py load-tests/scripts/validate-results.py` and `.\load-tests\scripts\validate-k6.ps1` to parse and initialize all scenario modules without sending requests. The repository does not bundle k6. Python seed/summary scripts can be syntax-checked with `python -m py_compile`; generated caches are local and ignored. A real smoke run requires an available isolated staging service and test fixture.
