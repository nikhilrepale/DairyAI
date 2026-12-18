# DairyAI v429 — staged production-readiness patch

## Scope and source

Base: actual supplied `local-import (2).zip` (v423 source) plus patches 424, 425, 426, 427, 428, applied in order using `git apply --check`. The latest archive did not contain a Render blueprint or a .github/workflows directory. The historical database dumps and local database files were not used to run tests or included in this patch. **No production systems were accessed.** Keep using the existing Render plans until staging measurements justify a change.

### Assessment before changes

| Area | v428 observation | v429 action |
|---|---|---|
| Roles and authentication | JWT with server membership, collector center and farmer-link checks; credential version enforcement; role shells cached by PWA. | Preserve policies; no test login pings. |
| Collector | Already has IndexedDB v2 stores meta/snapshots/drafts/pending/feed_pending, scope dairy:user:center, offline directory and local roll search, transaction-complete saves, CSV recovery, natural key and request UUID constraints. | Reuse stores; add optional metadata, atomic acknowledgement, immutable attempted requests, single-tab/device lease and timed retry. No DB reset or new IndexedDB schema needed. |
| Collector API | /api/v3/collector/collections/batch and /reconcile exist. Previously 50-item client chunks, per-record commits/redundant access + finalized checks, correction retry depended on heuristic reconcile, sync flag set after async queue read. | 15-item new clients; set-based reads, multi-row create/notification/outbox inserts, one commit, correction version lock/savepoints, exact correction receipt, 429/503 backpressure. Legacy max 100 remains accepted. |
| Owner | Already has user/device-scoped IDB outbox; manual entries used one POST /api/v3/owner/workflow/manual per row and awaited network when online. Scope/read-cache invalidation protects pending writes. | New batch adapter with same checking/audit semantics, bulk lookup, local-first response, retry timer. Legacy single route stays. Offline only for previously cached farmer/center, not every historical financial operation. |
| DB | Default pool 5 + 5 overflow, pre-ping/recycle already present. Milk composite indexes including farmer/date, dairy/day, delivery workflow, pending-only plus unique UUID and natural key. Prior patches had optimized settlement query batching and ledger posting. | Default 3 + zero overflow; short pool/connect timeouts; one shared lock coordinated with existing finalization; grouped old /api/dashboard balances. No new secondary indexes. |
| Reports | Existing production Marathi PDF and bank/settlement/payroll XLSX builders; synchronous handlers; some PDF handlers already rollback before rendering. Bank export has real audit and remittance side effects. | Durable bounded job queue uses the same builders; encrypted outputs in existing DB storage, short lifetime. Old endpoints retained but one report slot. Bank export audit + output same commit. |
| Monitoring | Existing request/SQL timing, OTLP Grafana dashboards, process RSS/CPU and pool checked-out, k6 seed/auth workflows. | Sync counters/queue telemetry piggybacked on existing POSTs; dashboard adds p50/429/503/queue samples. Manual DB stats, verified backup manifest. |
| Deployment/backup | Existing /api/health simple; no GitHub Actions backup workflow in supplied archive. | /healthz async no DB, opt-in keepalive, separate age/R2 full snapshot workflow, isolated local restore test. |

Other legacy APIs in the archive are still in service, including OCR (unchanged), direct V2 manual milk, register history, finance summaries, farmer bill history and payroll finalization. Some older paths return full tenant lists; payroll finalization still resolves bank details per worker in a financial transaction. These are candidates for query traces and pagination with matching UI/API changes, not a blanket claim of zero N+1 everywhere. No new AI, Redis, Celery, paid service or authentication/billing/rate redesign.

## 1. Apply and stage

Use the patch against the **v428** checkout only. Do not apply it to the v423 archive without the intermediate patches. If you changed files since v428, use a branch and resolve any conflicts. In PowerShell at the repo root:

```powershell
git status
git switch -c v429-production-optimization
git apply --check "C:\path\DairyAI_patch_429_production_optimization.patch"
git apply "C:\path\DairyAI_patch_429_production_optimization.patch"
git diff --stat
git status
```

Review new untracked files too before committing. Preserve local user data and deployment secrets. Do not commit test fixture credentials, backup dumps or age private keys.

### Migration

New Alembic revision `a42900000001`, previous `a42600000001` (v426–428). Adds nullable immutable `client_payload_sha256` to v3_milk_collections; new milk_sync_receipts (corrections only) and report_jobs tables. Existing milk unique constraints/secondary indexes unchanged. **There are no new secondary/composite indexes on existing hot tables.** The two new tables need primary-key indexes for correctness. There is write/storage cost for receipts on corrections and report jobs; create fingerprint adds 64 hex characters per newly synced entry, but not another index or duplicate receipt row. Nullable column addition requires a brief schema lock; migrate during low activity after a backup and staging test. Do not downgrade to erase receipt/job tables while old unacknowledged retries/jobs exist.

Run in the environment with the correct staging DATABASE_URL first:

```sh
cd backend
python -m alembic current
python -m alembic upgrade head
python -m alembic current
```

Expected head: a42900000001. Existing deployed v428 backend is compatible with the additive migration. Once staging passes, back up production first, then run the same migration against the authorized production database. If your Render free service already runs Alembic in its start command, keep that pattern; free instances may not offer shell/pre-deploy access. Do not run against a local default SQLite DB by mistake. The start command if service root is backend:

```sh
python -m alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1 --no-access-log
```

If repo root is used, prepend `cd backend &&`. Or run migration once separately and omit it from start. Keep your existing build command and environment; no blueprint is supplied. Health check path `/healthz`. Check `/api/version` release 429; PWA update once in each role. Do not clear site data/IndexedDB; keep pending queues. Confirm offline rows before/after update.

### Render environment (initial settings, not capacity guarantees)

| Variable | Starting value |
|---|---|
| DB_POOL_SIZE | 3 |
| DB_MAX_OVERFLOW | 0 |
| DB_POOL_TIMEOUT | 5 seconds |
| DAIRYAI_THREAD_LIMIT | 8 |
| WEB_CONCURRENCY / UVICORN_WORKERS | 1 |
| MILK_SYNC_CONCURRENCY | 1 batch across owner/collector sync routes per process |
| MILK_SYNC_BURST | 20 requests per authenticated dairy/user |
| MILK_SYNC_INTERVAL_SECONDS | 1 token/second |
| REPORT_WORKER_ENABLED | 1 |
| REPORT_OUTPUT_KEY | Optional dedicated Fernet deployment secret; otherwise existing BANK_DATA_KEY |
| DAIRYAI_API_LOG_REQUESTS | errors (all briefly during diagnostics) |
| OTEL_EXPORTER_OTLP_ENDPOINT / OTEL_EXPORTER_OTLP_HEADERS | Existing Grafana config, secret |

Pool pre-ping and 1,800s recycle preserved; PG connect timeout 8s. No connection per row. Do not add external report worker/multiple Uvicorn processes on this plan. Disable Uvicorn access log to avoid query strings containing invitation tokens; existing safe structured logger captures route templates only. Preserve JWT_SECRET_KEY, BANK_DATA_KEY, FCM and other configured secrets; never rotate bank encryption key unintentionally. Report key: generate with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and store only in Render secrets. On restoration keep application encryption and auth secrets separately; pg_dump does not store Render environment variables.

## 2. Offline and pressure control

Local flow: draft -> explicit Save/Save & Next -> IDB committed -> queued local acknowledgement -> one background batch -> per-entry persisted acknowledgement -> atomic snapshot + pending removal. The scope already encodes dairy, collector and center; owner payload includes farmer ID/center/roll/date/shift. Creation and attempt timestamps, retry count, last attempt and next retry persist as optional fields without destructive schema migration. No credentials or bank details added to pending records. Existing working rows and CSV recovery preserved. Offline banner does not claim a failed local save succeeded.

Defaults in `frontend/ecosystem/sync-policy.js`: 15 entries per batch, 12 retries, coalesce window 1.5 seconds (collector immediately starts at threshold); jittered exponential backoff 2s to ~5m plus Retry-After. Modify tested values here and bump PWA release; client retry limit is not a fixed capacity claim. Resume on app opening/authenticated session, online event, focus or pending save. No periodic idle owner API polling. Browser Web Locks and transactional fallback lease prevent overlapping queues on the same role/account; fallback lease cannot guarantee exclusivity if a browser freezes beyond lease duration, so server uniqueness remains authoritative. Retry exhaustion retains the original item and provides manual retry; review conflicts require human resolution. Do not delete local queue until acknowledgement; manual discard remains an explicit existing action after backup/verification. Hardware damage, browser site-data deletion, private browsing eviction or expired login can still affect availability. A fully closed/reopened browser may require the existing PIN/auth flow online before synchronization; no security bypass was added. First enrollment/bootstrap needs internet. Collector draft entries are not submitted without explicit Save. IndexedDB durability is browser-dependent; persistent-storage permission/CSV backup remain important.

Server checks current tenant/center, farmer access, UUID/natural key, finalization and version. Create uses bulk INSERT ON CONFLICT DO NOTHING RETURNING, never upserts quantities. Notification/outbox writes commit with the batch. Replay of new creates returns the persisted reference and current authoritative state (original fingerprint survives later edits). Corrections use separate tenant+UUID receipt and exact saved result; old pre-429 uncertain corrections without proof require review rather than assume. Invalid business rows do not discard valid rows; malformed Pydantic envelopes/duplicate keys still receive 422 for whole batch and remain local. Existing direct routes remain compatible. Owner batch follows original audit/checking semantics, no automatic pricing or confirmation notifications change. SQL operational failure or exhausted pool returns 503/Retry-After; rate limit 429. A shared PostgreSQL Dairy FOR SHARE NOWAIT lock coordinates with existing finalization FOR UPDATE, so an offline write cannot race the frozen settlement; local retry if owner finalizing or exporting that dairy. Cross-role legacy paths outside the new queue (full-term edits, scan, finance) are not all offline enabled.

## 3. Sequential PDF and Excel

Existing UI buttons issue POST /api/v3/report-jobs and get a durable request/job UUID. Six report kinds: OWNER_BILLS, SETTLEMENT, BANK_EXPORT, PAYROLL_BANK, FARMER_BILLS, ADVANCE_PDF. Existing report rendering and Marathi labels unchanged. Check via GET /api/v3/report-jobs/{id}; list recent own jobs via GET /api/v3/report-jobs; fetch file via GET /api/v3/report-jobs/{id}/file; explicit failed retry via POST /api/v3/report-jobs/{id}/retry. Frontend polls only during a requested report (2–10s), waits up to ~3 min, then can retry same job within session; re-submit on user click. Refreshing an authenticated view does not start all jobs. Old direct PDF/XLSX routes continue to work but share one report slot and return 503 when occupied.

One inline bounded worker claims at most one job; no extra paid process. PG advisory transaction lock for job claims and 15-minute stale claim recovery/fencing after restart. Idle cleanup/recovery scan every 5 min, otherwise wakes on submit. Job queue cap 20 active globally; 200 recent jobs total; 2500 farmer/worker bulk report cap (reject, never silently truncate), 8 MiB raw output, 24 MiB total encrypted output cap, six-hour expiry. DB is already an existing durable storage option. No persistent local Render disk or new object-store configuration required. Output encrypted using REPORT_OUTPUT_KEY/BANK_DATA_KEY; report status queries defer BLOB field; authorization rechecked at generation/download; farmer link verified. Report-job artifact cleanup only affects report jobs, not bills or records.

Read-only report paths release DB read transaction before rendering. Bank export retains short existing remittance/audit transaction through XLSX creation: output and financial export metadata commit together or both roll back. Export still does NOT transfer money. Verify account details before upload. CPU/memory are shared with milk entry on the free 0.1 CPU process; sequential generation reduces contention but cannot guarantee zero latency impact. Test the all-farmer PDF at actual 120/250/1000-farmer sizes. Report rendering may be lengthy. Storage caps limit persisted data but PostgreSQL MVCC can leave reclaimed/bloated physical pages until vacuum, so monitor size. No automatic repeated financial export after failed validation; a user must explicitly retry. If deployment crashes while a job is PROCESSING, a later startup can resume after the lease. An expired completed file must be requested again.

## 4. Independent encrypted database backup

**Do not enable retention until three successful daily cycles AND a real separate restore.** Code is provided; no actual Render/R2 credentials were available for this task.

1. Cloudflare R2: create a dedicated **private Standard** bucket, no public access/custom public URL, no conflicting lifecycle rule. Restrict a dedicated Object Read & Write token to that bucket; it needs list/get/put/delete for the verified-retention workflow. Use an appropriate external DB URL; allow the GitHub-hosted runner to connect according to Render network configuration. Use TLS; script enforces sslmode=require or respects verify-ca/verify-full. Prefer verify-full if your client trusts server certificate.
2. On a trusted machine install age and run `age-keygen -o dairyai-backup-key.txt`. Copy only its public recipient (age1...) to GitHub; keep private identity **outside GitHub and R2**, encrypted offline, with a second secure copy. Do not commit/send either deployment DB URL or private key. Securely store bank and report-key secrets too.
3. GitHub repo Settings > Secrets and variables > Actions > Secrets: RENDER_DATABASE_URL (external URL), R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET_NAME, BACKUP_AGE_RECIPIENT, optional BACKUP_ALERT_WEBHOOK. Restrict Actions write access and review workflow changes. Repository Variables: BACKUP_PG_MAJOR (actual server value from SELECT current_setting('server_version_num') or Render major), BACKUP_ENABLED=true, BACKUP_RETENTION_ENABLED=false. Use major matching PostgreSQL container image. Default DB identifier dairyai-production. Workflow is separate from the API and can run while API is off.
4. Actions > Encrypted PostgreSQL daily backup > Run workflow. It runs daily at 22:00 UTC = 03:30 IST next day; GitHub schedules may be delayed. Full custom-format pg_dump -Z 6 with matching server major, archive listing, SHA-256 plaintext hash, age recipient encryption, R2 upload then streamed GET checksum/size verification. No DB tables modified and no cumulative dumps. Unique UTC timestamp + workflow run/attempt suffix avoid overwriting a verified same-day backup. Each gets its own manifest, plus latest.json. Check job summary, R2 object and manifest. Reruns from same UTC day keep a separate verified object until cleanup. No plaintext artifacts uploaded; temp files deleted.
5. Wait for three separate successful daily backups. While retention is disabled, monitor storage, including failed/unverified objects. Do real restore below. Only then set BACKUP_RETENTION_ENABLED=true. Each subsequent newly verified backup triggers cleanup of older verified successful daily snapshots; picks newest per UTC day, latest seven distinct days. Failed upload/verification does not invoke retention. If deletion itself fails, extra old objects may remain; never delete a protected new object. If restore marker older than 40 days, cleanup withheld until monthly test renewed. Manifest latest.json and restore-test.json are metadata, not backup snapshots. Bucket should contain only this database's backup prefix. No farmer records deleted ever.
6. Monitor GitHub job success/failure, optional webhook, daily latest.json timestamp/bytes/duration/checksums, number of verified manifests, restore-test.json date. If 8 GB current bucket or 8 × current encrypted dump ≥8 GB, workflow warns. R2 current bytes is not exactly billable GB-month; account-wide Standard usage and operations count. Seven 1 GB dumps = ~7 GB steady state, temporary eighth = ~8 GB; actual size must be measured, not assumed. Monitor GitHub hosted runner minutes and Render DB transfer usage too. No promise of ₹0 indefinitely. Sources: https://developers.cloudflare.com/r2/pricing/ ; https://docs.github.com/en/actions/ .

### Restore test (monthly)

Do NOT restore into existing production DB. No GitHub Action needs the age private key. On your trusted computer install Python 3.12+, Docker, age; pip install boto3. Set the four R2 environment values locally (R2_ACCOUNT_ID, R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET_NAME) using secure shell/secret manager; no production URL required. Read full object key from latest.json or choose a verified manifest. Example:

```sh
python scripts/backup/restore_test.py --object 'dairyai-backups/production/YYYY/MM/dairyai-YYYY-MM-DDTHHMMSSZ-RUN-ATTEMPT.dump.age' --identity /secure/offline/dairyai-backup-key.txt --mark-verified
```

This downloads ciphertext, verifies encrypted and plaintext SHA256, decrypts locally, starts a **fresh isolated PostgreSQL Docker container** matching major (no exposed port), validates pg_restore list, restores with exit-on-error/no-owner/no-acl, checks table counts, migration revision, extensions, FK constraints, milk tenant links/UUID uniqueness/bill references, then removes disposable container and plaintext temporary files. It writes restore-test.json only after success and explicit --mark-verified. Verify count plausibility against known source totals; actual backup is a point-in-time snapshot, not live row counts. Render-specific extensions absent in standard image must be installed in a disposable compatible environment; do not bypass errors. Document actual successful test date in operational logs. Rotate marker monthly. If storage approaches quota before safe retention, pause new backups or enlarge allowance only with approval; never delete existing known-good snapshots on failed backup.

### Actual outage recovery

1. Suspend writes/settlements; collectors can retain pending local work within current session. Select newest VERIFIED snapshot and validate its manifest and checksum. Download/decrypt on trusted machine, run isolated restore first.
2. Provision/authorize a separate compatible replacement PostgreSQL database. Establish application secrets separately, ensure necessary extensions and locale. Run pg_restore into empty replacement database with appropriate ownership, not production. Confirm integrity and sample finalized bill balances via staging API. Restore age private key from second copy if needed.
3. Decide acceptable recovery point (daily dump means up to roughly 24h since last success, potentially longer if failures). Reconcile device outboxes and missing transactions; entries already acknowledged before outage but after snapshot are not automatically in local queues. Use operational records/CSV as appropriate. Never send duplicate bank payment instructions.
4. Change API database URL only as separate explicit operator action after validation. Existing production untouched until reviewed. Test health, auth, all role workflows and pending replay; resume collecting carefully. Document RPO/RTO from actual exercise.

## 5. Health and free-service keepalive

GET /healthz returns {status:ok, app:DairyAI} without auth or any DB dependency, and bypasses /api request instrumentation. Existing /api/health remains for legacy. Use external free health scheduler with HTTPS GET every 10 minutes (exact /healthz path); avoid auth/login or health checks involving database. Separate optional GitHub Action api-keepalive.yml has schedule every 10 min but disabled unless KEEPALIVE_ENABLED=true and HEALTHCHECK_URL=https://YOUR-SERVICE.onrender.com/healthz.

Render free service has 15-min idle sleep, restart risk and 750 free instance hours shared across workspace (one always-on service can use ~720–744 monthly). Keepalive cannot guarantee uptime or more CPU/RAM. Render states free instances are not intended for production: https://render.com/docs/free . GitHub schedules can be delayed; on private hosted runners, jobs round to minutes, so 144/day ×30 = at least 4320 minutes monthly even if ping is fast: https://docs.github.com/en/actions/how-tos/monitor-workflows/view-job-execution-time . Check your actual included allowance and use an external scheduler rather than accidentally incur cost. Do not make the repo public to save minutes. No test-dairy account.

## 6. Grafana and PostgreSQL measurements

Import load-tests/monitoring/dairyai-429.json into your existing Grafana Prometheus data source. Existing OTLP exporter remains. API count/throughput, p50/95/99, HTTP codes 429/500/503, SQL counts/duration, RSS, process CPU, sampled checked-out pool and sync results/queue sample histograms. Filter staging and production independently. Sync queue statistics are self-reported on outgoing existing batch requests, observational samples, not global totals: a disconnected device cannot report its queue; local console/queue UI and load harness give actual drain duration. No extra per-client polling for metrics. Verify names in Grafana Explore; OTLP translation can vary. DB size/active connections/deadlocks/table statistics: run read-only load-tests/monitoring/resource-429.sql manually. DB CPU/memory and physical storage use actual Render dashboard where available; SQL cannot reveal managed-instance CPU/RAM reliably. If inaccessible, use pool exhaustion, statement latency, throughput and DB size as evidence, not invented memory metrics. Backup metrics in Actions and R2 manifests, not continuous Prometheus scraping. No new monitoring service.

| Investigation signal | First check |
|---|---|
| API CPU >75–80% sustained (0.075–0.08 core of 0.1 quota), RSS >~410 MiB | report overlap, thread concurrency, CPU time, OCR usage, logs |
| Milk p95 >1–2s (warm service) | queue depth, SQL count/time, pool wait, cold-start separately |
| DB CPU >75–80%, DB memory high, elevated repeated query p95 | SQL plans, index usage, connection count, autovacuum, locks |
| Repeated 429/503 or growing backlog | actual arrival vs drain rate; client retry-after; report overlap vs pool/execution |
| DB storage approaching quota | table/index sizes, growth trend, report TTL/MVCC bloat, backups independent |
| Backup last success stale or restore marker >40 days | investigate alert; retention withheld until valid restore |

Registered users alone do not determine capacity. 600 farmers ×2 sessions = ~1200 daily rows; at 120 min/session averages 5 rows/min (across dairies), at 1000 farmers ~8.3/min. Real concurrent peaks, report CPU, notification delivery, cold starts, and recovery bursts dominate. No capacity guarantee from local tests. Keep plan initially; only if repeated representative staged tests show a bottleneck after software tuning, change API or DB independently.

## 7. Load testing — isolated staging only

Existing load-tests/README.md contains k6 and synthetic seed/auth commands. One dedicated staging database named dairyai_load on a **different database host and API hostname**, separate credentials, no real farmers and no outbound real notification recipients. Set DAIRYAI_ENV=staging, LOAD_TEST_CONFIRM=ISOLATED_STAGING_DATABASE, DATABASE_URL (staging), PRODUCTION_DATABASE_URL (only for host safety comparison), BASE_URL, PRODUCTION_URL, STAGING_CONFIRM=I_UNDERSTAND, LOAD_TEST_PASSWORD. Keep tokens/secrets local, never commit the JSON file. Set REPORT_OUTPUT_KEY on staging. Deploy v429/migrate staging first. Seed 5 dairies ×120 =600 or 10×100 =1000, two collector accounts each. Current seed may need appreciable DB storage; start 3–10 historical days before 30-day cases.

```sh
python load-tests/scripts/seed-test-data.py seed --dairies 5 --farmers-per-dairy 120 --days 10
python load-tests/scripts/authenticate-fixtures.py
python load-tests/scripts/production-scenarios.py prepare --fixtures load-tests/config/tenants.local.json --journal q-normal.json --date YYYY-MM-DD --shifts morning evening
python load-tests/scripts/production-scenarios.py run --fixtures load-tests/config/tenants.local.json --journal q-normal.json --batch 15 --spacing 1 --duplicate
python load-tests/scripts/production-scenarios.py verify --fixtures load-tests/config/tenants.local.json --journal q-normal.json
```

Use **new non-finalized dates** for new journals, never reuse natural keys across unrelated tests. Reuse exact journal for restart / retry; created UUIDs durable on disk before HTTP, partitioned among collectors. Verify queries against actual separate staging PostgreSQL read-only: matching farmer/date/session/quantity/request UUID and exactly one milk notification per creation; fail on missing, incorrect or duplicate. Journal contains synthetic IDs only; no tokens. Each run reports status counts and latency percentiles, time to drain, missing/review/duplicates. Run the original k6 scenarios for sustained API/dashboard statistics with LOAD_TEST_TENANTS JSON, existing safety flags and Grafana. Older k6 scenarios mark 429/503 as failure on purpose; new retry harness captures backpressure while measuring eventual correctness. Do not blindly adjust test thresholds to hide pressure.

Suggested matrix:
- Normal 5×120 both shifts: batch 15, spacing 1–5s; separate peak windows using --shifts morning/evening, --spacing 0.5, then less.
- Growth 10×100 on fresh database/fixture: repeat, compare same dates/workload; 20 collector devices.
- Offline recovery: prepare two or three days journal while "offline"; run with --days 3 at prepare, run --batch 15 --spacing 0.5, duplicate repeats. Burst: same with --spacing 0. Observe rate limit, drain time, errors, correctness.
- Report overlap: run --reports (two actual report jobs per dairy plus milk writes), verify files and DB. Test 250+ farmer PDF separately; queue cap and 503 expected under excess pressure; measure latency warm.
- Restart: stop staging API intentionally mid-run or interrupt harness, then restart and run same journal; do not create a second journal. Existing entries replay and verify DB; local browser test airplane mode, save, refresh, cold start, reconnect, confirm exact counts.
- DB slowdown: only on isolated staging, in separate privileged DB session hold dairy row FOR UPDATE for a synthetic dairy with BEGIN; SELECT id FROM dairies WHERE dairy_code='K6TEST01' FOR UPDATE; SELECT pg_sleep(15); ROLLBACK; simultaneously send staged sync. Validate 503 then retry. Never hold locks on production. Check pool usage and recovery. This simulates lock contention, not every managed DB slow-query cause.
- Duplicate retries: --duplicate and same journal rerun; verify only one UUID/record & notification; targeted backend correction test covers stale server versions.
- Baseline comparison: deploy v428 on separate staging using same data sizes, measure equivalent legacy calls, then v429. Do not run v429-only job API against v428. Measure real latency, API CPU/RSS, PostgreSQL CPU if available, pool connections, DB p95, query count, errors and queue drain.
- Cleanup: existing seed cleanup now removes synthetic report/receipt tables too. Use isolated disposable DB; never production. If seed cleanup fails on retained financial dependencies, drop only the explicitly disposable staging DB after review rather than try production-like deletion.

## 8. Verification and limitations

Local dependency install succeeded. Tests run against disposable SQLite, fake IndexedDB, and mocked R2, not production. See final delivery test summary. Baseline v428 had 48 failures in 253 backend tests (205 passed) and 4 of 6 existing JS tests failed; many assert old auth/OTP/UI routes or obsolete migration head. Do not treat them as passing, nor weaken auth to make them pass. v429 targeted tests exercise current signed tokens, partial batch, create and correction retries, no stale write, cross-tenant denial, SQL SELECT count constant (10 for 1 vs 15), health no SQL, owner batch, rate limit, encrypted report, single slot, restart/failure retry and atomic bank audit/output. Existing targeted PDF, billing, bank, referral and query tests also ran. Existing JS baseline failures are independently reproduced. Local IndexedDB tests simulate reopen, atomic enqueue and acknowledgement, same-device lease, failure and no stale snapshot regression. Backup pure/mocked tests cover daily retention, TLS, SHA and no cleanup on unverified upload. Migration applied to reconstructed v428 SQLite and repeated; no added milk index. No PostgreSQL runtime or Render/R2 credential/age private key here; real PG/HTTPS/load test, actual browser mobile PWA, actual backup cycles/restore and capacity measurements remain explicit rollout gates. No SLA or claim that acceptance criteria 9–12/14 are complete until these pass. Existing test failures require separate investigation, especially business-critical workflows; deploy staging first.
