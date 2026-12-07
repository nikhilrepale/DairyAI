# DairyAI V392 — event-driven collector offline queue

## What this incremental patch changes

- Keeps the existing collector milk-entry IndexedDB outbox and removes its 12-second synchronization polling loop.
- Retries the collector outbox on browser `online`, `pageshow`, window `focus`, and when the tab becomes visible. These are events, not timers.
- Adds an IndexedDB `feed_pending` store and caches the collector's feed catalogue per dairy/user/centre scope.
- Allows collector feed sales to be recorded locally when offline (or when the feed-products request fails). The displayed price/stock is only a cached estimate; the server rechecks stock and calculates the final sale price at upload time.
- Adds `POST /api/v3/collector/feed-sales/batch`, with per-sale idempotency and partial success. Confirmed outbox rows are deleted only after a server acknowledgement; conflicts remain in IndexedDB for review and are not retried automatically.
- Removes the collector's manual sync button and the pending-sync status panel from the normal UI. The only offline-specific UI indication is one amber warning.
- Adds the same quiet amber connectivity warning to owner and farmer shells and bumps the service-worker cache version.

## Apply

Run from the DairyAI repository root:

```bash
git apply DairyAI-v392-offline-first.patch
```

No database migration is required. Restart/redeploy the FastAPI service and allow the service worker to install the V392 shell cache. Test on an installed Android Chrome PWA as well as desktop Chrome.

## Important scope boundary

V392 adds offline transaction entry and automatic upload to the **collector app** (milk was already queued locally; cattle-feed sales are added here). The owner and farmer apps receive the offline warning and cached application shell only. In the current V391 product, the farmer interface is a read-only account interface and the owner app has separate stock/financial workflows; this patch does not silently turn those into offline-write workflows. Owner-side feed sales and any farmer-initiated transactions need their own role-specific outbox integration and business-rule review in a later incremental patch.

## Operational behavior

- No connectivity polling timer is used.
- Browser `online` is only a hint. A real API upload must succeed before an item is acknowledged.
- Feed stock and price are authoritative on the server at sync time. A sale rejected for insufficient stock, finalized billing term, inactive farmer/product, or permission issues is retained as `REVIEW` and is not deleted.
- A lost response is safe to retry because the same `idempotency_key` is retained.
- Successfully acknowledged feed outbox payloads are deleted. Cached catalogue data is retained for the next offline session and is replaced on the next successful catalogue fetch.
- Browser storage can still be cleared by the user/browser. The collector's existing CSV backup remains available for milk queue/drafts; feed outbox export is not included in this increment. Do not clear site data while pending feed operations exist.

## Validation performed

- `node --check` for the collector scripts and shared offline warning script.
- `node frontend/tests/test_v392_offline_first.cjs`.
- Python compile check for `backend/app/main.py` and `backend/app/routes/centers.py`.
- Pydantic schema check for the new feed batch request.

The patch has not been deployed to your Render service or tested against your production database.
