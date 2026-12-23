# v479 — real split settlement, rate corrections, bank-readiness
Base: v478. No additional database schema migration. The v478 Anamat-history
migration and all older migrations must already be installed; keep the normal
`alembic upgrade head` deployment step. Do not downgrade or delete periods.

## Before issuing real bills
1. Back up production data. Sync **every** owner and collector device, including
   offline drafts. Review and Send all entries dated 21–23 December. The server
   cannot see another device's unsubmitted IndexedDB queue.
2. Retain a base chart of ₹42.00 at 3.5 FAT / 8.5 SNF. Save a dairy Bakshis rate of
   ₹1.50/L (base chart mode) with an available effective date. Choose Immediate
   or Deferred (annual distribution) on each applicable farmer. Do not change
   existing milk type or historical chart values to achieve this. Any actual
   bonus agreement must match what the farmer is owed.
3. For farmers who agreed to ₹2/L Anamat for the current term from the 21st, use
   the explicit current-term choice in the farmer profile (v478). Ordinary
   changes default to next term. No backdating into finalized periods. Farak
   remains a separate signed line; Anamat is an actual savings deduction.
4. On Farmer Payments, choose Apply saved Bakshis rates. Select the saved
   settings date (today or tomorrow), preview affected open-term entries and
   verify their amounts, then confirm. This updates only the unpaid segment,
   preserves the original messages, and sends corrections to already notified
   farmers if the payable milk amount increased. It stops on ambiguous legacy,
   allocated, duplicate or pending valuations and does not reduce an already
   priced milk amount in bulk. Immediate rate is shown simply as ₹43.50/L.
   Deferred farmers receive the agreed base rate and separate eligible annual
   Bakshis at distribution, with Anamat separately itemized on the bill.
5. Import missing beneficiary accounts from the old workbook, if available.
   Match by roll and farmer name (map workbook centers when rolls repeat).
   Preview masked accounts and IFSC, verify against bank records, then commit.
   Existing accounts are not replaced, and ambiguous/duplicate/invalid rows
   are not imported. Store account numbers as text in Excel to preserve leading
   zeros. The owner must also enter the dairy debit account. Missing farmer
   bank details do not block sending bills; they block bank-file generation.

## Real settlement
- In Farmer Payments, select Actual bill through today. On 23 December this
  selects 21–23 December. Review the totals; it is not a sample or trial.
- Finalize bills. Bills and farmer-inbox notifications are committed together;
  push delivery depends on the existing notification worker and device setup.
- Print all bills (PDF) and export the settlement workbook. Bank Excel is a
  separate ICICI file, only available when required accounts are complete.
  Downloading it does not transfer money. Verify the file and prior transfers
  before uploading to the bank. Re-export produces an explicit repeat warning.
- Existing CASH behavior assumes cash payments settled at finalization; the
  owner must actually hand over those amounts and reconcile separately.
- The next open window is 24–31 December. At its end, finalize only this
  remainder. 21–23 cannot be included again. From January the normal 1–10,
  11–20, 21–month-end calendar cadence resumes.
- Milk, Farak, Anamat and feed are computed for the actual billed segment.
  Fixed management/platform fees and principal installments fall in the
  calendar closing bill, once; term interest is prorated over actual days.
  A scheduled distribution for the full current term moves to the remainder.
  Annual eligibility and available savings checks still apply.
- Finalized data is immutable; no rollback/reset on returning to regular billing.

## Display and checking
FAT/SNF integer readings display with .0; normal new entries are one decimal.
Existing historical readings with additional precision are not silently rounded.
Tapasani Send submits directly, retaining click-to-edit for the reading fields.
Messages show the actual milk rate, without an extra rate label about Bakshis.

## Limits
No live dairy, Render or real bank is accessed by the test suite. There is no
guarantee of actual bank settlement or push receipt until verified in production.
