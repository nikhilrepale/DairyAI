# DairyAI V365 — simple WhatsApp onboarding, collector invites and feed sales

Apply this patch **after V364** to the same DairyAI repository and deploy the updated FastAPI service and frontend together.

## Changes

1. **Farmer**: no more OTP form or SMS-provider dependency. The dairy owner or a permitted collector sends a private, one-use WhatsApp invitation. The farmer opens it once, taps **Start account**, and is signed in on that device. The backend keeps an HttpOnly, renewable 30-day device session. If the farmer logs out, changes devices, or the session expires, send a new invitation. Entering a mobile number alone is *not* sufficient authentication for private financial data.
2. **Dairy owner and milk collector**: initial activation and PIN reset need only a private 24-hour WhatsApp invitation and a new 4- or 6-digit PIN; no eight-digit verification code and no SMS OTP. Subsequent access uses the existing V363/V364 remembered-account PIN login.
3. **Dairy owner > People > Employees**: a collector row has **Send link**, plus a **Collector WhatsApp links** directory. Newly created milk collectors offer the link immediately after saving. The link is prepared as a WhatsApp message; the owner verifies the recipient and presses Send. The API checks the requesting owner's dairy, the collector's role, and centre assignment.
4. **Collection centres**: the owner screen now shows centre codes and collection progress only. Staff management stays in the Employees area.
5. **Cattle Feed**: entering the feature opens **Sell** by default; **Stock** and **History** remain accessible.
6. Service worker and script cache keys refreshed. Invite-bearing HTML pages are not added to offline pre-cache.

## Render environment

Ensure your FastAPI web service has:

```text
PUBLIC_APP_BASE_URL=https://YOUR-RENDER-SERVICE.onrender.com
DAIRYAI_ENV=production
FARMER_MAGIC_LINK_ENABLED=1
```

The third variable is optional if absent (V365 defaults to enabled on a configured public HTTPS origin). If an older Render setting explicitly sets it to `0`, change it to `1`. Do **not** put a trailing page path in `PUBLIC_APP_BASE_URL`.

`FARMER_SMS_OTP_ENABLED` should be absent or `0`. The old OTP endpoints remain for an explicitly enabled legacy integration, but the farmer web app no longer calls them. No migration or new SMS provider is needed for V365; the existing staff invitation table retains its legacy non-null code-hash column, unused by activation.

## Apply and verify

From your Git repository root, after V364:

```sh
git apply --check DairyAI_No_OTP_Collector_Invites_Feed_v365_git.patch
git apply DairyAI_No_OTP_Collector_Invites_Feed_v365_git.patch
node --test frontend/tests/test_link_only_onboarding_v365.cjs frontend/tests/test_owner_mobile_navigation_v364.cjs frontend/tests/test_role_install_v362.cjs
git add -A
git commit -m "DairyAI V365 link-only onboarding and collector invites"
git push
```

Render will pick up the push if auto-deploy is enabled. Open the app after deployment and reload (an installed PWA may prompt to update).

## Quick acceptance checklist

- Owner creates a collector as an Employee, assigns a centre, saves, and sees the WhatsApp-link option. Open the prepared message, verify the phone, press Send.
- Collector opens that link and creates a PIN without phone/code fields. The owner can resend a fresh link from Employees.
- Farmer opens a WhatsApp link, taps Start account, and sees milk details. Close and reopen the same installed app: no OTP. Log out or use a new device: request a fresh link.
- Owner opens Centres: no collector/employee management buttons on the centres page.
- Owner opens Cattle Feed: **Sell** is selected. Stock and History still work.

**Security:** An invitation is a bearer secret. Anybody who receives or forwards that link may be able to activate the intended account until it is redeemed or expires. Only send links to verified WhatsApp recipients. This release intentionally does **not** permit unrestricted login using a phone number alone.
