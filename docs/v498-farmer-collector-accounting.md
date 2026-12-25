# DairyAI v498 — farmer, collector and accounting review

This increment applies to the **v497 PWA hotfix**. It is additive: no migration,
database reset, IndexedDB schema change, new offline-write queue, or changes to
the existing bill finalization, milk/feed register, payment export or message
sending controls.

## Farmer
- Home shows calendar-year farmer-visible milk receipts and earnings,
  currently effective purchase rate at FAT 3.5/SNF 8.5, today’s milk,
  and outstanding advance. Bank payout is not the same as milk earnings.
- Anamat eligible litres come from recorded finalized rate details; deposited
  Anamat is from the posted withholding ledger. Neither is an estimate from the
  current farmer rate. If old snapshots lack required details, show unavailable.
- Advance history lists all disbursements, including fully repaid advances, with
  date, principal, installment, principal repayments and charged interest
  linked to finalized terms. A new advance uses the existing transactional
  notification/outbox with date, amount and total outstanding.
- A replacement purchase chart is announced through the existing notification
  and outbox service, with benchmark old/new rates, effective and publication
  dates. Future rates don't replace today's benchmark until effective. A normal
  backdated chart does not imply corrections to already recorded milk; the
  existing explicit term reprice flow does correct eligible entries. Neither
  flow rewrites finalized bills. First activation and selling rate changes do
  not send a change notice. Benchmark is farmer-visible (including applicable
  immediate rate adjustment, not deferred bonus). Actual rates depend on milk
  quality and the effective rules.

## Collector
- A home with purchase, sale and feed entry cards, today’s counters, remaining
  expected milk slots for the indicated shift, and the existing sync status.
- Existing quick, recent, all-entry, batch, farmer, date and feed registers,
  confirmations and permissions unchanged. Home back navigation does not
  create another write or discard an active milk draft.
- Counts are obtained together from the existing register progress request
  and one small date/shift-scoped cached value. An offline count is labeled.

## Owner
- Settlement and payroll Excel review: advisory amber warning for absolute
  change of at least ₹5,000 in net payable. Gross and deductions shown side
  by side to help explain legitimate differences (e.g. advance repayment).
- Compare only matching identity and adjacent equal-duration completed
  regular milk terms, or the immediately preceding finalized salary month.
  New farmers/employees, missing history, open/incomplete terms are not
  falsely compared to zero. No recalculation of prior bills and no new
  finalization blocker. Changes to salary draft fields recalculate locally.
- Previous values included in existing bill/payroll read responses, not
  separate requests per farmer or employee. Milk entry correction links
  use the existing term-range drill/back flow.

## Offline and release
The farmer dashboard remains one request; older-year details and advance
history are on demand using the existing bounded scoped read cache (24
records, nominal 8 MiB per scope and 2 MiB per record). Old cached responses
without new fields remain valid. Collector counts are read-only metadata.
Existing owner and collector offline drafts, pending writes, acknowledgements,
farmer read cache and finalized-bill archive are not cleared.

Apply and verify:
```sh
git apply --check DairyAI_v498_increment.patch
git apply DairyAI_v498_increment.patch
python backend/app/services/release_contract.py --check
```

Deploy using the existing pipeline. Confirm /api/version reports release 498,
pwa_release 498, schema_ready=true, shell_ready=true. Apps adopt the verified
shell automatically when an internet connection is available and local work
is safe. An active unsaved edit or in-flight write may delay handover; do not
clear browser/site data to force it. Test notifications with a permitted device
and the configured existing outbox/push delivery before rollout.

Sandbox regression commands:
```sh
cd backend
python -m pytest -q tests/test_v498_farmer_and_comparison.py
cd ..
node --test frontend/tests/test_v498_accounting.cjs frontend/tests/test_v497_update_blockers.cjs frontend/tests/test_v496_review.cjs
```
