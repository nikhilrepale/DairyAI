# DairyAI V3.24 — DC1 Demo OTP, Owner Center/Collector Management, Farmer Live Inbox

This patch is intended for the **current backend and frontend source after V3.23**. It does not reapply V3.19–V3.23, overwrite the farmer CSV, reset the database, change Gemini, or require a database migration.

## 1. Apply from your DairyAI_V2 project ROOT

Open PowerShell in `C:\Users\Swapn\Downloads\DairyAI_V3\DairyAI_V2` (the folder containing `backend` and `frontend`). Make a Git commit or backup of your current local changes before applying. Copy the downloaded `.patch` into this folder.

```powershell
# Check first; do not force or use --reject if this fails.
git -c core.whitespace=cr-at-eol apply --check .\DairyAI_V3_24_Demo_OTP_Owner_Centers_Farmer_Live_Alerts.patch

git -c core.whitespace=cr-at-eol apply .\DairyAI_V3_24_Demo_OTP_Owner_Centers_Farmer_Live_Alerts.patch
```

The changes are limited to `backend/app/routes/{onboarding,centers}.py`, `frontend/{app.js,service-worker.js}`, `frontend/ecosystem/{app.js,farmers.js}`, and two new tests. Existing V3.20/V3.22 seed scripts remain unchanged. If `git apply --check` reports a mismatch, **stop and share its exact output**. Your local source might differ from the uploaded source or V3.23 might not have been applied.

## 2. Configure a FIXED DEMO OTP (development only)

In `backend/.env` (not `.env.example`), retain your existing `JWT_SECRET_KEY` and `OTP_HASH_PEPPER` (both independently generated strong secrets). Add:

```dotenv
DAIRYAI_ENV=development
OTP_DEV_ECHO=1
DAIRYAI_DEMO_FIXED_OTP_ENABLED=1
DAIRYAI_DEMO_FIXED_OTP=123456
```

The fixed code **123456** works **only** for existing, active `DC1` customers with exact roll/phone matches:

| Demo roll | Phone | OTP |
|---|---|---|
| `DEMO-NIKHIL` | `8805926634` | `123456` |
| `DEMO-02` | `7020444988` | `123456` |

The normal challenge ID, five-minute expiry, rate limiting, attempt limits and farmer-login relationship still apply. Unregistered users cannot log in with this code. This feature is **disabled unless all development flags are set**. Never expose this development server on the public Internet or use the fixed OTP for real farmers. Disable it afterwards by removing the flags or setting `DAIRYAI_DEMO_FIXED_OTP_ENABLED=0` and `DAIRYAI_ENV=production`, then restart.

**Existing demo accounts:** They must already have been seeded with the correct roll codes, phones, and `V3FarmerLogin` records. If they have not been seeded, first use your previously installed V3.22 setup after checking its dry-run; this patch does not create them.

## 3. Start the backend and open the screens

From your **backend** folder:

```powershell
py -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Use the following URLs:

- **Main owner dashboard:** `http://localhost:8000/`
- **Owner center management:** Owner dashboard → **केंद्रे व संकलक / Centers** (no Platform Admin redirect)
- **Full owner farmer management:** `http://localhost:8000/ecosystem/farmers.html`
- **Collector:** `http://localhost:8000/ecosystem/collector.html`
- **Farmer:** `http://localhost:8000/ecosystem/farmer.html`

To create a center, sign in as a `DC1` **OWNER** or **MANAGER**, open **Centers**, click **Create Center**, and choose code and name. `CC1` already exists; choose a **new** code for another center. To create a collector, click **Add / Assign Collector**, choose a center, enter name and mobile number. The collector can use the **phone OTP** form (different from the fixed farmer code). In development with `OTP_DEV_ECHO=1`, that generated collector OTP is shown on the collector screen. An existing collector can be reassigned to a different center using the same menu, without asking for a User ID.

## 4. Demo owner notification -> farmer

1. Open owner dashboard `http://localhost:8000/` and sign in as a DC1 owner.
2. Open **संदेश / Messages**, choose all farmers or center `CC1`, enter a message, and click **Send**.
3. In a **separate browser session or incognito window**, open the farmer URL and sign in with `8805926634`, code `123456`, and dairy `DC1` if needed.
4. Keep the farmer page visible. The owner message appears under **डेअरीचा संदेश** AND **नवीन सूचना** within approximately **8 seconds** (or use **↻ संदेश तपासा**).
5. Optional: click **ब्राउझर सूचना सुरू करा** on the farmer page to grant permission for a browser alert when a new message arrives **while the page is open**. On mobile, native browser alert support differs by browser and requires a secure context (HTTPS or supported localhost).

Messages are stored in `DairyBroadcast` / `DairyBroadcastRecipient`, scoped to DC1 and selected farmers. This patch **does not implement background Web Push when the app is closed**—that needs service-worker push subscriptions, VAPID keys, a delivery worker and a migration. It does not send automatic SMS or WhatsApp messages. It does provide live in-app updates to an open farmer page without a third-party messaging service.

## 5. If you cannot log in

- First check `py scripts/setup_dc1_cc1_demo.py --report` (in `backend`). Verify the two test roll codes and the new mobile number. If the farmer link has not been provisioned, finish the V3.22 setup first.
- Check the correct `backend/.env` was loaded; restart FastAPI **fully** after modifying it. Check `DAIRYAI_ENV`, `OTP_DEV_ECHO`, `DAIRYAI_DEMO_FIXED_OTP_ENABLED`, `OTP_HASH_PEPPER`, and `JWT_SECRET_KEY`.
- A fixed code cannot be used with an expired challenge: request another code if five minutes have passed. The normal rate limit may require waiting after repeated requests.
- After patching, hard refresh the browser with **Ctrl+Shift+R**. The service-worker cache name is bumped to invalidate old UI assets.
- If the owner receives a 403, verify the account has an active `OWNER` or `MANAGER` role **for DC1**. Platform-admin credentials are **not** the same as dairy-owner credentials.
- To inspect farmer messages directly: with the farmer's access token, `GET /api/v3/messages/mine`; with the owner token, `POST /api/v3/messages/send`.

## Verification

- `11` focused Python integration tests passed, including both fixed OTPs, owner center + mobile collector creation, reassignment, audience-scoped announcements, and tenant isolation (earlier focused run).
- An additional focused suite of `6` tests (V3.24 API + V3.23 review) passed after the last backend change.
- Node browser simulation passed: new broadcast appeared in both farmer sections, optional browser alert triggered once, no repeat for unchanged messages.
- V3.23 frontend scan-review test passed.
- Clean Git apply and byte-for-byte source comparison were performed on a fresh checkout of the assembled source baseline. A broader historical Python regression run stalled and is **not** claimed as fully passed.
- The user's actual database, live phones, and real browser notification permissions were **not** accessed or changed.
