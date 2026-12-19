# DairyAI v436 — reliable saving and realistic workload

Incremental patch on v435. No schema, index, migration, pool, admission-limit
or instance-size change. Keep the existing one-worker deployment, normal pool
3, overflow 0, active milk sync 2, one read-reserved admission, and 15-entry
batch policy. Do not increase these based on a single short synthetic burst.

## Rationale

v435's fresh Test C confirmed all 1,000 new inserts and owner visibility,
with zero invalid reads, 120 successful reads and 23 sync HTTP 503 responses
out of 103 attempts. Successful sync p95 was 2.724 s; successful read p95 was
1.546 s (during sync 1.806 s). The prior v434 C did not prove fresh inserts,
and the new preflight measures a different time boundary. No apples-to-apples
speedup or production capacity claim is possible. The Render charts did not
show sustained database CPU/memory exhaustion at the observed resolution.

The priority is no lost entry even when admission returns 503. A healthy
application may defer writes instead of overwhelming the server.

## Local save and retry contract

* Save milk entries and cattle-feed sales to the existing account/center-scoped
  IndexedDB outbox first. A local receipt is not a server acknowledgement.
  The collector can move to the next farmer without seeing a raw 503.
  Owner milk saves remain local-first; existing owner feed submission can
  await the first flush, with a neutral local-save result if still pending.
* Network/timeout, 408, 425, 429 and 5xx: retain the exact payload and original
  UUID/idempotency key, persist retry count and next-attempt time. Exponential
  delay starts around 2 s, doubles to 5 minutes plus jitter, and respects a
  longer Retry-After. No terminal retry limit for temporary failures. Reopen
  v435 rows specifically marked retry_exhausted; do not reopen real conflicts.
* Retry while the application can run, and resume on reconnect, focus or
  reopening. Milk and feed use independent timers but share the collector
  sync lock. No busy-loop, no extra workers. Offline saves still require
  working local storage; a local write error must not claim success.
* 401/403 at request level: retain queued rows, pause sending and offer
  PIN reauthentication / permission review. Item-level access conflicts,
  validation failures and finalized/stale entries are retained for review.
* Remove only positively acknowledged items; retry unresolved items even
  when a previous request partially succeeded. Milk uses the existing
  scoped client_request_id and correction receipt/version semantics. Feed
  uses the existing scoped idempotency key/fingerprint and transactional
  stock, financial and notification changes. No new idempotency scheme or
  global automatic POST retry. Other financial actions (bill finalization,
  advances, approval and notification dispatch) are not blindly replayed.
* App restarts preserve the queue provided the browser retains its site data.
  PWA background scheduling is not guaranteed when the OS suspends an app;
  clearing browser data, uninstalling, storage eviction or device loss can
  destroy unacknowledged entries. Do not label local-only data server-saved.
  Database notification/outbox idempotency does not prove exactly-once push
  delivery by an external provider.

## 1. Deploy to isolated staging from clean v435

```powershell
git status --short
$patch = "$HOME\Downloads\DairyAI_patch_436_reliable_sync_mixed_workload.patch"
git apply --check --index $patch
git apply --index $patch
git diff --cached --stat
git commit -m "v436: durable retry and paced mixed load"
```

Push the staging branch using your existing deployment workflow. Deploy
backend and frontend together, verify /api/version and the PWA label show 436.
Reload/update the PWA normally; never clear site data with pending entries.
No new Alembic migration or environment variable. Reuse the v435 Grafana
dashboard (its metrics schema is unchanged), filter to the actual staging
instance/run and zoom to the precise timestamps. Keep the existing previous
release dashboards for comparisons.

## 2. Practical staging test — 10 minutes

Use the same staging-only environment values and safety gates described in
docs/v435-performance-rollout.md: BASE_URL, PRODUCTION_URL,
STAGING_CONFIRM=I_UNDERSTAND; for verification DAIRYAI_ENV=staging,
LOAD_TEST_CONFIRM=ISOLATED_STAGING_DATABASE, DATABASE_URL and
PRODUCTION_DATABASE_URL. Never expose fixture tokens or database credentials.
Warm up before the test. These commands use a new unused, non-finalized
synthetic collection date (today or future; never production accounts).

```powershell
python load-tests/scripts/authenticate-fixtures.py
if ($LASTEXITCODE -ne 0) { throw "Authentication failed" }
$fixture = "load-tests/config/tenants.local.json"
New-Item -ItemType Directory -Force "load-tests/results" | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$journal = "load-tests/results/v436-mixed-$stamp-journal.json"
$date = Read-Host "Enter an unused synthetic date YYYY-MM-DD"
python load-tests/scripts/production-scenarios.py prepare `
  --fixtures $fixture --journal $journal --date $date `
  --days 1 --shifts morning --entries-per-dairy 10
if ($LASTEXITCODE -ne 0 -or !(Test-Path $journal)) { throw "Journal preparation failed" }
python load-tests/scripts/production-scenarios.py run `
  --fixtures $fixture --journal $journal --base $env:BASE_URL `
  --batch 1 --spacing 1.5 --paced-seconds 600 `
  --readers --read-seconds 600 --read-interval 15 `
  --farmer-readers --farmer-interval 60 --require-fresh
python load-tests/scripts/production-scenarios.py verify `
  --fixtures $fixture --journal $journal
```

For current 10-dairy fixtures this is 100 fresh milk entries distributed
over ten minutes by 20 device loops, ten owner read loops (alternating
pending and ledger queries) and ten genuine farmer read loops (alternating
dashboard and bill history). There is independent device phase jitter.
This models 40 distinct fixture sessions, not 100 distinct users. To model
70 real farmer accounts, seed and authenticate those extra distinct accounts
in staging first. Do not count multiple loops using the same token as
more users. The script preserves original burst mode when paced-seconds=0.

For a two-hour collection window, repeat with a **fresh date and journal**,
--entries-per-dairy 100, --paced-seconds 7200 and --read-seconds 7200.
This plans 1,000 writes gradually; upload throughput in this paced test is
deliberately limited by the offered schedule, not a server capacity measure.
Use batch 15 with --start-jitter 3 (no paced-seconds) separately to test a
reconnect backlog. Use --duplicate on a separate fresh journal to retransmit
identical keys and compare acknowledged IDs. The test tool has a bounded
retry budget and may exit nonzero; the PWA does not abandon pending transient
failures. For recovery, reuse the existing journal without --require-fresh;
do not generate replacement UUIDs.

Proposed initial acceptance goals, not measured on Render: no missing,
incorrect or duplicate rows; no invalid read responses; zero final failed
writes; all owner visibility and DB verification counts match; no erroneous
UI save failure on a transient response; successful read p95 under 1 s and
503 attempts ideally below 1% under the realistic workload. Compare three
runs under identical settings. Record owner and farmer status separately
and during-sync owner read latency. Assess reads and login separately;
bill-generation/report peaks and feed-heavy days deserve separate scenarios.

## 3. Real phone / browser fault-recovery checks

On staging, with real synthetic collector and owner accounts:

1. Open the app online; load master data. Disable network, enter milk for
   several farmers and one feed sale. The entry should be saved locally and
   allow the user to continue. Close/reopen without clearing storage; confirm
   pending entries and drafts survive.
2. Reconnect. Confirm pending entries become server-confirmed automatically.
   On staging use a browser fault proxy/test setup to return HTTP 503, then
   restore the server; check request IDs/payloads remain identical and no raw
   503 message is shown as a failed save.
3. Simulate a response lost after the server commits. Retry the original ID;
   verify one milk collection, one associated notice, and for feed one sale
   and one stock/ledger impact. Check the owner sees the entry.
4. Expire the token; verify the app retains entries, asks for PIN, and
   resumes with the same account after reauthentication. Test a real
   finalized-period/stale correction conflict; verify it remains reviewable.
5. Compare evidence and server logs (X-Request-ID), verify DB counts and
   monitor PostgreSQL CPU/memory/disk and API read p95 in the exact run interval.
   Do not clear the queue or deploy production solely to test.

Automated checks use local backend integration tests (SQLite with real
transactions/routes), the actual JS outbox functions with fake IndexedDB,
and a mocked HTTP origin for the paced load harness. These complement,
not replace, the Render and physical-PWA checks above.
