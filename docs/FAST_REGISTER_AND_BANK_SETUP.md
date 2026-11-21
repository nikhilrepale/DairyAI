# DairyAI V3.1 — Fast register, center permissions, bank suggestions

## Apply and migrate

This patch set is based on **ICICI-export V3 + LLM scanning patch + ecosystem patches 01–03**. Keep a database backup. Apply the three new patches in numerical order, then run:

```powershell
cd backend
python -m alembic upgrade head
python -m pytest -q
```

`BANK_DATA_KEY` must be the same pre-existing Fernet key used for bank details. **Never rotate this without a controlled re-encryption procedure.** The new PAN field uses that encryption key; full Aadhaar is deliberately not stored. Existing bank details remain encrypted and masked.

## Set up collection centers (required for collector login)

1. Login as dairy owner. Create centers via `POST /api/v3/centers` with `{ "code": "LONI", "name": "लोणी केंद्र" }` (or via the desktop farmer register). Repeat for each center.
2. Provision collector staff accounts through the existing `/api/v3/admin/accounts` endpoint (OWNER). Get each returned `user_id`.
3. Assign each collector with `PUT /api/v3/centers/{center_id}/collector` and `{ "user_id": 123 }`. A collector can have **one center** in the current design.
4. Assign existing farmers with `PUT /api/v3/centers/{center_id}/farmers/{farmer_id}`. Move a farmer by reassigning them; only the owner/manager may do this.
5. Unassigned collectors **cannot view or enter collections**. This is deliberate. The migration does not guess old center memberships. Backfill carefully before trying live collector logins.

## Screens and shortcuts

- Collector (mobile): `/ecosystem/collector.html` (fictional layout: `?demo=1`). Register loads one page of assigned farmers and saved quantities for selected day and shift. Arrow keys move in the grid: **↑ ↓ row / ← → column**, `Enter` saves a quantity and moves to next row, `Tab` uses normal focus order, `F2` enables caret movement, `Esc` exits it, `Ctrl+S` saves. The on-screen keypad supports Save & Next. Only saved server records are confirmed; do **not** assume offline persistence.
- Owner testing (PC): `/ecosystem/owner.html`. In pending quality test input rows, arrows move between FAT and SNF cells and up/down rows. `Enter` approves the selected quality row.
- Owner farmers (PC): `/ecosystem/farmers.html`. Search roll number/name; filter centers; select farmer to maintain govt Farmer ID, independent official Cow IDs, **Cow 1 / Cow 2 / Buffalo savings category**, per-litre bachat rate, PAN encrypted and Aadhaar last four digits.
- **Existing Marathi `पशुखाद्य`** is retained. The term `चारा` generally means fodder but the app already uses `पशुखाद्य` for cattle-feed inventory. In the collector grid, the feed button opens an inventory-backed sale (requires available stock).
- Bank details use existing authenticated encryption endpoints. Selecting a **specific saved bank branch** auto-populates its IFSC. A bank name by itself is ambiguous; IFSC auto-fill from bank name alone is intentionally disabled. Saving a bank account also saves that bank+branch/IFSC as a dairy-scoped reusable preset, without account numbers.

## API performance / measured load test

The center register uses a bounded query (one joined query for 50 farmers) with indexes on `(dairy_id,center_id,collection_date)` and customer code/name. Search is prefix-based, debounced ~110 ms and cancellable; no N queries for N farmers. The collector UI shows last request timing (including local network). This is an engineering design, **not an independently measured latency promise**.

First, run the quick **single-client SQLite smoke benchmark** (2,500 farmers, 15,000 historical collections; uses a temporary database and deletes it afterward):

```powershell
cd backend
$env:PYTHONPATH = "."
python scripts/bench_center_register_smoke.py
cd ..
```

In the patch creation environment, 120 measured warm requests returned p50 **4.7 ms**, p95 **7.1 ms**, p99 **8.8 ms**. This includes the in-process FastAPI/TestClient stack and local SQLite. It is **not** real PostgreSQL throughput and is not a production SLA.

After migrating your local Postgres and seeding many farmers, run:

```powershell
k6 run -e BASE_URL=http://127.0.0.1:8000 `
  -e EMAIL=collector@example.test -e PASSWORD=your-test-password `
  -e DAY=2026-11-11 -e RPS=30 -e DURATION=40s `
  dev/load/center_register.k6.js
```

Repeat at `RPS=100`, then `300`. Record measured p50/p95/p99, 4xx/5xx, and server/DB CPU, connection pool and explain plans. The sample threshold `p95 < 300ms` is a **target**, not a measured result. Run mixed read/write load using `dev/load/ecosystem.k6.js` as well. k6 and Docker were not available in the patch creation environment, so production throughput remains unverified.

## Important known boundaries

- This increments the V3 ecosystem pilot; legacy billing/ICICI exports remain unchanged. V3 valuations must still be reconciled with the legacy settlement engine before real bank payments.
- No durable offline queue, camera/LLM scan-to-grid integration, voice-command parsing, or EKOMILK connector is added in this particular patch. Those buttons show explicit pending-integration notices rather than fake success.
- Data access and bank encryption are enforced on the backend. Automated tests include cross-center isolation, multi-tenant checks, idempotency, two-shift collection, correction conflicts, and branch-specific bank suggestions. Test a PostgreSQL migration and load locally before deploying.
