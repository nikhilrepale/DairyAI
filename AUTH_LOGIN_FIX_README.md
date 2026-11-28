# DairyAI: collector/owner login and staff activation diagnostics

**Applies after either WhatsApp PIN onboarding patch**:
- `DairyAI_whatsapp_PIN_from_complete1_git.patch`, or
- `DairyAI_whatsapp_PIN_after_old_invite_git.patch`

Use this patch only after the previous staff-PIN version is installed. This update does not create PIN accounts or run the earlier migration. It does not modify the database schema or credentials.

## Identified defect

`frontend/ecosystem/collector-fast.js` used `form.querySelector('button[type=submit]')`, but the form markup had a `<button class="saveBtn">` with no explicit `type="submit"`. While browsers *submit* this button implicitly, the CSS-selector lookup failed, returning `null`. `btn.disabled=true` then threw a TypeError **before the login HTTP request**. No form error appeared.

## Fixes

- Collector login: explicit submit button, reliable submit handler, local 10-digit phone / dairy-code / PIN validation; generic red credential error for HTTP 401; meaningful messages for 403, 404, 422, 429, 5xx, timeout and network failure.
- Collector login: show nonsecret request ID when the API supplies `X-Request-ID`; keep the mobile and dairy code on a failed attempt; don't clear offline data. Existing 8+ character passwords remain allowed.
- Owner login: inline error text with status and request reference; independent handling when login succeeds but `/api/auth/me` or the dashboard fails.
- WhatsApp PIN activation: field validation, marked invalid fields, expired/reused link messaging, missing-backend/network and timeout explanations.
- Admin WhatsApp invites: network timeout, unauthorized session, missing API and server-error messaging.
- PWA cache: bump service-worker version; offline cache lookup supports versioned JS asset query strings for known shell assets.
- Two frontend state regression scripts and one isolated backend auth integration smoke test are included.

For security, **401 never tells users whether the phone, account, dairy code or PIN exists**. It is unsafe to reveal exactly which credential was wrong. Client-side format validation *does* identify malformed fields.

## Installation

From your project root (containing `backend` and `frontend`), make a backup/commit first:

```powershell
git status
git apply --check .\DairyAI_staff_login_diagnostics_git.patch
git apply .\DairyAI_staff_login_diagnostics_git.patch
```

If `--check` fails, **do not force the patch**. Ensure you applied one of the WhatsApp PIN onboarding patches named above. Your live files may differ from the uploaded `complete(1).zip` plus that patch.

This patch has **no new migration**. The *previous* staff PIN feature still requires its migration (`e8c9a74b21af`) on your target PostgreSQL database:

```powershell
cd backend
python -m alembic -c alembic.ini current
python -m alembic -c alembic.ini upgrade head
cd ..
```

Deploy **frontend and backend** together, restart your server, and accept the installed PWA update/reopen it. The new cache version is `dairyai-shell-v355-login-diagnostics`.

## Automated regression tests

From the project root:

```powershell
node tests/auth_login_ui.test.cjs
node tests/staff_activation_ui.test.cjs
python tests/auth_pin_api_smoke.py
```

The Python test creates a **temporary local SQLite database**, never uses production data, and tests: admin staff listing, invite generation, invalid invitation code, activation, one-use enforcement, PIN login, failed PIN lockout, reset, old-session revocation, and re-login for **both** owner and collector.

The JavaScript tests exercise form handlers with DOM/fetch mocks; they are not full mobile-browser tests. Static `node --check` passed for the modified JavaScript files. Real Android PWA tests and live PostgreSQL staging verification still need to be performed before release.

## If login still fails, use the visible result

| User-visible error | What to check |
|---|---|
| Red field message before a request | Phone format, empty dairy code or invalid PIN length |
| Phone/dairy/PIN do not match (401) | Correct role and dairy; has that exact account activated through its one-time WhatsApp link? Do not share PIN in logs. |
| No active collection centre (403) | Collector must be assigned to an active centre |
| Too many attempts (429) | 15-minute PIN lockout; try after it expires, or admin can issue a fresh reset link |
| Login endpoint not found (404) | Backend deployment mismatch |
| Server error (500) | Migration and backend exception logs |
| Network timeout | Public HTTPS domain, tunnel availability, connectivity, backend process |
| Owner dashboard not available after sign-in | Inspect `/api/auth/me` and dashboard request separately; do not reset PIN automatically |

To correlate failures, use the **request reference shown on the screen** with your existing structured backend access logs. Do not collect or log raw PINs, activation tokens or WhatsApp invitation codes.

## Manual mobile verification checklist

1. Apply and deploy the patch; reopen the installed collector PWA.
2. Test an invalid phone: a red field error must appear without submitting.
3. Test an incorrect PIN: see a visible general credential warning, not a silent screen.
4. Activate a new collector through the one-use WhatsApp link and verify PIN login.
5. Confirm collector logs in to the correct active centre and that their offline queued entries remain present.
6. Test owner activation/PIN login and invalid PIN errors.
7. Test invitation reused / expired and administrator invite failure messages.
8. Repeat with Android app offline and online and after a service-worker update.
