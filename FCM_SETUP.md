# DairyAI farmer UI + Firebase Cloud Messaging

## Before deployment

1. In Firebase Console create a Web app, enable Cloud Messaging, and generate a **Web Push VAPID public key**.
2. Obtain a Firebase Admin service-account JSON from a secure Firebase project administrator. **Never commit it or put it in the frontend.**
3. Apply `backend/migrations/manual_fcm_push.sql` to the existing PostgreSQL database. Confirm the existing table names (`users`, `dairies`, `customers`) match your deployment.
4. Install backend dependencies with `pip install -r backend/requirements.txt`.
5. Set environment variables in the backend runtime:

```
FIREBASE_WEB_CONFIG_JSON={"apiKey":"...","authDomain":"...","projectId":"...","appId":"...","messagingSenderId":"..."}
FIREBASE_VAPID_PUBLIC_KEY=your_web_push_public_key
FIREBASE_SERVICE_ACCOUNT_PATH=/secure/path/firebase-service-account.json
DAIRYAI_PUBLIC_URL=https://your-actual-hostname
```

6. Deploy frontend, backend, and `/service-worker.js` to the **same HTTPS origin**. The PWA uses its existing root service worker for FCM. On the phone, enable browser notifications and grant the permission from the in-app **सूचना सुरू करा** button. Browsers do not allow forcing permission.
7. Run the outbox sender regularly (for example, every minute) in a separate scheduled process from the backend directory:

```
python -m app.services.fcm_push
```

This is a one-batch command, not an always-on scheduler. It requires a configured Firebase service account and internet access. Do not run multiple overlapping senders without adding row-locking/claim logic. Confirm the service worker is active and device token is stored before expecting delivery. Existing outbox records are retained until delivered to registered devices.

## Expected behaviour

* Three bottom tabs: मुख्य, नोंदी व बिल, माझे खाते.
* A bell in the header opens the messages screen; unread milk notices remain visible until opened on **this device**. The read indicator is local to the device and is not yet synced between devices.
* Tapping a milk notice opens a Marathi details sheet rather than a browser alert.
* The outstanding advance is derived from `advance_rates[].outstanding` in the existing farmer-self term endpoint.
* The database inbox remains the source of truth even if push is denied or fails.
* Firebase push works only after the external Firebase project is configured and the outbox worker runs. **Push cannot be compulsory**: browsers/users can deny or mute it. The in-app unread badge is the fallback.

## Limitations / production hardening

* The sender is a basic at-least-once worker; retry, token expiry, parallel worker coordination, and idempotent dispatch should be hardened before large-scale rollout.
* Farmer broadcast messages from a separate messaging route are not automatically pushed by the V3 milk-notification outbox.
* The frontend uses the Firebase CDN; self-host those SDK scripts if offline-first loading is required.
* Revisit server-side read receipts if farmers sign in from multiple phones.
* Test on a staging Firebase project with a real Android Chrome installed PWA, background and foreground.
