# DairyAI V3.10 local farmer invitation setup

This is a **small follow-up patch** applied **after** V3.10 login/onboarding.
It does not replace your existing app or database schema and needs **no migration**.

## 1. On the same Windows computer

Edit `backend/.env` (create it from `.env.example` if it does not yet exist,
without overwriting your existing database/AI/bank secrets):

```dotenv
DAIRYAI_ENV=development
PUBLIC_APP_BASE_URL=http://localhost:8000
OTP_DEV_ECHO=1
OTP_HASH_PEPPER=<your-own-random-secret-at-least-32-characters>
```

Preserve your existing `JWT_SECRET_KEY`, `DATABASE_URL`, and `BANK_DATA_KEY`.
`PUBLIC_APP_BASE_URL` may also be omitted in explicit development mode:
the app will default to `http://localhost:8000` **only then**.
For a real deployed app `DAIRYAI_ENV=production` requires HTTPS.

Start the backend (using an existing venv / installed dependencies):

```powershell
cd backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open `http://localhost:8000/onboarding/` and sign in as dairy owner.
Click `WhatsApp लिंक`. The backend now generates the link successfully.
**Because the link points at localhost, the app intentionally warns and copies
it instead of opening WhatsApp**: it works only on this Windows computer.
Try opening the copied link in a local browser to test activation.
Development OTP echo (`OTP_DEV_ECHO=1`) is for fictional/test farmers only.

## 2. Test from a farmer's phone

**Preferred:** run the backend locally and expose it through a temporary
HTTPS tunnel (e.g. Cloudflare Tunnel or ngrok), then set
`PUBLIC_APP_BASE_URL=https://<your-tunnel-domain>` in `backend/.env`.
Restart Uvicorn, and click `WhatsApp लिंक` again to create a new invitation.
The owner can open the prefilled WhatsApp chat, but must press **Send**.
Use a non-production test database and test phone numbers in this mode.
The URL must be reachable by the farmer's phone; `localhost` on the farmer's
phone refers to that phone, **not** your laptop.

For a safer real-user test, configure the SMS webhook and set `OTP_DEV_ECHO=0`.
Use an HTTPS domain, not a plain LAN HTTP address: PWA installation and
secure browser capabilities require a secure origin on ordinary smartphones.

**Alternative for browser-only tests on the same Wi-Fi:** start Uvicorn with
`--host 0.0.0.0`, set `PUBLIC_APP_BASE_URL=http://<your-PC-LAN-IP>:8000`,
and allow the port in your PC firewall. The link can then be opened by another
phone on that LAN, but this is **not** a secure PWA installation configuration.
Never expose that HTTP address to the public Internet or send real farmer data
through it.

## 3. Production reminder

Keep `DAIRYAI_ENV=production`, configure
`PUBLIC_APP_BASE_URL=https://your-real-domain`, and do not enable
`OTP_DEV_ECHO`. Secure SMS delivery must be configured before onboarding
real farmers. Do not use the development fallback in production.

## 4. Validate

```powershell
cd backend
python -m pytest -q tests/test_farmer_mobile_onboarding_v310.py
```

No Alembic migration is added by this patch.
