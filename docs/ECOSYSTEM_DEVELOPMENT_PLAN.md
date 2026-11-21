# DairyAI ecosystem — incremental development plan

## Confirmed process

- One farmer brings milk **morning** and **evening**. Each delivery is measured **individually** for FAT and SNF.
- Collector first records litres. Owner/tester confirms FAT/SNF. The backend (not AI or JS) selects an active, effective-date rate chart and calculates the amount using `Decimal`.
- The farmer receives two durable **in-app** events: `MILK_COLLECTED` and `QUALITY_CONFIRMED`.
- Existing V1/V2 management, ten-day billing and bank exports must remain operational while the new workflow is integrated.

## Architecture

Three interfaces share one FastAPI modular monolith and one PostgreSQL primary database:

```
Collector UI --- POST /api/v3/collections ---> V3MilkCollection
                                               | same transaction
                                               +-> V3Notification -> V3OutboxEvent
Owner/Tester UI -- POST /quality ------------> V3MilkQualityTest
                                               |-> versioned MilkRateChart
                                               |-> V3MilkValuation
                                               +-> V3Notification -> V3OutboxEvent
Farmer UI ---- GET /api/v3/collections ------> Farmer's own collections
             GET /api/v3/notifications -----> Farmer's private inbox
```

**Pilot limitation:** the outbox currently stores events but does not send push notifications. The V3 valuations are **not yet integrated with the V2 settlement/ICICI export**. This separation avoids unintentionally changing existing financial calculations. Complete bridge and reconciliation before accepting real money through V3.

## Patch roadmap and acceptance conditions

| Patch | Scope | Acceptance |
|---|---|---|
| **01 — domain & APIs** | Tables, migration, auth roles, idempotency, quantity → individual quality → price, inbox, outbox | Morning and evening separate; one approved test each; invalid/duplicate rejected; cross-dairy/farmer denied; existing tests pass |
| **02 — role UI** | Collector, owner/tester, farmer web pilot screens | One-entry flow, FAT/SNF approval, farmer-only records; screenshots desktop/mobile; preview works on mobile |
| **03 — local Postgres & load** | Docker Compose, seed many farmers, k6 scenarios, tunable pool | Import N farmers × 2 shifts × days; reads/writes measured with p95 and error rate; no real customer data |
| **04 — offline + delivery** | Encrypted local queue, sync IDs, conflict resolution; outbox worker, FCM + push retries | Reboot phone, restart API, network disconnect, duplicate retry; never claim device-only entries are cloud-safe |
| **05 — finance convergence** | One authoritative ledger, audited corrections, V3 ↔ V2 billing migration, PDFs, ICICI reconcile | Totals agree across 3 apps and bank export; finalized settlement immutable; cross-dairy tests |
| **06 — production** | Auth via invitations/OTP, rate limiting, secure cookies, monitoring, recovery and backups | Restore drills, security review, backup verification, SLO measurements, load beyond one node |

## Why not Redis or microservices yet?

Last-three-day farmer reads have a multicolumn PostgreSQL index, and the owner day view uses aggregate and keyset-paginated pending-test endpoints. Device caching/offline sync is a phase 4 feature. Redis can be introduced once profiling shows repeat reads are an actual bottleneck. Redis is *not* the system of record or a backup.

Use a second index on `(dairy_id, collection_date, state)` for the day-testing queue. Query by date and dairy first, never fetch lifetime history to compute a three-day average. Any estimated litres need explicit operator approval and a durable audit record.

## V3 database notes

- Collections have a unique `(dairy_id, farmer_id, collection_date, shift, milk_type)`. The requirement says two deliveries per day per milk type. If multiple trips within one shift are later permitted, replace this rule with explicit trip IDs.
- Each `collection_id` is unique in quality and valuation for this **first-approval vertical slice**. Revision-history / adjustment workflows are intentionally phase 4–5.
- `client_request_id` is unique per dairy; retries with the same ID and same payload return the same collection; changed payloads fail with `409`.
- `dairy_id` always comes from validated authentication, never from request JSON.
- Legacy management APIs deny new COLLECTOR, TESTER and FARMER roles.
- V3 farmer users are linked to an existing Customer. Only the owner can provision the link in this pilot; onboarding should move to invitations/OTP.
- `v3_notifications` is authoritative for the in-app inbox; `v3_outbox_events` is durable but **not sent via FCM until the worker patch**.
- Default API page size is bounded; day summary uses SQL aggregation rather than loading all records.

## Run local PostgreSQL (Windows PowerShell)

From repository root:

```powershell
docker compose -f dev/docker-compose.yml up -d
cd backend
$env:DATABASE_URL = "postgresql+psycopg://dairyai:local_dev_password_only@localhost:5433/dairyai"
$env:JWT_SECRET_KEY = "dev-only-123456789012345678901234567890123456"
$env:EXPOSE_V3_PREVIEW = "1"
python -m alembic upgrade head
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 2
```

Go to:

- `http://127.0.0.1:8000/ecosystem/collector.html?demo=1`
- `http://127.0.0.1:8000/ecosystem/owner.html?demo=1`
- `http://127.0.0.1:8000/ecosystem/farmer.html?demo=1`

These pages contain **fictional demo data** and never save or modify the database. Remove `?demo=1` to log in and use live V3 API records.

If you already have a live V3 migration, do not use this synthetic seed against your production DB. Use the isolated localhost PostgreSQL service.

## Seed reproducible load-test data

Stop uvicorn temporarily or open a second PowerShell in `backend` with the same `DATABASE_URL` and JWT configuration. Run:

```powershell
$env:DAIRYAI_LOAD_MODE = "yes"
$env:DEMO_LOGIN_PASSWORD = "local-only-test-password-1234"
python scripts/seed_ecosystem_load.py --farmers 2500 --days 10 --spare-farmers 1000
```

This creates 2,500 fictional farmers, **50,000 collections** (2 per farmer/day over 10 days), and 1,000 additional farmers: one reserved for manual three-app validation and 999 for unique load-test writes. The program prints `first_farmer_id`, `demo_farmer_id`, `spare_farmer_start`, `spare_farmer_count`, `seeded_farmers` and stores those non-secret IDs in `dev/load/fixture.json`.

It also creates one set of login accounts:

| Role | Username |
|---|---|
| Dairy owner | `v3-owner@demo.invalid` |
| Collector | `v3-collector@demo.invalid` |
| Tester | `v3-tester@demo.invalid` |
| Farmer | `v3-farmer@demo.invalid` |

All use the **local-only** `DEMO_LOGIN_PASSWORD` you supplied. Never use these accounts or this fixture in production. For the collector's real UI, open the collector page without `?demo=1` and sign in. Enter the **demo_farmer_id** from `dev/load/fixture.json` to validate the complete three-app flow: it has no initial records. Record morning and evening milk using the collector login, approve individual tests using the owner/tester login, and open the farmer app with `v3-farmer@demo.invalid` to see the newly saved notifications and earnings. The list is searchable by farmer code. The other seeded farmers provide the large read-query dataset.

## Load test with k6

Install **Grafana k6** on your local machine. Read values printed in `dev/load/fixture.json`. From repository root, using PowerShell:

```powershell
k6 run -e PASSWORD="local-only-test-password-1234" `
  -e FIRST_FARMER="1" -e SEEDED_FARMERS="2500" `
  -e SPARE_FIRST="2502" -e SPARE_COUNT="999" `
  -e READ_RPS="30" -e WRITE_RPS="3" -e DURATION="40s" `
  dev/load/ecosystem.k6.js
```

**Replace FIRST_FARMER and SPARE_FIRST with the actual IDs in fixture.json** — the example assumes an otherwise empty database. The writer uses unique reserve farmer IDs to avoid intentional duplicate-record conflicts. For 40 seconds × 3 writes/s, 1,000 spare farmers are sufficient.

Start at ~30 read requests/sec and ~3 write requests/sec, then gradually test 100/10 and 300/20. For longer tests, seed more spare farmers. k6 `constant-arrival-rate` maintains a requested arrival rate independently of endpoint response time, within the available virtual-user capacity.

Suggested **initial engineering targets**, not achieved results:

- Recent-three-day API **p95 under 300 ms** (local, without network travel).
- New collection API **p95 under 500 ms** including transactional notification/outbox writes.
- Business error rate **under 1%**; inspect and resolve every unexpected `409`, `429` or `5xx`.
- Zero duplicate collections on client retries and no cross-tenant record leaks.

Track CPU, RAM, PostgreSQL connections, lock waits, query plans, pool timeouts and disk utilization. `uvicorn --workers 2` with DB_POOL_SIZE=5 and DB_MAX_OVERFLOW=5 can open up to 20 application connections. PostgreSQL connection limits and any other workloads must be considered.

**Not verified in the creation environment:** Docker, a live PostgreSQL database and the k6 binary were unavailable. SQLite migration, backend tests and static UI rendering were validated; your real PostgreSQL p95 is not yet measured.

## Production safety gates before rollout

1. Integrate V3 valuations into the one existing settlement engine **without double counting**; validate day-by-day/term-by-term balances and ICICI exports.
2. Implement controlled revisions of FAT/SNF and quantities, plus finalized-term adjustments.
3. Replace owner-set passwords with identity verification/invitation, secure token handling and account recovery.
4. Add offline encrypted local queue and honest sync indicators, with device-loss recovery guidance.
5. Implement worker polling/claiming of outbox events, FCM token lifecycle, retries and durable in-app inbox.
6. Create a managed Postgres backup/point-in-time recovery plan and test restoration in an isolated environment.
7. Add privacy-safe logging, rate limits, tenant permission tests, security reviews and observability.

**Note**: The screenshots are review-only fictional examples. The live V3 screens connect to these actual backend endpoints but are not yet a finished production app.
