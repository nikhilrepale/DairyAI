# DairyAI farmer link login + collector passwords

## What changes

- Farmer signup by **one-use WhatsApp invitation**, no SMS OTP, when explicitly enabled with `FARMER_MAGIC_LINK_ENABLED=1`. The admin manually sends a link from their WhatsApp account using the platform admin setup screen. A user taps **Activate** on the invitation page, rather than submitting an OTP. Automatic or free bulk WhatsApp sending is **not** implemented.
- The link is 256-bit random, stored only as a SHA-256 digest, expires after 24 hours, is single-use, scoped to one farmer/dairy, and can be invalidated by the admin. `GET /invite/preview` never consumes it. HTTPS is required for remote use; this does **not** independently prove phone-number ownership. An admin MUST check the WhatsApp recipient before sending. A leaked/forwarded link can be claimed by the holder. Farmer session cookie is HttpOnly, Secure on HTTPS and renewable for 30 days. Reopening in a different browser/PWA profile may require another invitation.
- Collector accounts are provisioned with a chosen password (8–128 characters with at least one letter and one number). They log in using mobile + dairy code + password; no SMS OTP. The assigned center is verified on every login. Owner or platform admin can set/reset a collector's password. The collector can then change it from the Collector app's **पासवर्ड** control, using the current password. Never communicate passwords in public links.
- Owner creation uses the same 8+ policy. Platform admin provisioning remains at **12+ characters** and separate credentials. Existing passwords remain unchanged; existing OTP-only collectors need their password reset in admin or owner settings.
- Public tunnel mode disables anonymous dairy registration, even with `DAIRYAI_ENV=development`, to prevent strangers from creating owner accounts through your public test URL. New dairy provisioning is admin-controlled; local HTTP development registration remains available.
- The previous collector OTP API is disabled by default; can be enabled only through `COLLECTOR_OTP_ENABLED=1` if needed for migration, not recommended for your password-only test.

## Local HTTPS Cloudflare test

1. Keep `docker compose -f compose.local.yml up -d` and Cloudflare quick tunnel running (`cloudflared tunnel --url http://127.0.0.1:8000`). Use only disposable farmers in the publicly exposed test environment.
2. In the **repository root** `.env` (not `backend/.env`):

   ```dotenv
   PUBLIC_APP_BASE_URL=https://YOUR-CURRENT.trycloudflare.com
   FARMER_MAGIC_LINK_ENABLED=1
   LOCAL_FARMER_LINK_ACTIVATION=0
   ```

   `JWT_SECRET_KEY`, `POSTGRES_PASSWORD`, `OTP_HASH_PEPPER` and `BANK_DATA_KEY` must already be set safely. Do not publish them or commit `.env`.
3. Ensure `compose.local.yml` forwards `PUBLIC_APP_BASE_URL` from `.env`; `FARMER_MAGIC_LINK_ENABLED` is forwarded by this patch. `OTP_DEV_ECHO` is forced to `0` in the local Compose stack so a public tunnel cannot echo codes.
4. Recreate the API container to read updated environment variables:

   ```powershell
   docker compose -f compose.local.yml up -d --build --force-recreate api
   ```

5. Open `http://localhost:8000/platform-admin/`, select dairy and test farmer, click **WhatsApp link**, open WhatsApp, **manually press Send**. Open the full `/onboarding/join.html?invite=...` URL on the farmer's phone in Chrome/Safari. Tap **Activate**. On repeat visits to the **same browser/PWA storage profile**, the refresh-cookie session avoids repeated login. If link is already used, generate a new link.
6. For collector: in Owner → Centers/Collectors **or** Platform Admin → App Setup, create or select a center, add collector with name + phone + password, open `/ecosystem/collector.html`, log in with **phone + dairy code + password**, and submit a test milk entry. Existing collector: use **Reset password** in admin or select existing collector in owner Center dialog and enter a new password. Use Collector → Offline to test unsent drafts; sync requires internet.

## Checks

```powershell
node --check frontend/app.js
node --check frontend/ecosystem/collector-fast.js
node --check frontend/onboarding/join.js
node --check frontend/platform-admin/setup.js
docker compose -f compose.local.yml exec api python -m pytest -q tests/test_whatsapp_magic_and_collector_password.py tests/test_local_three_roles.py
```

No Alembic migration required. The existing `users.password_hash`, `farmer_invites`, `farmer_refresh_sessions`, `dairy_memberships` and center assignment tables are reused.

## Important limitations

- A forwarded invitation is enough to activate the linked farmer account. Use verified admin-controlled WhatsApp recipient selection, short expiry, and revocation, and avoid real financial data in tunnel experiments. For higher assurance add a separate secret that the admin gives in person, or verified OTP if needed.
- A temporary Cloudflare tunnel URL changes between sessions; never distribute it as a permanent app URL. Use Render HTTPS for live farmers.
- Collector JWTs carry a fingerprint of the password hash and are rejected when that password changes. Owner JWTs keep their ordinary expiry. No schema change is required.
- The collector login throttle is in memory for the **single-instance pilot**. If running multiple workers/replicas, switch to distributed rate limiting.
