# DairyAI V3.6 — Single-patch Marathi owner workflow

This release is based on the **user-supplied current source files** and keeps the
original `frontend/index.html`, `/app.js` and `/styles.css` as the main UI.
No replacement app, new framework or preview-only navigation is introduced.

## Workflow

1. **मुख्यपृष्ठ (Home)** opens the current ten-day term and shows *only sent V3
   individual milk earnings* in a farmer-wise table. Selecting a farmer opens
   every morning/evening collection in that date range. The existing Billing
   navigation remains available for the old settlement system.
2. **दूध नोंद (Milk)** defaults to the Asia/Kolkata business date and shift.
   Enter farmer roll + litres, or take/upload a milk-register photograph. Both
   route eligible values to **Check**. The image extraction and its uncertain-row
   correction UI remain in the project. Cattle-feed sales/stock remain separate.
3. **दूध तपासणी → काम बाकी (Check)** shows center-specific unpriced collections
   from collectors and manual/scan entries. FAT/SNF and litres can be edited
   inline. On the last column, Enter moves the valid row into **Ready**; the
   backend selects the active chart and calculates money using Decimal.
   The last three earlier collections for all visible farmers are fetched in
   a **single bulk window query** and remain in browser memory while moving rows.
4. **पाठवायला तयार (Ready)** is editable, and one Send All request queues one
   farmer inbox message plus one outbox event for each ready collection in the
   selected date/shift/center. Entries move to SENT, visible on Home.
5. Corrections to previously SENT values require a reason, record an audit,
   update the rate/amount and return the row to READY for a later correction
   notification. Records in finalized V2 billing periods cannot be edited.

## Shortcut behavior

- `F` → focus roll search; `N` → quick new milk modal.
- `↑ ↓ ← →` / `Tab` → move between grid cells.
- `Enter` → next cell; on **तयार करा** → calculate and prepare the current row.
- `F2` → native caret editing; `Esc` → leave caret editing.
- `Ctrl+S` → prepare the focused row (not the whole batch).
- No checkbox-based row selection.

## Apply

The single patch was generated against a Git baseline containing the uploaded
files under the usual paths (`backend/app/`, `frontend/`). From the repository root:

```powershell
# Commit or stash your own uncommitted changes first.
git apply --check .\DairyAI_V3_6_Original_UI_Check_Ready_Send.patch
git apply .\DairyAI_V3_6_Original_UI_Check_Ready_Send.patch
cd backend
python -m alembic upgrade head
python -m pytest -q tests/test_owner_workflow_v36.py
python -m uvicorn app.main:app --reload
```

Back up your database *and secrets* before Alembic. Only apply the patch to the
files you uploaded; if your current working tree differs, use `git apply --check`
before changing anything. Never overwrite a changed `.env` or bank encryption key.

## Known boundaries and verification

- The V3 milk earnings table **is not** the financial settlement or ICICI bank
  payout. The existing V2 billing remains separate until reconciled. Home no
  longer blocks on the V2 per-farmer term-board query, preventing misleading
  merges of independent milk-credit streams.
- **Phone push delivery is NOT wired**. Send All creates persistent in-app
  notifications and outbox events, but needs a dedicated push-token/FCM worker.
- A photo is processed by the existing configured OCR/vision provider; unclear
  extracted rows must be reviewed. Direct EKOMILK machine connection is not added.
- Collector's durable offline queue is not implemented; do not imply a device
  draft was safely synced without a server acknowledgement.
- Dates are chosen automatically for normal entry; the owner can select a
  previous *single date* in Check for delayed testing and can select a past
  term on Home. The default shift switches at 14:00 IST; move this threshold to
  the dairy's settings when configurable operating hours are added.
- Existing V3.4 tests supplied in the previous consolidated package expect
  `center-queue`, `entry-register`, and `term-entries` endpoints that **were not
  present** in the uploaded `ecosystem(1).py`; those legacy tests are not
  evidence that this patch removed these endpoints. They need baseline version
  reconciliation separately.
- The new tests verify collection → ready → send, no premature earnings inbox
  event, duplicate send safety, correction reason, center/role security,
  idempotent manual entry and low-confidence scan rejection.
- Browser screenshots were rendered from the modified real HTML/CSS/JS using
  fictional API data. They do **not** demonstrate live phone push or networked
  browser/API integration. A live PostgreSQL k6 result has **not** been measured.

## Performance validation

The Check API uses one bounded collection query and a single windowed query to
prefetch the three previous records for every visible farmer. Home uses one
SQL group-by term API. Supporting indexes include `idx_v3_workflow` and the
existing farmer/date index. No Redis is required for the first pilot.

Run the included read-only k6 test against a local PostgreSQL test database:

```powershell
k6 run -e BASE_URL=http://127.0.0.1:8000 `
  -e EMAIL=owner@test.local -e PASSWORD=your-test-password `
  -e DAY=2026-11-13 -e RPS=30 -e DURATION=40s `
  dev/load/owner_workflow_v36.k6.js
```

The sample p95 < 300 ms threshold is a **target**, not a measured result.
Measure on PostgreSQL with 250, 2,500 and 10,000 farmers and retain p50/p95/p99,
CPU, connection-pool waits, query plans and error rate.
