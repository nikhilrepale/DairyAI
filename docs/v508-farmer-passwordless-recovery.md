# v508: farmer app continuity / PWA recovery

Apply after v507 (which includes the earlier verified device-cookie repair).
No database migration, billing changes, rate changes, messaging changes or
offline-store schema changes. Do not clear site data when deploying.

## Farmer app
- Remove the farmer profile's logout action and its client-side handler. Keep
  existing server logout endpoints for compatibility with older installed apps;
  the owner can still revoke a device/access if a phone is lost.
- On routine launch, continue restoring the existing secure device session
  automatically (no username, password, PIN or OTP screen).
- Temporary network/server failures and a recoverable missing/unknown device
  cookie use the existing bounded retry sequence (3, 10, 30 seconds), plus
  reconnect and foreground recovery. While retrying there is no request for
  a new link or a link-entry form; the dashboard reopens when verified.
- The pre-existing secure install handoff can retry after a transient server
  failure in the same launch. An authoritative 401 remains gated, even if
  the handoff is temporarily unavailable. No cached identity is used to
  authenticate any request.
- After exhaustion, or an authoritative expiry/revocation/identity change,
  private records remain hidden and the screen directs the farmer to the
  dairy for assistance. An optional collapsed owner-assisted activation
  field remains for cases where browser and installed PWA have separate
  storage. New-device activation and old explicit logout markers stay valid.
  If every valid device credential is lost or revoked, secure owner-authorized
  activation is required; the app cannot recover credentials from roll/name
  or billing cache. Removing the logout UI does not invalidate revocation.
- Owner and collector sign-in and authorization are unchanged.

## PWA
- Bound each release metadata and required/optional static download, including
  body verification, to 25 seconds where AbortController is supported. A
  stalled required asset fails staging; the old verified shell remains, and
  the existing update manager retries with backoff.
- Manual check tells the user when update verification is already running or
  when other app windows may need their entries saved.
- Retain all existing data-safety votes: a genuinely unsaved or unresponsive
  role window can still veto immediate activation. Do not force skipWaiting
  past an unsafe old tab. Save entries, close all same-origin DairyAI windows
  once and reopen if an earlier installed release remains stuck.
- Confirm /api/version returns pwa_release=508, shell_ready=true and
  schema_ready=true. All release markers stamped together. No deletion of
  IndexedDB, drafts, outbox, device sessions, or non-shell cache.

## Verification
Frontend test suite includes previous release compatibility, legacy logout
marker isolation, automatic retry of verified handoff, no farmer logout UI,
revoked credential isolation and stalled shell staging. The actual telephone
and production Render logs were not accessed.
