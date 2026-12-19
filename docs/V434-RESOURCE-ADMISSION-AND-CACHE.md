# DairyAI v434 — resource admission, read caching and mixed workload verification

Incremental release against **v433**. No PostgreSQL migration, new index, new
service, database plan change, financial rule or authentication policy change.

## What changed

* 15 entries per device batch and one in-flight upload per device/scope remain.
  Existing idempotency, partial acknowledgements, version checks and backoff
  remain in place. The owner now durably records acknowledgements and removes
  corresponding queue rows in one IndexedDB transaction. The server receipt
  includes authoritative farmer/date/shift/type identity. A replay that was
  subsequently corrected does not display the old submitted values as current.
* Process-local asynchronous FIFO admission among eligible requests: a bounded
  request budget for API work, with read headroom and a separate milk sync cap,
  before authentication can acquire a database connection. Ordinary non-GET
  operations and heavy legacy reports consume write capacity; the existing
  sequential report job worker also consumes that budget. Health/version stay
  DB-free and outside the gate. Requests which cannot enter within the configured
  wait retain the existing HTTP 503 + Retry-After contract. The per-dairy/user
  429 rate limit is unchanged.
* The budget is **not** a separate physical read pool, a hard connection
  reservation, a CPU-based dynamic scheduler, or tenant round-robin fairness.
  Other processes, multi-session work and DB-side contention can still use
  connections. The following settings assume one Uvicorn process.
* Master reads use a bounded, scoped 60-second IndexedDB freshness window.
  The entry screens can display a stale directory immediately; background refresh
  stores the new directory for the next page opening rather than changing the
  selected farmer beneath an active editor. Bare owner manual milk staging does not invalidate stable master lists or the
  sent-only term summary; confirmation/financial changes invalidate dependent
  data (including customers because its response includes balances).
  Unknown writes conservatively mark cached snapshots dirty. The existing
  IndexedDB database/version, draft/outbox keys and storage limits are preserved.
* Owner home, checking and term-selection views show available cached data
  before targeted revalidation. Cached checking is read-only during refresh.
  The complete selected term/date/farmer snapshot is stored upon successful
  pagination; old read responses cannot replace a newer cache revision.
  Acknowledgement overlays keep accepted rows visible during reconciliation.
  Receipts are a bounded display cache (latest 3,000 per scope), not pending
  writes; the durable queue is never subject to that eviction.
* Entry form no longer waits for the centre summary; that fetch happens when
  the summary is expanded. Pending-day refresh and post-sync reconciliation are
  coalesced (about 1.2 s after completion, at most roughly once per 15 s while
  backlog sync is active, if the relevant page is open). Term input focus/drafts
  and dirty review rows are protected from automatic repaint. Other pages retain
  their existing read/financial behavior. Cache freshness is eventual across
  devices: open/foreground/connectivity and bounded TTL, not continuous polling.
  Financial operations still require the API's authoritative validation.
* New OTLP metrics and local structured log fields distinguish admission wait,
  connection acquisition, SQL execution, connection hold, pool occupancy and
  rejection reasons. No farmer IDs, request payloads, tokens or query strings
  are collected by these metrics. The Grafana import has a new UID, so v429
  remains available for comparison.
* Fixed the seed script's variable ordering and k6 runner tag/legacy summary
  compatibility. Extended journal-based staging workload with simultaneous
  read-only owners.

## Apply

From a clean checkout of v433, save the patch in the project root or reference
its actual downloaded path.

    git status
    git apply --check DairyAI_patch_434_resource_admission_cache.patch
    git apply DairyAI_patch_434_resource_admission_cache.patch
    git diff --stat

Review, commit, push and deploy to the staging API. No Alembic migration is
introduced. Confirm existing deployment migrations are already applied.
Verify `GET /api/version` returns release and pwa_release 434. Open the PWA
online to activate the new service worker, preserving IndexedDB/outbox. Don't
clear site data or uninstall while unsynchronized entries exist.

If earlier troubleshooting already changed the seed script, k6 runner or
summary validator locally, the patch context may differ for those files.
Commit/back up your local changes and use `git apply --check` first; compare
those files separately rather than forcing a failed patch or resetting them.

## Render staging environment

Keep existing database URL, authentication, R2, OTLP and report configuration.
Do not add credentials to Git. Set these explicit test values in Environment
(if a variable already exists, edit it instead of duplicating):

| Variable | v434 starting value |
|---|---:|
| DB_POOL_SIZE | 3 |
| DB_MAX_OVERFLOW | 0 |
| DB_POOL_TIMEOUT | 5 |
| DAIRYAI_THREAD_LIMIT | 8 |
| API_DB_CONCURRENCY | 3 |
| API_READ_RESERVE | 1 |
| MILK_SYNC_CONCURRENCY | 2 |
| API_ADMISSION_WAIT_SECONDS | 1.5 |
| API_ADMISSION_MAX_WAITERS | 16 |
| MILK_SYNC_BURST | 20 |
| MILK_SYNC_INTERVAL_SECONDS | 1 |

Keep one worker, e.g. existing Render uvicorn start command with --workers 1.
Keep existing plans. If single-connection deployment is configured, read reserve
is clamped to zero to preserve write progress. Pool capacity is the normal
connection limit, not overflow. The explicit request budget is capped by pool
size. No need to change the 15-entry frontend batch size for this first test.
Logging may temporarily be set to `DAIRYAI_API_LOG_REQUESTS=all` on staging for
diagnosis; use `errors` for regular operations.

Rollback experiment without reverting code: set MILK_SYNC_CONCURRENCY=1 and
API_ADMISSION_WAIT_SECONDS=0 (v434 still has a shared admission budget, so this
is not the exact old v433 gate). Redeploy, record the change time, repeat with
a new journal/date. Do not increase the pool until acquisition waits and DB
resource metrics demonstrate need. Deploy a fresh test build to change the
frontend batch size; changing the workload script alone changes simulated
clients only.

## Grafana

Import `load-tests/monitoring/dairyai-434.json`, choose your existing
Prometheus data source, use Last 15 minutes and 30s refresh. Use the same
timezone for timestamps, preferably UTC. Existing metrics remain in the
dashboard. New panels:

- Admission wait p95 by class: waiting before application/DB access.
- Rejections by reason: queue_full, busy, wait_timeout, sync_rate_limit,
  pool_timeout, database_unavailable, report_busy.
- Pool acquisition p95: includes actual pool wait **plus** physical connection
  on a cold pool and pre-ping; it is not pure SQL execution or pure pool wait.
- Pool acquisition summed per API request: multiple checkouts may occur.
- Connection hold p95: checkout to checkin, includes work and transaction
  lifetime (not a precise transaction-commit timer).
- Pool occupancy at checkout: samples taken at acquisition, more informative
  for bursts than the existing periodic checked-out gauge. Histogram p95 is
  an estimate, not an exact maximum. Compare to pool capacity.
- Read/write HTTP p95; existing route p95/p99, SQL count/time, sync metrics,
  process RSS and CPU cores remain.

Metrics are exported via the configured OTLP exporter; allow for its export
interval and five-minute rolling PromQL windows. These dashboards are
application metrics: use Render PostgreSQL metrics for actual database CPU,
memory/connections/storage, and Render web-service metrics for instance CPU/RAM.
Jitter, cold starts, login hashing and network delay affect end-to-end k6 timing.
For 0.1 CPU, 0.08 process CPU cores corresponds to ~80% of that allocation,
but a short sampled average can miss a spike.

## Repeatable staging smoke and mixed workload (Windows PowerShell)

Only use the isolated synthetic `dairyai_load` DB and the K6TEST fixture accounts.
Confirm the staging API points to that DB. Keep existing distinct PRODUCTION_URL,
PRODUCTION_DATABASE_URL and other safety variables already configured; do not
point them at the staging URL as a way to bypass a guard. If there is no
production deployment, use the previously configured non-production sentinel
for the safety comparison, never a real unrelated service. Do not run this
against the normal dairyai database or seed again if fixtures already exist.

1. Verify API version: `Invoke-RestMethod "$env:BASE_URL/api/version"`.
   Refresh fixture tokens if expired:
   `python load-tests/scripts/authenticate-fixtures.py`.
2. Read-only verification, one owner per dairy (10 total):

       $env:MAX_VUS = '10'
       $env:VERIFICATION_MODE = 'read'
       $env:DURATION = '5m'
       $env:THINK_TIME_SECONDS = '5'
       .\load-tests\run-load-tests.ps1 -Scenario verification -BaseUrl $env:BASE_URL -TenantConfigPath "load-tests/config/tenants.local.json" -StagingConfirmed

3. Prepare a fresh journal with a previously unused synthetic collection date
   (tomorrow or later, only in staging). This writes a local journal, not DB
   records. Each of 10 dairies has two collectors with 50 farmers each.
   Replace the date if it was used in another trial; the same journal is for
   replay/recovery, not a new throughput test.

       $fixture = "load-tests/config/tenants.local.json"
       $journal = "load-tests/results/v434-b15-c2.json"
       New-Item -ItemType Directory -Force load-tests/results | Out-Null
       $day = (Get-Date).AddDays(1).ToString('yyyy-MM-dd')
       python load-tests/scripts/production-scenarios.py prepare --fixtures $fixture --journal $journal --date $day --days 1 --shifts morning

4. Run mixed workload with 20 uploading devices and 10 read-only owners, reads
   for at least 60 seconds. This **does** insert 1,000 synthetic milk entries
   into the isolated staging DB. It doesn't modify existing non-fixture dairy
   records. Observe Grafana and Render throughout:

       python load-tests/scripts/production-scenarios.py run --fixtures $fixture --journal $journal --base $env:BASE_URL --batch 15 --spacing 0.5 --readers --read-seconds 60 --read-interval 5

   Expected batch count without retries: 20 x ceil(50/15) = 80. The script
   prints real acknowledgements, errors by HTTP status, elapsed sync time
   including preflight, throughput and successful read p95/p99. Overload
   retries are expected to be measured, not artificially counted as successful
   initial requests. `--duplicate` also replays full payloads; run this as
   a separate experiment with a fresh journal, or use the same journal for
   idempotent recovery. `--reports` optionally overlaps real synthetic PDF
   and Excel jobs.

5. Verify persistence directly, with the existing protected staging database
   URL and safeguards (`DAIRYAI_ENV=staging`, `LOAD_TEST_CONFIRM=ISOLATED_STAGING_DATABASE`,
   `DATABASE_URL` external staging URL, distinct `PRODUCTION_DATABASE_URL`).
   The verification transaction is read-only:

       python load-tests/scripts/production-scenarios.py verify --fixtures $fixture --journal $journal

   Expected: 1,000 persisted, zero missing, zero incorrect/duplicate, one
   appropriate notification per collector creation. Do not share fixture JWTs
   or database URLs. Preserve journal for retry if API restarts.

Compare same workload shape on fresh dates: baseline sync=1 with 15, then
sync=2 with 15; try 10/20 only after comparing. If acquisition waits are high
and actual database headroom exists, compare pool=5 separately (set API_DB_CONCURRENCY
accordingly). Use identical duration/readers/spacing and compare successful
writes and end-to-end read latency, queue drainage, errors, DB CPU and memory.
Use p95 1–2 seconds on milk entry and sustained CPU 75–80% as investigation
thresholds, not automatic plan upgrades. No claims of capacity or HA are made
until measured on the staging deployment.

## Local tests and limitations

Run from project root:

    cd backend
    python -m pytest tests -q
    cd ..
    npm install --prefix <temporary-test-deps> --no-save fake-indexeddb@6.2.9
    # Set NODE_PATH to <temporary-test-deps>/node_modules
    node --test frontend/tests/*.cjs frontend/tests/*.js tests/*.cjs

Existing suite: 272 backend tests passed; new focused admission/acquisition
suite: 3 passed. Full JS suites: 130 passed (includes three new IndexedDB
tests, a receipt replay test, and a 100-entry queue scenario). SQLite-based
local tests validate logic, not PostgreSQL or Render capacity. In this
environment the Chromium executable was unavailable, so the existing actual
browser layout scenario could not run. No remote deployment, load, R2 backup
or restore was performed. There are no backup workflow changes.
