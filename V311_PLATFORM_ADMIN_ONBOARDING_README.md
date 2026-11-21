# DairyAI V3.11 — Platform-only onboarding, WhatsApp and recipient-bound invitations

**Prerequisite:** Apply this patch on top of the V3.10 **Actual Source** patch **and** V3.10.1 Local WhatsApp Invites patch, in that order. The work is based on the user's uploaded FastAPI/SQLAlchemy/vanilla-JS V3.9 source, not a new app.

## What moved

* The owner dashboard no longer includes the bottom **three apps / setup shortcuts**. Its normal operational milk-entry, farmer register, billing, and WhatsApp bill features remain intact.
* `/onboarding/` now points to the platform admin. Setup actions are restricted **at the API layer**: an ordinary dairy OWNER/MANAGER token gets `403` on the old `/api/v3/onboarding/admin/*` endpoints. Hiding menu links alone does not secure a feature.
* After a platform administrator signs in at `/platform-admin/`, choosing a dairy shows **अ‍ॅप्स व शेतकरी ऑनबोर्डिंग** for that dairy. You can add a farmer, bulk-import CSV, edit contact, deactivate/reactivate, issue an invitation, revoke an invitation, and open an individual WhatsApp message.
* Platform authentication remains separate from owner and collector authentication. Admin app shortcuts are **links**, not admin impersonation. Operational role-specific apps still require their respective user credentials.
* The owner retains normal farmer master-register and financial editing capabilities, necessary for daily dairy operations. This patch makes *app invitations and activation* platform-only; it does **not** remove all existing owner permissions to maintain producer records.

## Invitation security

| Item | Behavior |
|---|---|
| Link validity | 24 hours from issue; cannot be extended; the admin must create a new link after expiry |
| Recipient | Bound in the database to dairy ID, customer ID, **mobile number at issuance**, and a random token hash |
| Resend | Issuing a new link immediately revokes outstanding links and their pending OTP challenges for that farmer |
| Redemption | Enter the exact registered mobile number and verify an SMS OTP; the link alone cannot log someone in |
| OTP | Six digits, expires after 5 minutes, max five failed guesses; DB rate limits still apply |
| Reuse | The link is consumed on successful OTP verification and cannot be reused |
| Device | A user who controls the registered SIM/number can sign in; this is **phone-possession authentication**, not biometric proof of the person's identity |
| Normal return visits | 30-day rotating browser refresh session (from the existing V3.10 implementation) |
| Deactivation | Memberships, refresh sessions, outstanding links, and OTPs are invalidated; milk/ledger history is retained |

For production security, use HTTPS, SMS provider/Indian template compliance, anti-abuse controls, session monitoring, and backup/restore drills. **Do not expose OTP_DEV_ECHO=1 outside a private local test**. A `localhost` WhatsApp link does not work on a farmer's phone. Set `PUBLIC_APP_BASE_URL` to a real HTTPS origin or a controlled private test tunnel URL.

## Apply (PowerShell from repository root)

```powershell
# Before applying: back up DB and .env and commit current changes.
git apply --check .\DairyAI_V3_11_Platform_Admin_Farmer_Invites.patch
git apply .\DairyAI_V3_11_Platform_Admin_Farmer_Invites.patch
cd backend
python -m alembic upgrade head
$env:PYTHONPATH='.'
python -m pytest -q tests/test_platform_setup_v311.py tests/test_farmer_mobile_onboarding_v310.py
python -m uvicorn app.main:app --reload --port 8000
```

The migration **`ab71d4120ca3`** adds `farmer_invites.recipient_phone` and invalidates old unredeemed invitations for safety; send fresh links after deployment. It does **not** delete farmers, sessions, or milk/financial entries. This migration should be applied after a database backup.

## Admin account

Only an existing enabled platform administrator can access this screen. To grant the platform admin role to an **existing** account, use the repository's trusted CLI `backend/scripts/assign_platform_admin.py` (the command prompts for the user's current password and explicit `GRANT`). Do not make the account admin via a public API or send its password to staff.

## WhatsApp behavior

The **WhatsApp लिंक** action generates a fresh, single-use invitation and opens the farmer's chat with the message prepared. The **संदेश** action opens a prefilled normal message (text entered on the platform admin page). Both are **click-to-chat** actions: WhatsApp requires a human to press **Send**. The app cannot claim it sent, delivered, or read the message. A separate official WhatsApp Business API integration would be needed for automated delivery/receipts, subject to provider and platform rules.

For local development, if `PUBLIC_APP_BASE_URL` is `http://localhost:8000`, the admin sees a warning and can copy the link, but the invite cannot be opened on a different phone. For real phone testing use the public HTTPS application URL.

## Checks

Run the targeted tests above. JavaScript parse checks: `node --check frontend/app.js`, `node --check frontend/platform-admin/app.js`, `node --check frontend/platform-admin/setup.js`. Also verify with a browser: admin login, switch dairies, WhatsApp target number, copied link, OTP SMS, installing app to Home Screen, resend invalidates the previous link, and farmer deactivation. An SMS provider must be configured for production OTP; the patch does not provide an SMS gateway.
