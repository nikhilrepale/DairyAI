# v478 – trial bills and dated Anamat agreements

## Demonstration on 23 December 2026
1. Sync all owner/collector entries on all devices; complete Tapasani and Send for 21–23 December.
2. Owner → देयके व पगार → शेतकरी देयके → नमुना बिल (PDF / Excel).
3. Trial defaults to the current Indian business term start and today. Choose 21–23 December. No live period is shortened.
4. For a ₹42 base chart, set sample premium ₹1.50; select Base rate. Use per-farmer choices (or explicitly use saved rules or the old Cow 1/2 group shortcut, and review).
   - Diwali distribution: ₹42 daily milk rate, Anamat ₹2/L.
   - Immediate: ₹43.50 daily rate, Anamat ₹0/L if agreed.
   - Farak is signed and shown separately from both the milk rate and Anamat.
5. Generate. Check sample totals and previous-vs-trial gross milk value. Obtain all-farmer PDF or settlement XLSX. Export is disabled until server records are reconciled and this device's queue/drafts are synced. It cannot detect an offline queue on another device, so sync every collector first.
6. Close the dialog. There is no trial state to revert and no payment, annual-bonus allocation, loan repayment, notification, frozen bill, or history entry is created. The Excel sheet is a settlement review report, not a bank upload.

The sample calculation uses frozen chart pricing, removes an already-applied premium before applying the scenario, and does not reprice FAT/SNF using the current chart. Legacy records whose bonus adjustment cannot safely be reconstructed are blocked. Trial export requires an exact preview fingerprint; changed data requires a new preview. Sample PDFs are marked on each slip and page; the workbook is explicitly marked on each row.

## Actual normal billing
The trial does not retroactively rewrite the 21st–23rd real milk entries or previously sent messages. For a real new Anamat agreement, the farmer's default is effective from the next normal term. The owner may explicitly choose the beginning of the current *unfinalized* term **only after confirming the farmer agreed to that deduction for the entire term**. Gross milk messages remain unchanged; the bill clearly itemizes the actual recovered savings. Earlier finalized periods are immutable. Historical farmer agreements remain available after editing the rate (zero can explicitly stop a scheduled/active farmer deduction).

Real Bakshis settings continue to use effective-dated pricing; the settings page suggests the next day with no existing priced milk. Thus immediate customers receive ₹43.50 in the actual rate for eligible new entries. Already-sent entries remain frozen; actual retroactive price changes would require a separate reviewed correction and corresponding notification. Trial overrides do not alter annual eligibility or the business profit report.

The usual advance installment and interest rules are reused for the sample (the trial calculation is not an authorization to recover them early). Actual past custom settlement periods remain supported; an unfinished current term beginning at its normal start cannot be finalized through the real endpoint.

## Deploy
Apply the patch over v477, keep the existing database, and ensure the Render startup command runs alembic upgrade head before Uvicorn. New additive migration a47800000001 adds and backfills positive legacy farmer Anamat agreements without altering milk, messages or finalized bills. A legacy zero still follows the dairy policy until an explicit override is recorded. Do not downgrade/drop the history table after actual changes; the trial itself requires no rollback.

## Validation
Synthetic v477-based SQLite backend and Chromium mobile browser. Includes prior-price replay, trial PDF/XLSX, digest mismatch, pending/foreign records rejection, next-term/explicit-zero agreements, current-term consent, finalized lock, migration backfill, and regression tests for regular bank exports, advances, Bakshis and farmer session recovery. The old v431 register suite has three reproducible pre-existing failures; the old pilot test expects negative payable/unfunded deductions and fails identically on v477. Production PostgreSQL and Render were not accessed.
