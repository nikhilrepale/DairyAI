# DairyAI Collector + Farmer Messaging + Firebase patch

Base version: `complete(1).zip` plus the staff WhatsApp/PIN onboarding and staff login diagnostics patches (one of each variant), as used in the `collector_release` baseline. Do **not** apply to a different version unless `git apply --check` succeeds.

## Installation

1. Back up PostgreSQL and the current code. **Do not clear the collector PWA's IndexedDB/offline site data** while unsent entries exist.
2. In the project root:

   ```powershell
   git apply --check .\DairyAI_collector_farmer_FCM_git.patch
   git apply .\DairyAI_collector_farmer_FCM_git.patch
   ```

3. Apply the new Alembic revision on the backend and deploy the backend before publishing the frontend. Run Alembic using **your existing project's Alembic configuration**, for example `python -m alembic upgrade head` if `alembic.ini` exists in your own project. The patch adds `f0a237fe4c11_fcm_farmer_device_tokens.py` (parent `e8c9a74b21af`). This migration creates device-token/receipt tables, preserving a pre-existing legacy token table. If an earlier manual `dairy_push_tokens` table exists, leave it in place. Verify `alembic current` points to the new head.
4. Deploy **all frontend assets** and the updated `/service-worker.js` to the same public HTTPS origin. Accept the available PWA update, then close/reopen the app. Avoid a refresh when unsent collector entries are open; confirm they are stored first.

## Collector flow

- Two tabs: `＋ दूध नोंद` (entry) and `आजच्या नोंदी` (status).
- Roll/name search is local after the centre's offline directory has been downloaded; it does not request 3-day history on every keystroke.
- Save first commits to IndexedDB and immediately returns to the next farmer. It only says `फोनवर जतन` until acknowledged by the server.
- Today status separates `फोनवर जतन`, `पडताळणीसाठी पाठवली`, and `अंतिम · लॉक`; finalization is enforced by existing backend state/version checks.
- Edit a server-confirmed, unfinalized entry from today's list. On offline devices, edit the pending local entry and sync when online. Conflict rows require manual review.
- Offline queue automatically retries when online, when the app opens, and while the app remains visible. **Background delivery after closing the PWA is not guaranteed.**
- Voice and photo scan buttons have been removed from the entry screen. Feed/CSV and other advanced operations remain behind `⋯`.

## Farmer inbox

- Tap the entire message row to show details immediately in a Marathi sheet (not a browser alert or a second "details" link).
- Milk entry details are then upgraded asynchronously with shift, litres, FAT, SNF, rate and amount; if the server fails, the original message stays visible.
- Broadcasts and milk notifications share one newest-first inbox, visible from the bell; unread counters are stored **per device**.
- Old messages beyond 10 days are hidden in the UI; financial entries are retained in the DB.

## Firebase Cloud Messaging — setup required

The patch integrates web push, device-token registration, a same-origin service-worker config, a farmer status API, and a standalone delivery worker. **It cannot activate Firebase without your project's credentials and a running worker.**

1. In Firebase console, create a Web app, enable Cloud Messaging, and obtain a **Web Push VAPID public key**. Generate a service account JSON file and keep it only on the server (never commit or serve it).
2. Configure the API and worker's environment:

   ```ini
   FIREBASE_WEB_CONFIG_JSON={"apiKey":"...","appId":"...","messagingSenderId":"...","projectId":"...","authDomain":"..."}
   FIREBASE_VAPID_PUBLIC_KEY=...
   FIREBASE_SERVICE_ACCOUNT_PATH=/private/path/to/firebase-service-account.json
   DAIRYAI_PUBLIC_URL=https://your-public-dairyai-domain.example
   ```

3. Install `firebase-admin` on the backend environment. For example `python -m pip install "firebase-admin>=6.5,<8"`.
4. Start **one separate delivery worker** alongside FastAPI, supervised by your hosting provider/process manager:

   ```bash
   cd backend
   python -m app.services.fcm_push --loop --interval 5
   ```

   For a one-off check, run `python -m app.services.fcm_push --once`. Do **not** start the worker inside every Uvicorn process; outbox locks/receipts reduce duplicate attempts, but FCM does not provide exactly-once delivery guarantees.
5. In the installed Android PWA, open the bell and accept browser notification permission (or select `सूचना सुरू करा`). System permission cannot be silently forced. The backend `/api/v3/push/status` endpoint (farmer authentication required) reports whether web config, service credentials and device registration exist, and whether the latest notification was delivered.
6. Record a real milk entry, then check (a) the farmer inbox, (b) `/api/v3/push/status`, (c) worker logs, (d) background push on the phone.

**Privacy/security:** FCM public config and public VAPID key can be served to browsers; the service-account JSON is secret. Never print PINs, authorization tokens, device tokens or service-account contents in logs. Delivery isn't guaranteed if the user denies permission or their browser/device blocks background notifications. The in-app inbox remains authoritative.

## Validation performed for this patch

- `node --check` for collector, farmer and service-worker JS.
- Python compilation for touched backend modules and migration.
- Existing staff activation/login JS regression tests and owner/collector API smoke tests passed.
- SQLAlchemy SQLite in-memory metadata creation passed (including new FCM token and receipt tables).
- `git apply --check` and a dry-run apply to a fresh baseline will be performed before publishing the patch.

Not tested here: live PostgreSQL migration, real device IndexedDB and browser behaviour, Firebase console credentials or live FCM delivery. Stage and verify those separately before distributing to a dairy.
