# v507 farmer session continuity / support
Apply after v506. No database schema, farmer records, accounting, or offline
queue migrations. Keep the same public HTTPS origin and database across
deployments. The farmer refresh credential is a stable, rolling 365-day
HttpOnly cookie; the short-lived access token is renewed as before. PWA
release updates only replace static assets. No automatic authentication
from bill/register cache, farmer roll number, phone number, or saved identity.

## Fixed recovery paths
- The pre-existing path-scoped refresh cookie can restore a missing, malformed
  or unknown root credential after its own normal database validation. A
  known root stays authoritative, even when expired/revoked; never bypass
  account deactivation, phone change, expiry or explicit logout.
- A transient localStorage access failure is not an account-switch event.
  Same-tab identity metadata and the authorization gate have sessionStorage
  fallbacks. No refresh secrets are stored in client-readable storage.
- Missing/unknown/unverified credentials for a previously known account
  receive at most three automatic retries (3, 10, 30 seconds); app reconnect,
  return, and manual retry can resume recovery. Until verification succeeds,
  the cached private data is hidden. Definitive server denials stay blocked.
- Farmer recovery screen includes a coarse reason code, installed app version,
  and existing request reference. Successful repair via scoped cookie logs
  cookie_repaired without secrets. The v506 rate-chart screen is also eligible
  for safe PWA update.

## Diagnosing a specific customer
A new private-link prompt alone cannot distinguish a missing cookie from a
revoked/expired or changed account. Ask for the approximate time, phone
model/browser, whether they launched the installed icon or a WhatsApp link,
and screen reference/version (not phone/OTP/private invite/token).
Search Render request logs around that time for the request ID and
farmer_session_reason:
missing_cookie, unknown_cookie, expired, revoked, phone_changed,
account_inactive, dairy_inactive, explicit_logout, or cookie_repaired.
Check farmer contact/status edit audit records if applicable.
If both valid cookies are gone, request a new private verified link; the
PWA cannot authenticate based on cached data. If an authorized session still
exists in the original browser, open the same origin/profile/installed app.
Don't clear app data, reinstall, or disable authentication as a routine fix.

## Tests
New pure backend cookie-selection and Node recovery tests cover missing/
unknown root, known denied root, transient inaccessible storage, secure
automatic retry and retry bounds. Existing complete API integration and
real-phone tests still need to run on the normal Linux environment/staging.
