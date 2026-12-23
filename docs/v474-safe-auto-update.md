# v474 — automatic, migration-aware PWA updates

## Incident
v473 reported its release correctly but `/api/version` still compared the
database to the hardcoded v462 Alembic revision. After v472/v473 migrations the
readiness flag was false, so installed v471 workers could not stage the new
shell. Backend release and installed UI release are different facts.

## Deployment
Deploy the complete backend and frontend together, with the standard
`alembic upgrade head` step before serving the release. There is no new
database revision in v474. The expected revision is derived from the packaged
Alembic graph, including multiple heads, and compared with live DB revisions.
The service worker fetches and verifies the manifest and each required startup
asset (all three roles) before activating. Failed staging drops only the new
static cache, keeps previous working shells, and retries automatically.
The updater observes an already installing worker, retries failed downloads
with bounded backoff, and checks when online, focused, or visible periodically.
It also checks the release of the active worker, so a missed controllerchange
event cannot permanently strand an otherwise idle future client.
No user consent dialog is required in the new owner, collector or farmer apps.

For a v474 deployment, open `/api/version`:

- `release` and `pwa_release`: both "474"
- `schema_ready`: true
- `required_schema_revision`: "a47300000001" (v474 has no new migration)
- `database_schema_revisions`: equal to `required_schema_revisions`
- `shell_ready`: true; `assets` and `shell_assets` contain file digests.

The installed UI should show DairyAI v474. A diagnostic JSON tab does not
participate in the activation vote. If a real app tab is typing, saving,
cannot read its local stores, or is suspended, it may still veto activation.
On an older installation, finish saving the current entry, dismiss open
dialogs and return home; if a legacy/suspended tab still vetoes the update,
close all DairyAI app windows and reopen while online. Never clear browser
storage, uninstall the PWA, or delete pending writes to resolve an update.

## Data safety contract
The static shell is deliberately separate from the durable owner and collector
IndexedDB outbox/drafts and the farmer cache. Saved offline work (including
failed/conflicted/retryable operations) may survive activation without being
synced beforehand. Live tabs vote only after local durability checks; the
worker does not force an editing or unknown tab to reload. Original request
identities are preserved for idempotent replay. Failed migration or partial
shell staging does not replace the previous worker. Future migrations must
preserve backward-compatible API payloads and keep the version 1/2 replay
adapters; dropping or changing their meaning requires a separate migration
plan. No web application can protect data deleted by OS storage eviction,
manual browser clearing, or device loss.

## Tests
- Real older backend fixtures: v458, v459, v464, v471, v472, v473. Seed
  historical rows and offline requests, apply real Alembic upgrades twice,
  replay old and new request formats and check duplicate protection.
- Unit tests: migration-head readiness including future heads and actual
  HTTP asset digest matching; waiting-state races, backoff, multi-tab
  coordination, legacy clients, manual update behavior, durable guards.
- Optional real Chromium upgrade harness:
  `OLD_FRONTEND=/path/to/older/frontend CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v474_browser_upgrade.py`.
  Uses synthetic API/idle-session guards, actual role HTML/JS and actual
  IndexedDB; backend replay tests separately cover application API behavior.

### Verification for this patch
- Actual Chromium v471, v472 and v473 to v474: automatic live handover of all
  three role pages after the migration became ready and simulated busy-session
  guard cleared. Real owner outbox and drafts (including an unrelated account
  scope), collector milk/feed outbox and drafts, and farmer bill cache remained
  exactly unchanged. A version JSON tab was left open.
- Actual old-backend fixtures passed six migration/replay scenarios. Node
  regression suite covered v474 and the prior application workflows.
- Tests use local SQLite and Chromium; a production Render/PostgreSQL deploy
  and physical Android/iOS devices were not accessed.
