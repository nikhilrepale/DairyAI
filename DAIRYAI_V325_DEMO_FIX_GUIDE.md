# DairyAI V3.25 — Farmer create / advance term interest / OTP login

This patch is for an existing **V3.24** installation (V3.19–V3.24 already applied). It updates the exact backend routes and frontend files used by the owner and collector screens; no older patches should be reapplied.

## Apply from the DairyAI_V2 project root

Back up your current development database before applying any migration. Do not run this on a public server with demo OTP enabled.

```powershell
git -c core.whitespace=cr-at-eol apply --check .\DairyAI_V3_25_Farmer_Advance_OTP_Demo.patch
git -c core.whitespace=cr-at-eol apply .\DairyAI_V3_25_Farmer_Advance_OTP_Demo.patch
cd backend
py -m alembic upgrade head
py scripts/diagnose_dc1_demo_v325.py
py -m uvicorn app.main:app --reload --port 8000
```

The **database migration is required**: it adds `farmer_master_profiles.term_interest_rate` (nullable, 0–100%), separate from the existing `annual_interest_rate`. Migration `c52f9d68e120` is after `b49d2a77c233`. Previous advance and annual-interest data are preserved; no conversion or backfill is done.

## Local demo environment

Set in `backend/.env` (leave your actual strong JWT and separate OTP pepper unchanged):

```dotenv
DAIRYAI_ENV=development
OTP_DEV_ECHO=1
DAIRYAI_DEMO_FIXED_OTP_ENABLED=1
DAIRYAI_DEMO_FIXED_OTP=123456
```

`OTP_HASH_PEPPER` and `JWT_SECRET_KEY` must each be at least 32 characters. Reboot Uvicorn after editing `.env`; do not rely only on live reload of Python files. These demo flags must **never** be enabled on a publicly accessible server.

### Farmer login

Open `http://localhost:8000/ecosystem/farmer.html`. Enter either `8805926634` (DC1 roll `DEMO-NIKHIL`) or `7020444988` (DC1 roll `DEMO-02`), then OTP `123456`. You can leave dairy code blank for these exact, verified development demo identities. A previously missing `V3FarmerLogin` link is established on successful verification; random/unknown phones still cannot log in. The fixed OTP keeps standard 5-minute expiry, five attempts and one-time use.

If login still returns `401`, run `py scripts/diagnose_dc1_demo_v325.py` to check the **actual database** for wrong phone, duplicate phone, missing farmer, or disabled fixed-OTP flags. The script is read-only. If the number is assigned to another farmer or staff member, it refuses to take over that identity; correct the seed/account through your existing demo setup workflow.

### Collector login

Open `http://localhost:8000/ecosystem/collector.html`. The new default login accepts the collector's **registered 10-digit phone** and dairy code **DC1**. When `DAIRYAI_ENV=development` and `OTP_DEV_ECHO=1`, the six-digit random collector OTP appears on the login page. Collector OTP is intentionally **not hardcoded**: only the two specific demo farmer identities can use the fixed code. The collector must have an active COLLECTOR membership and an assignment to an active dairy center.

Existing V3.20 email-only demo collectors can still use the expandable **Email / password** form. They cannot authenticate with phone OTP until a phone-bearing collector account is created or assigned by the owner. If their old random password was lost, the existing `setup_dc1_cc1_demo.py --reset-collector-password` flow supports a new `DEMO_COLLECTOR_PASSWORD`.

### Create farmer and ten-day advances

From Owner → Farmers, add a farmer with roll number, name, center and savings category. The missing profile fields are now optional, so creation no longer raises `AttributeError`.

The farmer's **Advance interest % per term** is saved as `term_interest_rate`, not `annual_interest_rate`. When a new advance is created:

1. An explicit rate on that advance overrides everything else.
2. Otherwise, the farmer's per-term rate applies if its effective date has been reached.
3. Otherwise, the dairy's existing annual-rate policy remains the fallback.

The selected rate is stored on the new advance to prevent later profile edits changing old advances. Existing advances retain their original rate. A 2.5% rate on ₹1,000 results in **₹25 interest for a full 10-day term**; mid-term advances are prorated by the number of active days in that settlement term. Each month is split into 1–10, 11–20 and 21–month-end, so the last settlement period can be longer or shorter than 10 days.

To see this, open Owner → Advances, issue an advance, then Owner → Billing and preview the relevant term. No financial transactions are automatically finalized.

### Verify locally

From `backend`:

```powershell
py -m pytest -q tests/test_v325_farmer_interest_and_otp.py
```

Frontend syntax check if Node is installed:

```powershell
node --check ..\frontend\app.js
node --check ..\frontend\ecosystem\collector-fast.js
```

After restarting the server, hard refresh the farmer and collector pages (`Ctrl+Shift+R`) to replace cached frontend scripts. The service-worker cache version is incremented in this patch.
