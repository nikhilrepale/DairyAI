# DairyAI V3.7 — Full Marathi Farmer Master Register

This patch applies **after** the V3.6 `DairyAI_V3_6_Original_UI_Check_Ready_Send.patch`, to the same source tree. It changes the **existing main application** at `/` → **शेतकरी**, not a separate demo page.

## Visual workflow

- Show all available farmer master fields as a dense spreadsheet-like table with sticky roll number and name.
- Horizontally scroll to additional banking and account columns. On desktop use `Shift + mouse wheel` if supported or the bottom horizontal scrollbar.
- `F`: jump to farmer search; search by roll, name, or village (prefix matching); center filter; next page loads 250 at a time.
- `↑`/`↓`: move between focused farmer rows; `Enter`: open the existing farmer details/modal. `N`: keep the existing compact new-farmer dialog.
- Edit contact/optional WhatsApp number using the pencil on the right; existing government ID, milk category, savings, bank, Aadhaar and PAN editing paths remain.
- The separate `/ecosystem/farmers.html` page remains unchanged.

## Data and privacy

One authenticated owner/manager endpoint `/api/v3/owner/farmer-register` joins farmer, profile and center and makes grouped advance, saved balance and ledger queries for the page. Server pagination is bounded to 250; there is **no N+1 query for each farmer**. The endpoint includes center, code, name, phone, optional WhatsApp phone, village, savings class (COW1/COW2/BUFFALO), anamat/bachat per litre, annual interest, advance outstanding and installment, accumulated anamat, legacy ledger balance, government farmer ID, official Cow IDs, masked bank details and verification.

PAN is **never returned** (only `pan_configured`); Aadhaar remains **last four digits only**; bank account numbers are masked at source. Owner/manager permissions are enforced by FastAPI, not just the frontend.

The displayed `ledger_balance` reflects the existing legacy settlement ledger, **not an integrated V3 term payout**. The patch does not reconcile V3 valuations and existing ICICI exports.

WhatsApp-specific numbers are optional. Existing accounts have blank WhatsApp contact until set. For the existing account-sharing endpoint, a configured WhatsApp number is used in preference to the normal phone; the endpoint still uses its existing messaging adapter and does **not** claim a message has actually been delivered in click-to-chat mode.

## Upgrade safely (Windows PowerShell)

1. Stop the server and back up the actual database. Check `DATABASE_URL` and the path resolved by `app.database.engine.url.database`. **Do not delete** your working DB.
2. Confirm your V3.6 migration graph already includes `d4c92671ad50`, including its predecessor `b49d2a77c233`. If your previous missing-revision issue remains, restore that migration with the separate recovery package before proceeding.
3. From your repository root, apply the Git patch.
4. From `backend`, run `python -m alembic upgrade head`. This adds nullable `customers.whatsapp_phone` and preserves old numbers.
5. Run `python -m pytest -q tests/test_farmer_master_register_v37.py`, then start Uvicorn in the **same backend folder and database environment**.
6. Hard-refresh the browser (`Ctrl+Shift+R`) if the old cached UI persists. The patch changes the service worker cache ID to `dairyai-shell-v37-farmer-register`.

## Validation in this build

- 13 targeted test cases passed (`test_farmer_master_register_v37`, `test_center_bank_keyboard_api`, `test_owner_workflow_v36`).
- Separate clean SQLite Alembic migration to `f73a9c514e60` passed.
- Chromium browser screenshot smoke test with fictional records passed; visual sample is **not** a real farmer database and not a PostgreSQL load measurement.
- The complete historical suite is **not clean** because an existing V3.4 regression test expects `/api/v3/owner/center-queue` which was not present in the uploaded V3.6 backend. This patch does not fake or change that unrelated API.
