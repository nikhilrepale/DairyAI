# DairyAI V3.12 — Collector Save All, offline queue and recovery

**Incremental patch:** apply after V3.10, V3.10.1 and V3.11, from the repository root. Backend remains FastAPI/SQLAlchemy; frontend remains vanilla JS/Marathi. No Alembic migration required. Existing dairy finance logic and platform admin pages are not replaced.

## What changed

- `frontend/ecosystem/collector-fast.js`: persistent row statuses, offline register, Save All, automatic restore, backup/restore and conflict review.
- `collector-offline.js`: IndexedDB data stores (`meta`, `snapshots`, `drafts`, `pending`), scoped by dairy ID + collector user ID + center ID, with transaction completion awaited for confirmed **device** saves. No JWT/password/bank details stored in IndexedDB.
- The collector login uses the existing `/api/auth/login`. An authorized collector downloads their **assigned center**'s farmer directory using the new paginated `/api/v3/collector/offline/bootstrap` endpoint. The farmer directory is cached for future offline shifts.
- **Save All** queues all valid drafts for the current date/shift, including drafts from earlier register pages. CSV/photo suggestions can be reviewed and queued for all center farmers (not only 50 visible rows).
- **Sync Now** first calls `/api/v3/collector/collections/reconcile` for each queued request, then POSTs remaining rows in batches of 50 to `/api/v3/collector/collections/batch`. Individual successes and conflicts are recorded separately.
- Existing request UUIDs survive reloads and CSV backup/restore. A 409, changed version, mismatched payload, wrong center or disabled farmer goes to manual review; nothing silently overwrites existing records.
- The service worker precaches the collector HTML/JS/CSS and the collector-specific PWA manifest; API responses are never put in the shell cache. Server-acknowledged register snapshots and drafts are cached only in IndexedDB.

## First-time collector preparation (must be online)

1. Owner/platform administrator provisions the collector, assigns a center and registers farmers.
2. Collector signs in online at `/ecosystem/collector.html`. Keep one center per collector. Wait until the farmer directory is loaded and open at least once while connected. On Chrome Android, use browser menu → **Add to Home Screen** or **Install app**. For iPhone, use Safari Share → **Add to Home Screen**. A browser requires HTTPS on a real phone (except localhost on the same machine).
3. Verify on the intended phone that rows render with Wi-Fi and mobile data both disabled. For a new farmer added later, connect the phone once to refresh the cached directory.
4. Use a personally assigned device protected by its OS PIN/lock. Offline access to cached farmer names is intentionally possible without contacting the server, so **do not use this feature on shared or public phones**. Offline access cannot honor a newly revoked authorization until the app reconnects.

## Daily shift workflow

- Enter milk quantities as usual (keyboard, keypad, CSV, photo suggestions or voice). During editing, `मसुदा फोनवर` indicates a local **draft**, which will not auto-post to the server until the collector explicitly saves.
- Tap **जतन करा आणि पुढे** for one row or **सर्व नोंदी जतन करा** for every changed row in the shift, including rows on other register pages. The app waits for IndexedDB transaction completion before showing `फोनमध्ये जतन`.
- `✓ सर्व्हरवर` is displayed only after actual backend confirmation, not while the request is in flight. If the backend is unreachable, keep collecting. Queued work survives browser reload, and the app retries while open when connectivity returns or the user taps **Sync Now**. Background execution while the app is closed is **not guaranteed**.
- At the end of each shift, check **फोनवर बाकी** and **तपासा** counters. Resolve conflicts with the owner; never retry conflicting edits by changing the request UUID. Export **CSV बॅकअप** before clearing any conflicts or changing phone.

## Failure handling and limits

| Event | Behavior |
|---|---|
| Network down / backend 500 / request timeout | Existing queued items remain in IndexedDB; collector can continue entering milk |
| HTTP response lost after server commit | Reconcile uses the original request UUID for CREATE; for CORRECT it checks record ID, quantity and version |
| Per-row conflict / already approved / cross-center access | Mark for manual review; no silent overwrite |
| 401/403 expired or revoked permissions | Keep pending data; login/reassignment is required for synchronization |
| Browser refresh | Rebuild from saved center directory + register snapshots + local drafts/pending |
| Device crash, cleared site data, OS removing browser storage, storage quota exceeded | Local unsynced data **can be lost**; recover only from a separately saved CSV backup, or use emergency paper register |
| Feed sale / farmer registration / financial finalization | Still **online-only**; those actions display an error and never claim offline success |

Browser storage is not a replicated durable server. Requesting `navigator.storage.persist()` improves eviction resistance when granted but does not protect against physical device loss, uninstall, clearing site data, or a broken device. Provide a **daily external CSV backup** and a printed emergency paper register for prolonged outages. Backup files contain farmer personal data: store them in an access-controlled location and delete unneeded copies after reconciliation.

### Backup restoration

Click **बॅकअप परत** and choose a V3.12 CSV generated by this application. The importer checks the matching dairy, collector user and center, farmer ID+roll, date, shift, quantity and request ID. It rejects conflicting existing pending keys and duplicate rows. Restored entries remain **local** until Sync Now confirms them. Ordinary milk-analyzer CSVs are separate; use **CSV आयात** and review the detected rows.

### Production guidance

- Use HTTPS on the public application origin, managed PostgreSQL, JWT secrets, and the standard deployment. Make a verified DB backup before production changes.
- On Android Chrome, test installing the collector-specific PWA; browser install prompts vary. Provide a QR/link to `/ecosystem/collector.html` rather than the owner app root.
- Keep customer records and notifications authoritative on the server. The new API reuses the existing `record_collection()` and `correct_unpriced_collection()` business logic, so rate calculation, idempotency and quality approval remain unchanged.
- The new batch endpoint is **partially committed**: each item is independently saved, and its result appears in `results`. Never assume a successful HTTP 200 means all rows were saved; use `state` per row.
- For old cached clients, reload the collector PWA **while online** after deploying so the new offline shell is installed.

## Commands

```powershell
# From Git repository root
git apply --check .\DairyAI_V3_12_Collector_Offline_Batch_Recovery.patch
git apply .\DairyAI_V3_12_Collector_Offline_Batch_Recovery.patch

cd backend
$env:PYTHONPATH='.'
python -m pytest -q tests/test_collector_offline_sync_v312.py
python -m uvicorn app.main:app --reload --port 8000
```

No migration is added in V3.12. Existing V3.11 migrations must already be applied.

## Manual outage acceptance tests

1. While online, sign in on the actual collector phone and confirm the center and farmers load.
2. Disable network, enter 10 rows and press Save All. Verify `फोनमध्ये जतन` for each row and the pending count.
3. Force-close/reopen the app without internet. Check all 10 rows survive. If a stored token has expired, use **फोनवर जतन नोंदवही उघडा** on this *dedicated* device.
4. Restore network; click Sync Now. Verify all 10 reach `सर्व्हरवर`, with no duplicate collections in the database.
5. Simulate a 500 after 5 server commits but before the batch response; retry and confirm the first 5 are reconciled, not duplicated.
6. Try a previously approved correction or an intentionally colliding farmer/day/shift: it must remain `⚠ तपासा`, never silently replace the server record.
7. Import >50 farmers from CSV; confirm all selected valid rows are queued and transmitted in multiple batches.
8. Export and import a V3.12 backup. Verify the original client request IDs survive and the correct dairy/center checks run.
9. Deny or clear IndexedDB in a test browser. Confirm the collector sees a failure warning rather than a false “saved” notification.

**Known validation limit:** Automated FastAPI tests and frontend JavaScript syntax checks are included. Browser/device offline behavior still requires real Chrome/Android/iOS staging testing; it is not certified by the Python tests alone.
