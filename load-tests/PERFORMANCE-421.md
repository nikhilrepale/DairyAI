# Free-instance benchmark (v420 application)
Use only an isolated staging API and database. Keep the existing production URL safety gates. Disable real notifications and payment integrations. Seed 1 dairy / 100 farmers / 10 days first; check storage before increasing. The seeder requires database name dairyai_load. Existing synthetic fixtures must be cleaned or replaced before reseeding; prefer a disposable database. Never run cleanup on a customer database.

Set BASE_URL, PRODUCTION_URL, STAGING_CONFIRM=I_UNDERSTAND, DATABASE_URL, PRODUCTION_DATABASE_URL, DAIRYAI_ENV=staging, LOAD_TEST_CONFIRM=ISOLATED_STAGING_DATABASE and LOAD_TEST_PASSWORD in PowerShell. Apply application migrations first. Run from repository root:

```powershell
python .\load-tests\scripts\seed-test-data.py seed --dairies 1 --farmers-per-dairy 100 --days 10
python .\load-tests\scripts\authenticate-fixtures.py
$env:MAX_VUS='2'
$env:DURATION='2m'
$env:K6_PROMETHEUS_RW_SERVER_URL='http://localhost:9090/api/v1/write'
.\load-tests\run-load-tests.ps1 -Scenario verification -BaseUrl $env:BASE_URL -TenantConfigPath .\load-tests\config\tenants.local.json -StagingConfirmed -Prometheus
```
Prometheus must have --web.enable-remote-write-receiver. In Grafana Explore select Prometheus and inspect k6_http_reqs_total, k6_http_req_duration_p95, k6_http_req_duration_p99, k6_http_req_failed_rate, k6_vus and k6_dropped_iterations_total (when emitted). Filter by testid; latency is in milliseconds. Use sum(rate(k6_http_reqs_total[1m])) for throughput. Per-series percentiles cannot be averaged to obtain global percentiles. Use the JSON summary for whole-run percentiles. The runner suppresses raw JSON output in Prometheus mode to avoid duplicate disk traffic. Existing scenarios still work without -Prometheus.

Verification defaults to read-only. Set VERIFICATION_MODE=single or bulk only after creating pending records with complete FAT/SNF in synthetic tenants. The seed history is SENT, so it does not provide pending records. Write modes drain the queue and then read; they are functional checks, not sustained confirmation throughput tests. For sustained write testing use the existing steady scenario with fresh fixture windows and measure actual successful writes. Repeated runs can collide with prior synthetic collection dates; use a fresh disposable database. Start with COLLECTION_ENTRIES_PER_HOUR=100, STEADY_DURATION=10m, MAX_VUS=2. Increase dairies to 3,5,10 only after checking resource usage. Keep one owner VU per dairy for verification and two collector VUs per dairy for steady.

Track Render CPU, memory, restarts, DB connections and storage alongside k6. Record PostgreSQL pg_stat_statements deltas (if enabled), not just lifetime totals. This patch does not add SQL instrumentation or change application release, database schema or runtime code. No production capacity is established by this tooling alone.
