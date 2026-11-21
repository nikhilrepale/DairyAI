# DairyAI V3.8 — Farmer full editor + adjustable rate chart + SQLite recovery

This incremental Git patch applies **after V3.7** (`f73a9c514e60`). It modifies the original `/` Marathi application, not the separate ecosystem mockups. It retains existing `पशुखाद्य`, ten-day billing and V3 Check/Ready/Send workflows.

## Why `customers.whatsapp_phone` failed

V3.7 introduced a new column. SQLAlchemy now selects it when a `Customer` is joined into the owner check register. If the application and migration use different SQLite files, or Alembic's revision was advanced while the schema wasn't, the query fails. Do not delete `dairyai.db`, manually edit `alembic_version`, or run `alembic stamp head`.

A new additive migration `a87c6d13e492` follows `f73a9c514e60`. It **checks whether the column exists** and adds it only if missing. If V3.7 was never applied, Alembic applies it first, then the repair no-ops. Older historical migrations must still be present.

### Safe Windows PowerShell steps

1. **Stop Uvicorn**, open a terminal in your real `backend` folder (the one that serves `127.0.0.1:8000`), activate the venv and back up your SQLite file. With a relative database path, launching from a different directory changes which SQLite file opens.
2. `python scripts/verify_upgrade_v38.py` prints the resolved SQLite file, whether the column exists, and the database's recorded revision. It only reads the database; missing column exits with status 2.
3. `python -m alembic heads`, then `python -m alembic upgrade head`.
4. `python scripts/verify_upgrade_v38.py` (now both tables and column should be True).
5. `python -m pytest -q tests/test_complete_farmer_v38.py` and `python -m uvicorn app.main:app --reload`.
6. Browser: `Ctrl+Shift+R` once after restart to refresh the PWA assets.

For the default path in a `backend` directory, the backup command is `Copy-Item .\dairyai.db .\dairyai.db.backup` (only if that is the resolved database in step 2). The app must not be running while making a file-copy backup. For PostgreSQL use your normal consistent `pg_dump` backup instead.

If Alembic reports a **missing revision**, restore the missing historic migration file; the V3.8 migration is not a substitute for it. If it says **duplicate column/table** on an *older* migration, stop rather than stamp or remove the table; that requires inspecting the actual schema and history. The repair also does not address a wrong `DATABASE_URL` automatically.

## Farmer master editor

* Open **शेतकरी** and click any row or its edit pencil. The modal preloads roll (read-only), name, phone, WhatsApp, village, center, government Farmer ID, savings category, savings/litre, interest, effective date, livestock Cow IDs, PAN saved status, Aadhaar last four and verification.
* **सर्व तपशील जतन करा** calls a new tenant-scoped, OWNER/MANAGER-only `PUT /api/v3/owner/farmers/{id}/complete`, with the profile's expected version. Contact/center/identity/savings changes commit atomically and are audited. Stale profile version returns 409; reload before retry.
* Bank data is displayed in a collapsed section with a masked account only. Its separate save reuses the existing encrypted bank endpoint and does not clear other unsaved edits. A new account number and confirmation must both be supplied to replace the stored account. The API never returns plaintext PAN or the complete account number.
* A completed ten-day bill is not retroactively changed by editing master settings. The existing finance reconciliation warning for V3/V2 is still applicable.

## Rate matrix editor

* **दर पत्रक → ✎** displays FAT and SNF coordinate lists directly, plus **＋ FAT**, **＋ SNF** and **तक्ता अद्ययावत करा**. Example FAT values `3.5, 3.6, 3.8, 4.5` and SNF values `8.4, 8.5, 8.6, 8.9`.
* Coordinates are sorted, validated and deduplicated by decimal value. Editing either list supports removing a row/column. The grid preserves existing rates where coordinates remain, including equivalent numeric formatting (`3.5000` = `3.5`). Newly introduced cells stay blank and must be entered before saving.
* Saving creates a **DRAFT new rate-chart version**; it does not mutate the active one. Activate explicitly after review, and ensure its effective date and interpolation policy are correct. The server still calculates financial rates deterministically.

## Validation performed in the patch creation environment

- SQLite Alembic upgrade from initial revision through V3.7, then deliberately drop `customers.whatsapp_phone`; V3.8 repair restored the missing column.
- Backend tests: V3.8 editor, V3.7 register, V3.6 owner workflow, original bank/finance/center/legacy UI workflows.
- Browser smoke test: preloaded full editor; edit/save request; original matrix from 3×3 to 4×4; existing rates preserved, new cells empty, save request has 16 entries; JavaScript page-error check.

**Not validated:** migration/latency on the user's actual Windows SQLite database or PostgreSQL, real customer data and production push delivery. Backups and local verification remain mandatory.
