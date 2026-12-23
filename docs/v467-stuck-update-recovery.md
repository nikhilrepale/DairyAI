# v467 — recover older PWA updates without draining offline queues

## Root cause

The screenshot shows v464, whose cached update manager sends
`DAIRYAI_ACTIVATE_UPDATE`. v465/v466 explicitly ignored that message and
required `DAIRYAI_REQUEST_SAFE_UPDATE` with a PREPARE_UPDATE vote supported only
by newer pages. The waiting worker could not activate while the old window
remained open, and the old UI timed out after 20 seconds. Reload was not an
escape because the old active worker serves its own cached role shell.

The owner guard also required the durable outbox and draft lists to be empty.
A rejected, offline, or retrying payload could prevent updating indefinitely.
The collector guard similarly counted durable records and retained completed
draft-write promises.

## Changes

- Accept the guarded legacy activation message only from a live, same-origin
  main role window when it is the only window. Recheck the client list before
  activation. Multi-window or unknown old-client situations remain fail-closed.
- For modern windows, require the existing coordinated freeze and approval
  from every live client. Preserve all prior static shell caches while older
  windows may still use them. Bound old cache retention to three prior releases
  after all live windows report the new release or after natural activation with
  no live windows. Do not delete future staged caches or other apps' caches.
- Owner/collector may update while durable queues have queued, rejected, or
  retryable operations, or exact locally persisted drafts. Block uncommitted
  values, active writes/sync, account changes, unreadable storage, and open
  editors/dialogs. Collector tracks only active draft writes.
- Leave request IDs, payload versions, IndexedDB database names/versions,
  storage keys, sync receipts, and backend migration head unchanged. Existing
  v1/v2 payload replay and server idempotency still apply.
- No routine update modal once running v467 or later. No forced reload during
  editing. Failed backend migrations or mixed shell bytes prevent staging.

## Deployment

Apply this incremental git patch on top of v466. Use the normal backend deploy
and the existing migration command in the deployment pipeline; there is no new
Alembic revision in this release. Inspect `/api/version`:

- `pwa_release` = `"467"`
- `schema_ready` = `true`
- `required_schema_revision` = `"a46200000001"`
- `offline_payload_versions` includes 1 and 2

If the release/schema check is unsuccessful, do not bypass it; repair the
deployment first.

## One-time transition for already-running old versions

An old cached application cannot acquire a new update guard before the new
service worker activates. Keep records in their original browser/profile.
First ensure any incomplete form is saved locally; server sync is not required.
If an old farmer shows the update dialog and is the only DairyAI tab, tap
update once after v467 is staged. If already running a blocked v464–v466 owner
or collector page, or if multiple old tabs are open, close all DairyAI app
windows and same-origin browser tabs while connected, allow the waiting worker
to activate normally, then reopen. Confirm v467 in the version marker.

**Never clear browser/site storage, uninstall, log out, switch browser profiles,
or delete queued records as an update workaround.** Export a recovery backup if
the current app offers it. The queue and drafts must be present after reopening.
Records with unresolved business conflicts stay visible for user review; they
are not magically accepted by the server.

## Regression commands

```bash
# Normal frontend regression
node --test frontend/tests/*.cjs tests/*.cjs

# Optional real previous-release updater/IndexedDB tests; requires fake-indexeddb
# installed in Node's module resolution path.
DAIRYAI_PREVIOUS_FRONTENDS=/path/v458/frontend:/path/v459/frontend:/path/v464/frontend \
  node --test frontend/tests/test_v465_worker_coordination.cjs frontend/tests/test_v467_durable_update.cjs

# Actual previous-release backend SQLite migration/replay tests.
DAIRYAI_PREVIOUS_SOURCES=/path/v458:/path/v459:/path/v464 \
  PYTHONPATH=backend:backend/tests python -m pytest -q backend/tests/test_v465_upgrade_replay.py
```

The previous-release tests use the actual archived JS and backend code, a
service-worker/message-channel simulation, fake IndexedDB and disposable SQLite;
they are not a substitute for an Android/Chrome/Render deployment check. After
deploying, verify both a v464 farmer and an owner with at least one unsent
entry using the actual production origin before wider rollout.
