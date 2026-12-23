# v477 farmer session recovery

The welcome / WhatsApp activation page is an authentication fallback, not proof of an Android process crash. An existing installation should recover from normal access-token expiry (10 minutes) using its rolling one-year refresh credential.

## Behaviour
- A temporary network, HTTP 429 or server failure does not invalidate a farmer's session. Same-account cached data is shown with a connectivity notice if available; retries are bounded and restart on reconnect/resume or user retry.
- A resource-level permission error after successful token renewal does not invalidate the account.
- Known server-side credential denials are persisted across app restarts, so a revoked account cannot reopen cached data offline. A verified recovery or activation clears the appropriate gate. Explicit logout remains respected.
- Older compatible refresh credentials remain eligible for migration only if not superseded by an explicitly rejected current credential. Account identity is verified before token reuse or authenticated replay. No new token rotation, database columns or destructive cache migration.
- Never clear app storage or reinstall merely to fix a temporary server outage. If the refresh credential has been deleted, revoked or genuinely expired, a fresh verified link may be necessary.

## Production diagnosis
Match the incident time (including timezone) to Render request logs. Look for `/api/v3/onboarding/session/refresh`, `/api/auth/device-session/farmer/passwordless` and `/api/v3/me`. The new structured `farmer_session_reason` field distinguishes missing/unknown cookies, expiration, revocation, phone change, inactive account/dairy and explicit logout. Correlate with request ID and status; do not log cookies, bearer credentials, WhatsApp links or personal details. No historical reason can be inferred solely from the activation screen.

## Verification
- Existing frontend Node regression suite; targeted farmer session and local WhatsApp onboarding backend tests (SQLite).
- Chromium mobile-viewport browser test with simulated outage, expired token, resource-level denial and revocation; restart with retained storage.
- Chromium service-worker v476 to v477 update with simulated migration readiness and unsynced owner/collector entries.
- No Alembic migration required. Physical Android, production PostgreSQL and production Render incident logs were not available for this test.
