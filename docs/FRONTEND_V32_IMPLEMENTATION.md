# DairyAI V3.2 Frontend API integration

This is an incremental patch set over **V3 ICICI + LLM scanning + Ecosystem 01–03 + Center/Keyboard/Bank 04–06**. The existing `frontend/index.html` owner billing system is retained. API and UI use the existing authentication; `BANK_DATA_KEY` must remain unchanged.

## Screens

| Screen | URL (by default under `/ecosystem`) | Role |
|---|---|---|
| Collector mobile register | `/ecosystem/collector.html` | COLLECTOR |
| Owner PC testing grid | `/ecosystem/owner.html` | OWNER / MANAGER / TESTER |
| Owner farmer register, bank, Cow IDs, bachat | `/ecosystem/farmers.html` | OWNER / MANAGER |
| Farmer self-service, notifications inbox | `/ecosystem/farmer.html` | FARMER |
| Existing full owner experience (settlement + ICICI export) | `/` | Existing owner roles |

Use `?demo=1` on the collector, owner and farmer screens for fictional previews only. Demo actions do not write to your database.

## What's actually wired

- Collector: center-specific paginated register and quick roll prefix search, morning/evening, previous 3 days, arrow/Enter/F2/Tab navigation, numeric keypad, save/correct if not priced, center-scoped farmer registration, inventory-backed पशुखाद्य sales.
- Collector photo: selecting/taking a JPG/PNG calls `POST /api/v3/collector/scan-preview` with existing OCR provider. Preview contains only matches for the collector's center and no account or sensitive identity data. Rows are *drafts* until selected for review and saved individually. Ambiguous/duplicate results start unchecked. Only rows currently shown in the grid can be filled; adjust search/page for other rows. Live Gemini extraction may be slow; the frontend aborts at 60s.
- Collector CSV: exported .csv/.tsv files with headings for roll/code and litres/quantity can be reviewed and merged into displayed rows. It does **not** connect to EKOMILK hardware directly, or import its undocumented proprietary binary format.
- Voice: Chrome/Android Web Speech recognition, when available, turns supported phrases such as “रोल नंबर १०१ लिटर ८.५” into a **draft**. Interim transcript is visible; user confirms before saving. Not offline-guaranteed, and not guaranteed supported on every phone.
- Owner: center/date/shift-scoped quality grid, in-row FAT/SNF approval, server calculates rate/amount; center creation and collector assignment form; link to fuller farmer master.
- Farmer master: separate Cow IDs (official livestock identifiers) and COW1/COW2/BUFFALO **milk bachat categories**; government Farmer ID, encrypted PAN, only last four Aadhaar digits, bank account with saved branch+IFSC suggestions, farmer-app and collector account pilot provisioning.
- Farmer: private profile, milk earnings and durable in-app notifications. Print/Save-as-PDF via the browser generates an **unfinalized earnings statement only**. It does NOT generate an official settlement bill.

## What remains outside this patch

- Direct EKOMILK USB/RS-232 connector (device protocol/sample export required).
- Reliable background push delivery to farmer device (FCM registration, worker, outbox retries, permissions, and installation needed). Existing inbox records are functional; a push notification is **not** guaranteed yet.
- Durable encrypted offline local queue for collector, along with sync conflict resolution. The UI explicitly labels unsynced drafts; don't exit until saved.
- Reconciliation of V3 individual milk valuations with the V2 final bill and ICICI bank payment export. Do not use V3-only calculated earnings for final bank payments yet.
- Bulk approval of all scanned rows in one transaction (currently draft-fill plus explicit individual saves).

## Verify

After backing up the DB, nothing new needs an Alembic migration for this patch, because it reuses the V3.1 schema. Run:

```powershell
cd backend
python -m alembic upgrade head
$env:PYTHONPATH='.'
python -m pytest -q
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

On local PostgreSQL, test the owner grid with `k6 run -e EMAIL=... -e PASSWORD=... -e RPS=30 -e DAY=2026-11-11 dev/load/owner_quality_grid.k6.js` (run from repository root). Repeat at 100 and 300 RPS. Sample p95 target is <300ms on local machine; **no actual PostgreSQL load result has been measured in this environment**.

Browser smoke script `python dev/tests/browser_ecosystem_v32.py` uses Playwright + Chromium and a local fake API server; it never writes real data. Install Playwright browsers as needed: `python -m playwright install chromium`. Browser execution was blocked by the automated build environment's network/navigation policy; please run on your PC. This does not imply the browser tests passed here.

## Data security

- The collector scan endpoint matches by roll against assigned-center farmers only; rejects oversized/non-image files, does not persist scanned raw images, does not post collection values without separate save.
- The farmer self-profile API returns no PAN, Aadhaar, phone, or account number.
- Encrypted bank accounts remain in the existing V2 bank service; suggestions contain bank name, branch, IFSC only (no account number).
- Collectors cannot access the owner quality grid or owner farmer-profile routes.

The role HTML/CSS/JS pages are mounted at `/ecosystem` by default in the FastAPI application. The pages contain no server-side private data; the API continues enforcing authentication, role, center, and tenant permissions. Legacy dairy-wide scans are restricted to management roles to prevent collectors reading another center's archived photos.
