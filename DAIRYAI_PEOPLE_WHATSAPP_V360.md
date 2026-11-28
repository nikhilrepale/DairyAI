# DairyAI V360 — People, Centres & Farmer WhatsApp Invites

## Patch baseline

`complete(2).zip` with **both** these earlier patches applied, in order:

1. `DairyAI_collector_feed_fix_v358_git.patch`
2. `DairyAI_collector_three_tabs_unified_register_v359_git.patch`

Do not apply V360 to an unpatched `complete(2).zip` or a conflicting locally edited version. Run `git apply --check` before `git apply`.

## New experience

### Dairy owner — People & Centres

- Keep the three tabs **Farmers / Employees / Centres**.
- **Employees** creates both regular staff and milk collectors. Choose *Milk collector* as a role. The centre is selected from the existing centre list; the modal no longer creates centres or asks for a password. Optional monthly salary and linked farmer record are inside a collapsible section.
- **Centres** shows one card per centre, with assigned collectors and its morning/evening work counts. There is no duplicated collector table.
- **Farmers:** when adding a new farmer, enter a valid 10-digit mobile number and select their centre. After successful save, the application requests an invitation and presents **Send via WhatsApp**. A failed invitation **does not roll back the farmer creation**; press Retry instead of creating the farmer again. The farmer details modal also offers **WhatsApp app link** for resending.

### Milk collector — quick farmer onboarding

- **+ शेतकरी जोडा** is visible in the main header, not buried in Advanced tools.
- Enter roll number, name and registered mobile number. Village and milk category are optional expanded fields.
- Save creates the farmer in the collector's assigned centre; then an authenticated API issues the one-time invitation. The confirmation has a WhatsApp link. A separate Retry link action is available if invitation generation fails.
- The existing three milk/feed/today tabs and offline milk queue are preserved.

### WhatsApp expectations

- On mobile, tapping **WhatsApp वर पाठवा** should open WhatsApp with a prefilled message for the registered number. **The sender still taps Send.** On a desktop browser it can open WhatsApp Web. It is not automatic WhatsApp Business API delivery.
- The app generates invitation URLs only on the backend; they are single-use and expire in **24 hours**. A new invitation invalidates earlier unredeemed invites for the same farmer.
- A milk collector can issue an invite **only for an existing active farmer in the same dairy and their assigned centre**. Owners/managers may invite farmers in their own dairy only. Platform-admin invitation routes remain unchanged.
- Invitation links are bearer credentials. Anyone with the link can activate the account **if link-only activation is enabled**. Send only to the verified recipient; never post links in groups or logs.

## Configuration

```dotenv
# Stable public HTTPS origin. Do NOT include a path or a trailing page filename.
PUBLIC_APP_BASE_URL=https://app.example.in

# Optional only if you intentionally use possession of the 24-hour WhatsApp
# link as sufficient for farmer activation, without a paid SMS OTP provider.
FARMER_MAGIC_LINK_ENABLED=1
```

**Important:** If `FARMER_MAGIC_LINK_ENABLED` is not set to `1`, existing farmer onboarding may still ask for SMS OTP. In that case you must configure your existing SMS webhook. V360 does not change the farmer's established activation security policy and does not invent an OTP service. A short-lived WhatsApp link proves possession of that link, **not ownership of the SIM**. Review this tradeoff before production rollout.

Do not use a temporary `trycloudflare.com` Quick Tunnel for permanent distribution. Its hostname may stop working, stranding previously installed PWAs or invitations. Use a stable HTTPS domain and a reliable public backend.

## Collector PIN registration

The owner no longer enters a collector password. A newly provisioned collector receives an undisclosed, random 48-byte credential that cannot be used for normal login; **the platform admin must send the collector's own WhatsApp/PIN activation invitation** from the existing staff invitation workflow. Existing collector PINs and sessions are not changed.

No new DB migration is needed. Do **not** change or delete dairy, worker, collection-centre or payroll tables for this patch.

## Apply

From the project root in PowerShell:

```powershell
git apply --check .\DairyAI_people_centres_farmer_whatsapp_v360_git.patch
git apply .\DairyAI_people_centres_farmer_whatsapp_v360_git.patch
```

Then deploy **both** `frontend/` and `backend/`, restart FastAPI, and refresh the owner browser. On phones reopen the installed PWA and accept the update prompt. The service-worker shell version is now `dairyai-shell-v360-people-invites`.

## Verification

1. Owner → **People & Centres** → **Employees** → Add employee → Milk collector. The form asks for centre, name and mobile, **not a password**; create a collector and verify its centre assignment.
2. Owner → **Centres**: each centre has one card with collectors and counts.
3. Owner → **Farmers** → Add farmer → Save. A WhatsApp link appears. Tap and confirm recipient number / prefilled text. Reopen the saved farmer and use WhatsApp app link again.
4. Collector → **+ शेतकरी जोडा** → enter code, name and mobile → Save → WhatsApp. Verify the farmer is not duplicated after retrying link generation.
5. Try a collector invitation for a farmer in a different centre: the API must return 404. A farmer account must not be allowed to issue invitations (403).
6. With `FARMER_MAGIC_LINK_ENABLED=1`, activate from the invite once; repeating the activation must fail.
7. Existing collector milk/feed entry, Today register, owner validation and payroll features should remain intact.

## Automated checks

```powershell
node frontend/tests/test_people_invites_v360.cjs
node frontend/tests/test_collector_three_tabs.cjs
node frontend/tests/test_collector_feed_fix.cjs
cd backend
$env:PYTHONPATH='.'
python -m pytest -q tests/test_people_invites_v360.py tests/test_ecosystem_flow.py tests/test_center_bank_keyboard_api.py tests/test_collector_unified_activity.py tests/test_v334_grouped_people_payments.py
```

Validation covers simulated API and JavaScript tests, **not** a production PostgreSQL database, WhatsApp delivery or Android PWA installation. Always test with a spare phone before rolling out to real farmers.
