# DairyAI v466 — operational safety and faster registration

**Base:** v465. No new Alembic revision, IndexedDB database/store/version, or destructive migration. Use the normal migration-first deployment and staged shell update from v465. Do not delete browser storage or reinstall to upgrade.

## Behaviour

- A draft settlement preview isolates expected farmer-specific recovery/Anamat conflicts and bill-detail reconciliation discrepancies. Valid bills still appear, but totals are explicitly partial and copying/export/finalization is not permitted. Finalization remains atomic and strictly revalidates the complete term. Existing finalized snapshots are not recomputed. A business report with an unresolved settlement issue shows unknown milk cost and surplus, never a fabricated partial profit.
- An owner can lower a blocked Anamat draft to the funded amount or remove that particular distribution from the current term. Both actions require explicit confirmation, the current expected draft amount, the dairy lock, and an audit record. Removing it does not pay money, alter the savings ledger, erase the balance, or automatically schedule a later distribution. Reopen Anamat distribution in a later term to schedule it. Unexpected database or programming failures still fail closed.
- Settlement finalization checks the owner's local queue/drafts as well as the existing server-side pending/reconciliation checks. Other offline devices may still hold unsent entries: verify their synchronization before closing a term. End dates use Indian business days; existing same-day finalization policy is retained.
- Sales history uses mobile cards and desktop rows. Edit/cancel is permitted only for sales recorded on the current Indian business day. Sale creation keeps the existing delayed-entry policy; historical adjustments require a separately authorized future workflow. The sales edit API remains online-only and stale records cannot silently overwrite history.
- New owner entries (quick or new full-term rows) use explicit REVIEW intent. They are priced but remain in the Tapasani pending list. Send all captures all pages in the current review scope, skips unsaved local or changed-version rows and invalid prices, and submits stable expected-version batches. Already sent records corrected in Sarva Nondi still send an immediate correction; pending records stay pending. The server retains legacy client semantics for v1 requests, including older durable operations. v2 is specific to the owner manual milk endpoint and carries review intent as part of the request hash. Old v1 payload hashes are unchanged. Unknown or downgraded payload versions are rejected, not silently retargeted; queued data remains available for review and recovery. Deploy backend and shell as one release; don't roll back the backend alone while v466 queues are active.
- New farmer registration is one scrollable form with one Save button. Basic information, bank and collapsed rates remain logically separate. Existing profile editing keeps its tabs. Account holder name is suggested from the entered farmer name and must be checked against the passbook (no guessed English transliteration). Bank/cash toggling, mobile validation, account number confirmation, optional data consent and existing financial policy inheritance remain intact.
- The saved branch picker uses the dairy/user scoped IndexedDB directory. Search works locally by name, branch, IFSC and SBI alias; recent selections are ordered first. No search keystrokes make a network request. An initial load or stale directory refresh can make one directory request, and a bank save updates the cached directory when complete. Server validates the selected routing reference before storing bank details. Account numbers are not added to the directory. The IFSC itself must be verified against the bank/passbook for new entries; the UI does not claim live bank verification.

### Optional old-bank backfill

Existing saved/imported branches are already included in the directory. For accounts predating that feature, an authorized operator may run the following from the backend with the existing DATABASE_URL and BANK_DATA_KEY, after taking a database backup:

```
python -m app.services.bank_branches --dairy-id <ID>
python -m app.services.bank_branches --dairy-id <ID> --apply
```

The first command is dry-run only. The operation inserts missing, unambiguous bank/branch/IFSC metadata from encrypted farmer records; it never overwrites directory rows or edits accounts. It emits only aggregate counts, skips incomplete or conflicting candidate metadata and fails if encryption cannot be decrypted. No backfill is needed for banks already saved in the directory. A subsequent directory refresh will show additions. The normal directory's existing 1,000-branch bound remains; a larger directory needs a separately designed paging/cache strategy.

## Verification

- 29 focused backend tests passed: v466 safety, v458 recovery, v381 bill reconciliation, v449 milk sales and v464 milk register. The tests include shortfall isolation, compare-and-set review, idempotent finalization, no negative/unfunded savings, owner review and correction notifications, old-v1 replay, business-day sale guards, bank reference validation, reuse and optional backfill.
- Four real release-to-release SQLite/Alembic upgrade cases passed, starting with actual v458, v459, v464 and v465 source checkouts. The previous release commits some operations and loses the response; remaining operations are submitted after upgrade, and replays are verified for uniqueness. Existing IndexedDB upgrade tests also run in the Node suite.
- Node suite with fake-indexeddb: 274 passed / 277 total, including four new focused frontend tests. Three pre-existing v465 failures are unchanged: auth_login_ui, staff_activation_ui and owner_register_v431 existing record inline editing. Five older backend assertions in v430/v431 also fail identically in the clean v465 baseline (legacy direct notification behaviour, rate chart fixture, receipt hash fixture, and old available-Anamat expected row assumptions). They were not masked or reported as passing.
- Full Android/Chrome visual rendering was not verified in this environment: the local Chromium executable is absent. Mobile markup and responsive CSS, action gating, bank filtering and review pagination are covered by Node tests. Run the visual smoke test on the Render test environment before production rollout. PostgreSQL production locking, real push delivery and actual dairy accounting data were not tested against production.

## Suggested Render smoke test

1. Deploy updated backend and frontend and complete existing migrations. Confirm `/api/version` reports release 466, schema_ready true and payload versions 1/2. No forced reinstallation or cache clearing.
2. Open a v465 device with pending offline writes; reconnect, allow sync, let v466 update automatically, and verify each original farmer/day/shift/quantity.
3. Add milk in the owner app (and collector app), check Tapasani shows it, and confirm a batch of more than 80 records. Verify one notification per approved entry; edit a sent entry from Sarva Nondi and verify one correction.
4. On a phone and on laptop, verify milk sales renders cards and table respectively; past sales have no edit/cancel controls. Today edits retain the original rate chart. Try an old-sale API mutation: expect 409.
5. Create a farmer with a saved bank, verify local search as you type without extra API requests, confirm correct IFSC and account confirmation. Add a new verified branch and reuse it. Check cash payout hides bank fields and existing profiles still open.
6. Seed a draft with insufficient Anamat only in test data; view the affected farmer and unaffected bills, resolve the discrepancy and recheck, then finalize once. Verify PDF/Excel exports reconcile and unchanged finalized bills remain unchanged.
