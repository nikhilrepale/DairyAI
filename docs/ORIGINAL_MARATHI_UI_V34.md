# DairyAI V3.4 — Original Marathi UI retained

Applies AFTER V3.3 patches 11–13. No new Alembic migration is required.

## What changed

- The original compact **नवीन शेतकरी** modal stays in place: roll, full name, phone, village.
- Optional collapsible section: collection center, government Farmer ID, milk/savings category (गाय 1 / गाय 2 / म्हैस), bachat per litre, annual interest, actual Cow IDs (separate from categories), PAN, and *Aadhaar last four only*.
- Existing optional bank details remain grouped separately, with saved **bank + branch** suggestions that fill IFSC when the exact branch is selected. Encrypt account/PAN server-side; never store full Aadhaar.
- New farmer creation uses one backend transaction, creates center assignment and farmer financial profile; no half-created bank or profile records.
- Restored original dairy owner navigation; remove redundant competing spreadsheet/farmer register tabs.
- Owner Entries spreadsheet has distinct **दूध नोंदी**, **पशुखाद्य विक्री**, and **संपूर्ण चालू टर्म** views in the same familiar workspace.
- **F** focuses roll-number search; **N** opens a quick entry; arrows/Tab navigate cells, Enter saves; F2 edit; Ctrl+S saves changes. The global N/F shortcuts do not override normal typing inside form inputs.
- Pending testing queue shows summary per center; selecting one loads pending/untested collections. Synced collector milk therefore appears here automatically after the server accepts the record.
- Term view allows owner to inspect approved and untested records from the current term. Correcting a PRICED entry requires a reason, version check, recalculation and audit. Changes to finalized legacy billing periods are denied.
- A committed correction also writes to the V3 farmer inbox and transactional outbox. **FCM push delivery is NOT implemented** in this patch. Device notifications require a separately deployed worker and push-token integration.

## Critical limitation

The newer V3 valuation stream still must be reconciled with legacy 10-day billing and the ICICI payment export before real financial payouts. Bank export is not changed by these patches. Original screenshots/data shown in the review are demo fixtures; they are not real farmer records.

## Run locally

```powershell
cd backend
python -m alembic upgrade head
python -m pytest -q
python -m uvicorn app.main:app --reload
```

Visit `/ecosystem/entries.html` for owner milk / feed / term grid, and the original owner app `/` for farmer registration and management. The browser demo is `/ecosystem/entries.html?demo=1` and uses fictional records.

To verify UI shortcuts and produce screenshots against your local server:

```powershell
python -m pip install playwright
python -m playwright install chromium
python dev/test_original_ui_v34.py --base http://127.0.0.1:8000
```

## Minimum local validation

1. Assign a collector to center A; create milk from mobile. Confirm owner sees the entry in center A's **तपासणी बाकी** filter, and not center B's queue.
2. Open owner spreadsheet, search roll with F, input FAT and SNF, approve, check server-computed ₹/L and amount.
3. Press N, create new milk, then edit a previous day within the open term. Confirm audited history and farmer in-app notification; do not assume phone push arrived.
4. Open Farmers → नवीन शेतकरी; create with four basic fields, then repeat with optional government ID, savings category, Cow IDs and bank+branch. Confirm masked bank/PAN/Aadhaar display.
5. Open पशुखाद्य विक्री separately, ensure inventory and farmer debit change only on successful save.
6. Finalize a term in a test database and verify late edits to locked financial records are rejected.
