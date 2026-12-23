# DairyAI v465: silent releases and offline data compatibility

## Release behaviour

- All three role PWAs download a complete shell into a new Cache Storage cache.
  The backend must advertise the same release, the required Alembic head and
  payload schema v1; critical served assets are verified against server hashes.
  Failed staging leaves the previous shell and IndexedDB untouched.
- No routine update modal. An installed waiting worker requests permission from
  **every** open same-origin window. Role-specific guards check the current
  screen, unsaved input, in-flight writes, IndexedDB drafts and queues. Each
  consenting window temporarily disables input and rechecks its guard. A veto,
  unknown/old window, failed storage read, timeout or changed list of windows
  defers activation. A new controller reloads only when its window is safe.
  No forced skipWaiting from old single-tab messages.
- The browser can also naturally activate the worker after all controlled pages
  close. Durable data remains across that restart, even if it was not synced.
  v464 and earlier do not understand the all-tab handshake: close all DairyAI
  windows and reopen normally once to enter v465. Do not clear site data or
  uninstall the PWA. No new PIN or install sequence should be necessary if the
  existing device session is valid.
- Offline queues use the original IndexedDB names and versions. Cache Storage
  cleanup never clears IndexedDB. Old payloads are treated as schema v1;
  new queued operations carry payload_schema_version=1. Metadata is excluded
  from backend receipt/fingerprint calculations; request IDs, dates, decimal
  values, farmer IDs and correction versions stay unchanged. Unsupported
  schemas or ambiguous legacy identities are kept for review. A malformed
  milk/collector-feed batch is split on 422 only; 503/auth/network failures
  retain records and existing retry/backoff semantics.
- Older 3-decimal entries are accepted by the existing offline contracts and
  internally priced without rounding quantities to 1 decimal. Interactive new
  edits still enforce the current one-decimal policy.
- Scope-specific JSON recovery exports include untouched queued payloads and
  drafts (collector also includes feed, owner includes acknowledgement records).
  Owners can export from More, Settings or the critical queue status; collector
  under Advanced tools. Keep the exports private: they contain farmer data.
  JSON is a support/recovery artifact, not a blind import mechanism. The existing
  collector milk CSV backup/restore remains available. Browser storage persistence
  is best effort; browser data deletion, device loss, quota errors and unsaved
  form text cannot be guaranteed recoverable.

## Render deployment (v464 -> v465)

1. Back up PostgreSQL; apply this patch to the v464 source.
2. Run the usual migration command from the backend directory:
   `alembic upgrade head`. v465 introduces no new revision; expected head
   is `a46200000001`. Do not downgrade or stamp a database to bypass migration.
3. Deploy the backend/frontend together. Check `GET /api/version` on the test
   service: pwa_release = "465", schema_ready = true, offline_payload_versions = [1].
   If schema_ready is false, stop the rollout and inspect the migration or DB
   availability. Never resolve it by clearing local queues.
4. Test a real device with old offline milk and feed writes. After coming online,
   verify exactly one server record per request, correct farmer/term, stock,
   and notification after owner confirmation. Repeat with a second tab editing.
5. Roll out as normal. On older installed clients close all app tabs once and
   reopen; do not clear browser data. v465+ silently activates when safe.

## Mandatory contract for future Alembic changes

An Alembic migration changes PostgreSQL, not a phone's IndexedDB. Compatibility
must cover both independently:

- Expand first: additive nullable/defaulted columns, new tables or indexes,
  preserve old column semantics and old API routes. Backfill separately and
  idempotently. Make the backend understand old wire payloads and new ones
  before publishing frontend changes. Preserve canonical receipt hashes and
  existing idempotency uniqueness for every supported version.
- Retain older readers and writers during the transition. Never derive old
  farmer identity from a recycled roll, infer old dates from today's date,
  or reinterpret submitted quantity/rate/precision after a migration. Genuine
  finalized-term, changed identity or changed correction-version conflicts
  must remain reviewable rather than silently being dropped or overwritten.
- For a new wire contract, add a versioned decoder/adapter and tests for both
  absent version (v1) and explicit versions. Never edit an attempted payload
  in-place. If a new local store is required, use additive IndexedDB upgrade
  transactions with migration tests from each supported previous version;
  keep originals until verified. Never delete/reset the DB on upgrade.
- Bump release tags in owner/collector/farmer HTML, pwa-update.js, service-worker,
  backend release constant; update required Alembic revision and supported
  payload versions in /api/version. Staging must fail closed until migration
  succeeds. Keep old API and receipt compatibility for long-offline devices,
  even after the frontend starts using the new schema. Do not contract/remove
  fields based on an assumption that all devices updated.
- Test before/after server COMMIT, partial batches, 503s, expired sessions,
  legacy precision/receipt replay, tenant boundaries, concurrent tabs, and
  a real migrated PostgreSQL staging DB. Only contract after explicit
  evidence that dependent historical payloads are still supported.
- Prefer a forward fix on backend rollback; do not run destructive down
  migrations automatically. In v465 rollback there is no DB downgrade.

## Reproducible regression commands

From repository root (install fake-indexeddb in the test environment):
```sh
npm install --no-save fake-indexeddb
node --test frontend/tests/*.cjs tests/*.test.cjs
DAIRYAI_PREVIOUS_SOURCES=/path/to/v458:/path/to/v459:/path/to/v464 \
  node --test tests/v465_upgrade_outbox.test.cjs
cd backend
# install project requirements-dev / requirements first
DAIRYAI_PREVIOUS_SOURCES=/path/to/v458:/path/to/v459:/path/to/v464 \
  python -m pytest -q tests/test_v465_upgrade_replay.py tests/test_alembic_schema.py
```

The historical tests use disposable SQLite databases, real old source
checkouts, Alembic upgrades and actual FastAPI write routes. The browser-side
tests use IndexedDB and service-worker mocks. Actual Android Chrome/installed
PWA and Render PostgreSQL acceptance remain deployment checks.
