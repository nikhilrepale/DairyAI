# DairyAI v435 — admission, sync pacing and measurement

Incremental v434 → v435. No new tables, indexes or migration. The production code
still performs the same milk validation, transactions, finalization checks,
notifications, receipt replay and authorization. The opt-in disposition fields describe the **current attempt**, not the
stored immutable receipt. Without the query flag, existing batch clients receive
the unchanged v434 response shape.

## Why these changes

The 1,000-entry mixed-reader tests reported:

| Metric | A | B | C |
|---|---:|---:|---:|
| Confirmed entries | 1000 | 1000 | 1000 |
| Write HTTP 503 | 21/101 | 8/88 | 1/81 |
| Read HTTP 503 | 4/120 | 1/116 | 1/118 |
| Sync elapsed incl. preflight (s) | 26.1 | 32.3 | 23.2 |
| Write p95 (ms) | 2186.3 | 3540.0 | 2969.2 |
| Successful read p95 (ms) | 1418.9 | 2071.0 | 1507.3 |

These screenshots do not prove each run consisted of new inserts, nor do
rolling Grafana charts equal client-side percentiles. Test C's preflight 502,
a possible reused journal and different chart windows make repeatability
especially important. The app pool sometimes approaches its capacity of
three, whereas Render DB resource screenshots do not establish sustained
exhaustion. Short CPU/IO/lock spikes are still possible.

### Changes

* Bounded per-class waiting queues, foreground priority with a maximum of
  three consecutive foreground grants while background work is eligible,
  round-robin among queued sync tenants, per-tenant queued-sync cap. The
  signed JWT tenant ID is used only for scheduling queued requests. DB-backed
  role, membership, active dairy, PIN and revocation checks remain mandatory.
* Keep the maximum number of active admissions at three, maximum concurrent
  writes at two, maximum concurrent milk syncs at two and one read-reserved
  slot. Reads can use all three. This is application admission, not a physical
  DB connection reservation. Legacy synchronous reports have one active slot;
  report workers still use the existing shared report semaphore. Use one API
  worker; scaling process-local gates horizontally changes the total budget.
* Owner and collector durable outbox: 15-entry milk batches, 1.5–1.8 seconds
  between attempts after successful batches, 0–3 seconds of jitter on
  background reconnect, exponential retry + jitter honoring Retry-After.
  No change to local save or acknowledgement semantics. Single foreground
  non-milk operations remain immediate. Keep IDs on retry and retain failed
  rows for review. This intentionally trades burst speed for fewer collisions.
* Authentication: join user, unique active membership and active dairy into
  one DB round trip. Query staff PIN activation only for old owner tokens
  without a credential-version claim. Do not weaken Argon2, PIN lockout,
  authorization or token invalidation.
* ASGI request monitoring now logs after dependency/session cleanup. New
  phases: summed/max connection hold, commit, explicit rollback, session
  close, password verify and response start. They overlap: do not add or
  subtract separately aggregated percentiles. See per-request logs for
  attribution. Phase histograms include only requests that observed the phase,
  grouped by route to reduce series cardinality. API duration includes response production/cleanup; HTTP client
  measures different boundaries. No raw SQL, token, request body or tenant ID
  is sent to metrics.
* Sync metrics and opt-in responses (`?include_dispositions=true`) report inserted, corrected and replayed
  dispositions; corrected means an accepted new correction operation, including
  a no-change correction that records a receipt. A replay returns the
  original record/receipt semantics; disposition changes to replayed. Owner
  manual batch only has inserted/replayed. Confirmed includes replays.
* Benchmark evidence: all participating accounts/scopes validated before
  writes; HTTP 502/504 retried with bounded backoff. Distinguish preflight,
  primary sync, explicit duplicates, reads, visibility verification and reports.
  Unique request JSONL plus a summary, exact HTTP status counts, successful
  vs all-attempt percentiles, read-route/overlap metrics, and confirmed versus
  newly inserted throughput. With readers, verify final ledger visibility by
  natural key and litres after load, separate from timed workload. --require-fresh
  conservatively fails if any acknowledgement is replayed/unknown (including
  a new insert whose original response was lost).
* Grafana dashboard v435 adds per-class admission, exact-window counter
  increases, sync disposition and timing phases; removes fixed 100 req/s
  scaling in error charts, uses finer API histogram boundaries. Exporter
  samples and rolling rates cannot substitute for the client raw evidence.

## 1. Deploy to isolated staging only

From a clean v434 checkout:

```powershell
git status --short
$patch = "$HOME\Downloads\DairyAI_patch_435_performance_stability.patch"
git apply --check --index $patch
git apply --index $patch
git diff --cached --stat
git commit -m "v435: fair admission, paced sync and trustworthy benchmarks"
```

Push to your **staging** branch and deploy backend and frontend using the existing
workflow. Do not change production deployment just to benchmark. No migration
is introduced. Keep existing deployment migrations as configured. Verify
`/api/version` returns 435 and the PWA reloads its v435 asset cache.

Set staging Render backend environment using these controlled starting values:

```dotenv
DB_POOL_SIZE=3
DB_MAX_OVERFLOW=0
DB_POOL_TIMEOUT=5
API_DB_CONCURRENCY=3
API_READ_RESERVE=1
MILK_SYNC_CONCURRENCY=2
API_ADMISSION_WAIT_SECONDS=3
API_ADMISSION_MAX_WAITERS=16
API_ADMISSION_READ_WAITERS=6
API_ADMISSION_WRITE_WAITERS=3
API_ADMISSION_SYNC_WAITERS=6
API_ADMISSION_REPORT_WAITERS=1
API_ADMISSION_SYNC_TENANT_WAITERS=3
```

Use one Uvicorn worker. Do not change the Render database instance size yet.
The default class waiters sum to 16. If tuning, keep the sum no greater than
the global bound, so one class cannot consume other classes' intended queue
headroom. A 503 still means retryable backpressure, not a lost milk entry.
Temporarily set DAIRYAI_API_LOG_REQUESTS=all on staging when diagnosing a run;
return to errors after capturing evidence.

## 2. Import monitoring

In Grafana: Dashboards → New → Import → upload
`load-tests/monitoring/dairyai-435.json` → select the same Prometheus datasource.
Keep v434 for history. Zoom to the exact run time rather than 6 or 12 hours.
Wait until telemetry exports a baseline before writing, and several samples
after the run. Select staging/single release series (do not aggregate v434 and
v435 histogram buckets). App logs include X-Request-ID for raw response
correlation. Render DB metrics: use the narrowest available time range, collect
CPU, memory and disk usage/activity, and inspect app restarts/errors. Capture
DB lock waits and query/commit stats separately before adding capacity.

## 3. Repeat Test C under controlled conditions

Use your existing valid **staging-only** environment variables: BASE_URL,
PRODUCTION_URL, STAGING_CONFIRM=I_UNDERSTAND. Keep DB verification using its
existing explicit DAIRYAI_ENV=staging, LOAD_TEST_CONFIRM=ISOLATED_STAGING_DATABASE,
DATABASE_URL and PRODUCTION_DATABASE_URL safety gates. Never paste these
credentials into reports or commits.

Warm the service and authenticate the existing synthetic fixture accounts.
Use a new, unused, non-finalized date and distinct journal per run; do not
rerun a journal for throughput comparisons. Example from repo root:

```powershell
python load-tests/scripts/authenticate-fixtures.py
$fixture = "load-tests/config/tenants.local.json"
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
New-Item -ItemType Directory -Force "load-tests/results" | Out-Null
$journal = "load-tests/results/v435-testC-$stamp-journal.json"
$date = Read-Host "Enter an unused synthetic collection date YYYY-MM-DD"
python load-tests/scripts/production-scenarios.py prepare `
  --fixtures $fixture --journal $journal --date $date --days 1 --shifts morning
python load-tests/scripts/production-scenarios.py run `
  --fixtures $fixture --journal $journal --base $env:BASE_URL `
  --batch 15 --spacing 1.5 --start-jitter 0 --readers `
  --read-seconds 60 --read-interval 5 --require-fresh
python load-tests/scripts/production-scenarios.py verify `
  --fixtures $fixture --journal $journal
```

The new summary and JSONL are located alongside the journal. The script
prints their path. Check confirmed 1000, inserted 1000, replayed 0,
failed_or_review 0, read_invalid 0, owner_visibility visible 1000/missing 0/
incorrect_or_duplicate 0, DB persisted 1000/missing 0/incorrect_or_duplicate 0.
Exact status counts and during-sync reads matter more than a coarse graph.
If --require-fresh fails due to replayed confirmations, preserve the journal for
recovery, verify it, and use a new date/journal for a separate throughput run.
Never regenerate IDs for recovery; remove --require-fresh when deliberately
resuming an existing journal.

Also repeat with --start-jitter 3 (new date/journal) to simulate PWA reconnect
and separately test replay via --duplicate (new date/journal; duplicate HTTP
status counts are separate; not comparable to a pure new-entry workload).
Run the existing k6 verification scenario, retaining the previous 500 ms p95
and 0.5% error gate, then smoke, mixed load and endurance before scaling.

## 4. Promotion criteria (proposed, not measured)

* Zero missing/incorrect/duplicate milk entries or notifications; zero
  incorrect owner visibility; no tenant isolation or role regressions.
* Fresh inserts proven and no preflight failure. Compare median of 3 repeats
  with identical fixture size, environment, and settings.
* Sync 503 rate <= 1%; successful mixed read p95 <= 1,000 ms initially,
  while targeting the existing read-only k6 p95 < 500 ms.
* Aim for at least Test C's measured 43.1 confirmed entries/s including
  preflight, but record new-insert throughput with and without preflight;
  new preflight method measures a different boundary, so rerun v434 under
  comparable methodology before drawing exact speedup conclusions.
* Investigate long request holds and password checks with request-level
  phases; don't change pool size, Argon2 parameters, DB writes/indexes or
  financial caching blindly. Redirect heavy work outside DB transactions
  only with transactional correctness verified. No new cache/async worker
  infrastructure or production capacity claims are included in v435.
