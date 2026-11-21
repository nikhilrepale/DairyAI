# DairyAI V3.20 — DC1 / CC1 quick demo

This patch is intentionally **add-only**. It adds `backend/scripts/setup_dc1_cc1_demo.py` and tests. No existing app, frontend, migration or V3.19 file is changed, making Git conflicts much less likely.

## What this setup does

- Works **only** with an existing active dairy `DC1` and center `CC1`.
- Reads the V3.19 photographed-roll CSV (55 unique roll numbers + 2 separate demo identities).
- Creates only missing farmer records and assigns them to CC1; **does not delete or overwrite existing farmers or previous milk/payment data**.
- Creates the two requested farmer OTP test accounts: `Nikhil Repale / 8830481920` and `Demo Farmer 2 / 7020444988`. The demo accounts have separate `DEMO-*` roll codes and do not inherit any real farmer's history. If a phone is already assigned to a different farmer/user, the script stops safely.
- Creates a **development-only collector** account assigned to CC1, for the current collector web form which accepts email/password. Email: `dc1-demo-collector@example.invalid`; the password can be provided in `DEMO_COLLECTOR_PASSWORD` or randomly generated and shown **once** in your local terminal.
- Adds illustrative **unapproved V3 `RECEIVED` milk records** (two shifts on the requested day) for newly created register farmers and the separate demo farmers. It does not seed activity for pre-existing real farmers. The two demo accounts also get four additional days of illustrative entries.
- Adds a matching in-app milk-collected notification/outbox record for each new sample milk record and one demo broadcast if DC1 has an OWNER membership. It also mirrors the demo greeting into existing farmer in-app notifications, since the current farmer page does not yet read the broadcast inbox.
- Does **not** add prices, FAT, SNF, approved/finalized bills, automatic payments, a real SMS gateway, or operating-system push notifications. These remain for the real app workflow.
- Repeated runs are idempotent **for the same date**. New dates intentionally create new demo entries only for the `DEMO-*` farmers, not historical real farmers.

**Important:** Sample quantities are invented strictly for a private demonstration, not extracted from the two photographs. Never use these entries for production billing. Use a disposable/staging DB or take a backup first. The script refuses writes unless `DAIRYAI_ENV=development` and you supply `--apply`.

## 1. Apply after V3.19

From the repo root containing `backend` and `frontend`:

```powershell
git apply --check .\DairyAI_V3_20_DC1_CC1_One_Command_Demo.patch
git apply .\DairyAI_V3_20_DC1_CC1_One_Command_Demo.patch
```

If Git says the file already exists, it may have been applied; do not force application. This patch only adds new files. It needs V3.19's `backend/scripts/seed_register_farmers.py` and `backend/data/register_farmers_seed.csv`.

## 2. Configure only your private dev environment

Open `backend/.env` and set:

```dotenv
DAIRYAI_ENV=development
OTP_DEV_ECHO=1
OTP_HASH_PEPPER=PASTE_AN_INDEPENDENT_RANDOM_SECRET_AT_LEAST_32_CHARS
JWT_SECRET_KEY=PASTE_ANOTHER_RANDOM_SECRET_AT_LEAST_32_CHARS
```

Generate two **different** random strings in PowerShell:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

If you want a collector password that you can remember, set an environment variable in the PowerShell session that runs the script:

```powershell
$env:DEMO_COLLECTOR_PASSWORD="ChooseYourOwnStrongPassword2026!"
```

Otherwise a strong random password will be printed **once** on the first run. Do not commit credentials to Git. The development OTP is displayed in the farmer login page only while `OTP_DEV_ECHO=1`.

If you are using Postgres, check that `DATABASE_URL` points to your **intended demo database** before running the command. `DAIRYAI_ENV=development` is not proof that the database is disposable.

## 3. Preview, populate, and show everything

```powershell
# No write: verify dairy, center, and planned farmer count
python backend/scripts/setup_dc1_cc1_demo.py

# Add missing farmers, farmer logins, demo collector, sample milk and notices
python backend/scripts/setup_dc1_cc1_demo.py --apply

# Print all CC1 farmers, roll codes, phones and milk-entry counts
python backend/scripts/setup_dc1_cc1_demo.py --report

# Optional: export a private spreadsheet-readable CSV
python backend/scripts/setup_dc1_cc1_demo.py --report --export-csv .\dc1_cc1_demo_report.csv
```

The `--apply` command **also displays the report automatically**. No new migration. If you want only farmers and logins, use `--apply --no-activity`. A repeat `--apply` with the same date skips preexisting farmer, milk and message records. For a reproducible demo day, use `--apply --date 2026-11-14`.

If a collector already exists and you forgot its password, set `DEMO_COLLECTOR_PASSWORD` and use `--apply --reset-collector-password`; it updates **only the script's dedicated demo collector**.

## 4. Start the server

```powershell
cd backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

Open these URLs **on the computer running FastAPI**:

| Audience | URL | How to enter |
|---|---|---|
| Owner/checking | `http://localhost:8000/ecosystem/owner.html` | Your existing DC1 OWNER credentials |
| Farmer | `http://localhost:8000/ecosystem/farmer.html` | Dairy code `DC1` + one of the two demo phone numbers; verify development OTP |
| Collector | `http://localhost:8000/ecosystem/collector.html` | Email `dc1-demo-collector@example.invalid` + demo collector password |
| Platform administration | `http://localhost:8000/platform-admin/` | Existing platform administrator login (not a farmer/owner token) |
| Owner full management | `http://localhost:8000/` | Existing DC1 owner login |

For a **UI-only preview with no database** use `?demo=1`, e.g. `http://localhost:8000/ecosystem/farmer.html?demo=1` or `/ecosystem/collector.html?demo=1`.

The collector screen in the supplied source still takes email/password, whereas platform-admin creates phone-OTP collectors. This V3.20 patch uses a dedicated password collector for immediate demo compatibility. The platform-admin collector OTP/on-screen login discrepancy is **not** resolved by this patch.

For a phone on the same Wi-Fi, use `http://<your-PC-LAN-IP>:8000/...` and run Uvicorn with `--host 0.0.0.0`. Configure firewall and use only your trusted private LAN. `localhost` on your phone means **the phone**, not your computer. Browser installation, camera, or service workers may require HTTPS or localhost.

## 5. How to demonstrate

1. Login as collector → CC1 → see roll numbers and sample `RECEIVED` records for today's morning/evening shift. Choose `Check` workflow as owner to verify entries; do not finalize demo bills.
2. Login as Nikhil / second test farmer → see several days of unapproved milk entries and the saved **in-app** milk-collected notices. A demo greeting also appears in the normal in-app notifications list. The general broadcast-inbox API exists, but the uploaded farmer page has not yet been connected to show arbitrary broadcasts.
3. Login as owner → see CC1 Checking queue and farmers, use actual validation/quality workflows on the demo entries if desired.
4. Use Gemini on one original register photograph; the seeded roll numbers allow exact roll-code matching, but Gemini values still need manual checking.

## 6. Push-notification status — important

The code stores `V3Notification` and `V3OutboxEvent` rows, and the farmer UI reads `/api/v3/notifications` **when the app loads**. It also has `/api/v3/messages/mine` for owner broadcasts, but the current farmer page does **not** fetch that endpoint. The seed mirrors only its demo greeting into the ordinary in-app notification list. This **is not background push**. No full Web Push subscription endpoint, VAPID/FCM delivery worker, or browser `push` event handler is implemented in the uploaded sources. On a closed phone app no notification is guaranteed. This demo does not claim or add that service.

## 7. Validate patch

```powershell
cd backend
$env:PYTHONPATH='.'
python -m pytest -q tests/test_dc1_cc1_demo_v320.py tests/test_seed_farmers_marathi_v319.py
```

Typical errors:
- `Active dairy DC1 not found` / `Active center CC1 not found`: confirm DB connection and codes.
- `Demo setup blocked ... development`: set `DAIRYAI_ENV=development` in `backend/.env`, restart terminals if needed.
- `Phone ... already belongs`: **do not clear another farmer's phone automatically**. Inspect accounts and adjust test data.
- Farmer OTP not displayed: check `OTP_DEV_ECHO=1`, `DAIRYAI_ENV=development`, `OTP_HASH_PEPPER`, and restart FastAPI.
- No owner: create an owner membership; the demo broadcast is skipped but collector and farmer data still work.
