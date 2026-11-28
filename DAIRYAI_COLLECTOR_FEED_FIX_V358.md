# DairyAI collector cattle-feed hotfix (v358)

**Base:** `complete(2).zip` (the upload dated 22 Nov 2026). Apply from the project root containing `backend/` and `frontend/`.

## Confirmed defects corrected

1. **Wrong farmer lookup / no response on tap.** The feed-picker supplied `Customer.id`, but the UI looked it up as an index into a paginated milk register. It could silently return or select the wrong farmer. Feed picker now resolves the actual customer record and passes it to the feed sale function. The milk register's current selection is not modified.
2. **Stale offline status blocks feed unexpectedly.** The UI rejected attempts solely because a previous API call marked the server unreachable. A new feed action now attempts a real request whenever the browser reports connectivity and a login token exists.
3. **Errors hidden behind the modal.** Feed save failures now appear inside the form. Out-of-stock, no products, bad quantities, and backend errors are shown before any success acknowledgement.
4. **Potential double sale after response loss.** An in-flight save disables repeat submissions; a retry of the unchanged sale uses the same idempotency key. The backend already guarantees idempotent feed sales with that key. A changed order gets a fresh key.
5. **Backend account creation 500.** `app/routes/ecosystem.py` referenced `Customer` without importing it. Added the missing import.

## Preserved behavior

- The collector can **create** cattle-feed sales but **cannot modify or void** them.
- Stock, farmer ledger and a targeted farmer notification are committed together by the existing feed-sales backend.
- Firebase delivery still requires working FCM credentials, push subscriptions and the background worker; this patch does not claim to configure FCM.
- A feed sale is **not queued offline** because stock and price must be validated on the server.
- Existing milk-entry/offline sync, 10-litre unusual quantity warning and owner corrections are unchanged.

## Install

```powershell
# In your DairyAI repository root
 git apply --check .\DairyAI_collector_feed_fix_v358_git.patch
 git apply .\DairyAI_collector_feed_fix_v358_git.patch
```

Restart/redeploy backend and static frontend. For an installed PWA, reopen and accept an update (or refresh if it has not detected the new service worker); the shell cache is now `dairyai-shell-v358-feed-fix`.

**No new migration is included.** If your previous cattle-feed notification migration has *not* been applied, apply your current Alembic migrations before testing sales:

```powershell
cd backend
python -m alembic -c alembic.ini upgrade head
```

## Verify manually

1. Log in as an existing collector assigned to a centre.
2. Tap **पशुखाद्य विक्री**, search for a farmer by roll number (including one whose database ID is much larger than its list position), tap the row and check the displayed name/roll.
3. Select an available product, enter a quantity within stock and check the estimated amount.
4. Save. The confirmation must contain the **same farmer roll**, receipt/sale ID, and the server-calculated amount. Confirm the stock decreases and the farmer receives an inbox notification.
5. Try selling too much stock: an inline red warning must appear and the server must not get a sale.
6. Simulate a network interruption on saving: the form remains visible; retry the unchanged order. Do not create two ledger debits.
7. Confirm the collector has no feed edit/void UI, while the owner can correct feed sales.

## Automated tests used

```powershell
node frontend/tests/test_collector_feed_fix.cjs
cd backend
$env:PYTHONPATH = '.'
python -m pytest -q tests/test_feed_collector_ui_regression.py tests/test_center_bank_keyboard_api.py tests/test_ecosystem_flow.py
```

At patch creation these returned **4 browser-script regression cases** and **12 backend API tests** passing using an in-memory/test SQLite database. Actual mobile PWA + production PostgreSQL have **not** been tested.

**Other test notes:** The older `test_collector_offline_sync_v312.py` suite constructs outdated bearer tokens without the newer credential fingerprint and currently fails a bootstrap assertion. `test_feed_reassign_void_v331.py` expects old `DairyBroadcast` records, while current feed changes create `V3Notification`/outbox rows. Do not weaken authentication or notification logic merely to satisfy those outdated tests; update their fixtures separately.
