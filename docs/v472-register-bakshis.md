# v472 — register and optional milk bonus
Apply only after v471 (a46200000001). Run the additive Alembic revision a47200000001
before starting the v472 server. Never delete browser storage or clear pending
milk queues to force a PWA update. The offline storage names and existing create
receipt protocol remain unchanged.

## Owner and collector
- Milk purchase continues to open the existing three tabs. A date/shift selected
  from All records opens its scrolling register list (no repeated filters).
- Register uses exact numeric roll search, previous two saved rows, large
  quantities, FAT and SNF, and rate/amount without horizontal scrolling.
- An owner correction to a confirmed entry in the new register is staged, not
  announced or substituted in the farmer app until Checking confirms it.
  Undo discards the proposal; cancellation is sent only when confirmed.
  Finalization blocks outstanding proposals. Collector confirmed rows remain
  read-only. Existing direct correction API clients retain their prior semantics.
- Milk sales remain editable according to the original same-day policy.
- The collector history register and cattle-feed history use scrolling lists.

## Optional bakshis
Owner > बक्षीस > बक्षीस नियम: enter the amount per litre and whether the chart
already includes it (GROSS) or the amount is added to its base rate (BASE).
Select an effective date not preceding current priced or finalized records.
Each opted-in cow farmer can choose immediate payment or deferred annual payout
under दर व कपात. No mode is enabled automatically. Legacy COW1/COW2 keys,
financial history and charts are not rewritten.
With base rate 42 and bonus 1.50, 10 L is 435 gross; if deferred, reserve 15,
and anamat at 2/L is 20, resulting in 400 payable before any other deductions.
Immediate payment has a normal rate of 43.50 without a special bonus label.
The deferred reserve is separately accounted for and released through the
selected term's bill; already released amounts cannot be re-released.
Valuation data freezes the mode and bonus at approval; subsequent corrections
use the original chart and rule. Existing historic valuations are not repriced.

## Verification
- Actual Chromium browser tests: owner 320, 360, 390, 720, 1024 and 1440 CSS px,
  collector exact roll, scoped farmer list, confirmation read-only and history.
- Node suite: 262 passed, 2 skipped.
- Backend regression selection: 30 passed, 1 skipped; one pre-existing legacy
  collector sync test expects immediate notifications for unconfirmed milk and
  also fails against v471. v472 retains owner-check-first notification behavior.
- Additional focused final check: 7 passed (bonus reserve, staged edit/cancel,
  farmer profile settlement isolation and owner/collector review).
- SQLite upgrade through a462 to a472 succeeded. Production PostgreSQL and
  physical Android keyboard behavior must be verified on a staging instance.
