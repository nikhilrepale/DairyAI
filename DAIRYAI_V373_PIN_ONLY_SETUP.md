# DairyAI V373 — returning PIN-only login

This patch is **incremental to V372**. Apply it to the project after applying the V372 Azure/roll-number/bank preset patch.

## What changes

- After the owner or collector activates a PIN or signs in successfully, the backend also sets a signed, HttpOnly, same-site **account-identification cookie** lasting up to 180 days.
- When a PWA restarts and browser storage no longer has the old account hint, it asks the backend to recover the **account identity only**. If the signed cookie is valid and the membership is still active, the screen shows **only the PIN**.
- Authentication still requires the correct PIN on every new session; the server's PIN lockout remains in force. The cookie does not grant access or contain the PIN or JWT.
- Owner and collector have separate remembered accounts; switching collector accounts clears the cookie.
- PWA release is bumped to **373** so clients are offered an update.

## Deploy and verify

1. Apply with `git apply --check DairyAI_V373_PIN_Only_Return_Login_git.patch`, then `git apply DairyAI_V373_PIN_Only_Return_Login_git.patch` and commit/push to Render.
2. Confirm `/api/version` reports `pwa_release: "373"` and `/api/health` reports `status: "ok"`.
3. On the **same browser or installed app** used daily, do **one final full sign-in** (phone/email + dairy code + existing PIN). This one-time step creates the new server-side device hint. Close and reopen the app: it should now ask **only for PIN**.
4. On the collector app, repeat with collector phone, dairy code, and PIN; then reopen to verify.
5. Test logout, an expired 12-hour session, and an app restart. Each should retain the account identity and still require the PIN.

## Device/browser boundaries

- WhatsApp's in-app browser, Samsung Internet, Chrome, and a PWA installed from another browser may keep **separate browser data and cookies**. The first time the app is opened in a different browser, one normal sign-in may still be necessary. That browser then remembers the account.
- The attached screenshot shows Samsung Internet's address bar: that is the **browser**, not a standalone-installed PWA. Install from the browser you'll use daily and launch DairyAI via its home-screen icon.
- If a person clears site data or disables cookies, no web app can securely infer the owner from a 4-digit PIN alone. For security, the full account form remains available as fallback.

## Configuration

No new environment variables, database migrations, or external services are required. Keep `JWT_SECRET_KEY` stable across deployments. Changing it invalidates both sign-in tokens and remembered device hints.

The server does not use this identity cookie to authorize requests. A real login with the correct PIN is always required.
