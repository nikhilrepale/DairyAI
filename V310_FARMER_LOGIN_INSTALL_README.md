# DairyAI V3.10 — Mobile farmer onboarding + login

**Base:** Apply this patch **after** V3.9 (`e53d4b9c7a12`). FastAPI/Python, vanilla JS, PostgreSQL/SQLite/Alembic. It is an incremental patch, **not** a complete replacement repository.

## Owner deployment (Windows PowerShell)

1. Back up the production DB and `.env`, and take a Git snapshot. Stop the backend before migrations.
2. Copy `DairyAI_V3_10_Farmer_Login_Onboarding.patch` to the repository root (containing `backend/` and `frontend/`).
3. Run:

   ```powershell
   git apply --check .\DairyAI_V3_10_Farmer_Login_Onboarding.patch
   git apply .\DairyAI_V3_10_Farmer_Login_Onboarding.patch
   cd backend
   python -m pip install -r requirements.txt
   python -m alembic upgrade head
   python -m pytest -q tests/test_farmer_mobile_onboarding_v310.py
   python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
4. With the owner logged in, open **`https://<your-domain>/onboarding/`** or use the new owner sidebar item **शेतकरी जोडा / अ‍ॅप पाठवा**. Add a farmer with just a name and **10-digit Indian mobile number**, or upload a UTF-8 CSV file. Where multiple collection centers exist, choose a center.
5. Press **WhatsApp लिंक** next to the farmer. It opens the farmer's own WhatsApp chat with an invitation message prepared. The owner must tap **Send**; the app does not automatically send or confirm delivery. Farmers can also open the link with staff assistance at the collection center. **There is no automatic bulk WhatsApp API integration or generated QR code** in this patch.
6. Farmer opens the link on the phone, enters **their own** number, receives an OTP and verifies it; the app immediately opens the **farmer dashboard**, which shows large Marathi instructions for putting that dashboard on the Home Screen (Android/iPhone). The website also works without installing.
7. Returning farmers open the app. The server maintains a rotating **30-day refresh session cookie**, so they don't normally have to repeat OTP verification every day on the same browser context. iOS Home Screen apps may have separate storage from Safari and may require OTP again on their first standalone launch.
8. To stop a farmer's access, choose **बंद करा**. Their customer/ledger/milk history is preserved; refresh sessions and pending invitations are revoked. **पुन्हा सुरू करा** re-enables the farmer record, but a **new invitation** is required for reactivation.

## Required production settings (`backend/.env` or cloud environment)

```dotenv
DAIRYAI_ENV=production
PUBLIC_APP_BASE_URL=https://app.your-domain.in
OTP_HASH_PEPPER=<new independent random secret, minimum 32 characters>
SMS_WEBHOOK_URL=https://your-sms-bridge.example.in/send
SMS_WEBHOOK_TOKEN=<SMS bridge credential>
JWT_SECRET_KEY=<existing secure secret of at least 32 characters>
```

The SMS adapter in `backend/app/routes/onboarding.py` POSTs JSON `{"mobile":"9876543210","message":"..."}` to your **configured** HTTPS endpoint with `Authorization: Bearer <token>`. You must implement or connect an approved SMS bridge/provider that accepts this contract and returns HTTP 2xx after accepting a message. **The patch does not provide an SMS account, SMS credits, carrier delivery guarantees or WhatsApp Business API messaging.** Adjust the adapter if your provider has a different request schema. Ensure Indian commercial/transactional template/consent rules applicable to your deployment are met.

**Only for local development**, set `DAIRYAI_ENV=development`, `PUBLIC_APP_BASE_URL=http://localhost:8000`, `OTP_DEV_ECHO=1` and `OTP_HASH_PEPPER` to a long test secret. This exposes OTP codes in API responses and **must never be enabled on a publicly accessible server**.

## Data and security rules

- Farmer accounts are not self-created. An owner/manager must create a farmer record and issue an expiring **72-hour invitation**; the invite token is stored hashed and consumed on successful verification.
- OTPs are six digits, expire after **5 minutes**, are stored as an HMAC digest, have **five attempts**, and are limited per mobile to prevent immediate re-sends. For wide deployments, add rate limits at the API gateway / WAF (IP, ASN, mobile and route) and SMS provider-level quotas; the current DB-based request limiter is a basic pilot safeguard, not a complete anti-abuse service.
- Browser access tokens are scoped to the farmer's dairy and farmer membership. Refresh tokens are high-entropy, hashed at rest, stored in an HTTP-only secure same-site cookie, rotated each use, and revocable. A phone change or deactivation blocks old access. Owner login and collector login continue to use the existing account flow.
- Farmer list and status changes are owner/manager-only; user management never accepts a dairy ID from a client. Farmer records are **soft-deleted**; transaction history stays.
- CSV import (up to 1000 entries / 500 KB) is **atomic**. Required columns: `name,phone`; optional: `village,code,center_id`. Existing rows remain unchanged if any CSV row has an error.
- The existing V3.9 limitation regarding V3 milk collection reconciliation and V2 settlement remains unchanged. This patch does not fix or override billing safeguards.
- Enrollment is limited to ten-digit **Indian** mobile numbers for this pilot. To support additional countries, normalize and validate numbers as E.164, migrate existing data and SMS adapter, and confirm the UX.

## Operational checks before a real rollout

Test one owner, one collector and 10 farmers before inviting all 250. Verify SMS, return login, installation on Chrome and iPhone Safari, permissions, SMS failures, deactivation, migrations, permissions, backups, and behavior with poor connectivity. The farmer page currently requires internet to fetch live records; offline milk entry sync is a separate project.
