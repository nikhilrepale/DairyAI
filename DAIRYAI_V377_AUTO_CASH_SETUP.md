# DairyAI V377 — Automatic cash accounting, milk check, weekly entry and cattle-feed batches

Apply the **full V377 patch after V375** from the Git repository root:

```bash
git apply --check DairyAI_V377_From_V375_git.patch
git apply DairyAI_V377_From_V375_git.patch
git add .
git commit -m "DairyAI V377 automatic cash accounting and bulk workflows"
git push
```

If you **already applied V376**, use `DairyAI_V377_From_V376_git.patch`
instead (do **not** apply both patches).

Render start command must still run `alembic upgrade head` **before** starting
Uvicorn. The new PostgreSQL migration adds `customers.payout_method` and the
`cash_bill_payments` register. Legacy farmers remain `BANK` by default until
the dairy owner chooses `CASH`.

## Owner workflow

1. **Farmer setup**: Choose **रोख रक्कम** (cash) or **बँकेत जमा** (bank). Bank
   fields are optional and hidden for a cash farmer. Existing bank details
   are retained if the farmer switches to cash. Changing this preference does
   **not** retroactively change a finalized bill.
2. **Billing**: Finalize the term through the existing guarded billing flow.
   Cash farmers
   do not appear in the ICICI bank file and do not require bank account data.
3. **Automatic cash accounting**: On finalization, the backend automatically
   records every positive cash payout from the frozen bill as **assumed
   settled**. There is **no cash-paid button**, checkbox, extra confirmation,
   or separate owner workflow. The billing view displays only the total cash
   payout and farmer count. This is the dairy's accounting convention, **not
   proof that physical cash was delivered**. The automatic record is *not*
   another milk/feed deduction; it prevents double booking. Bank file
   downloads are **not** proof of bank settlement.
4. **Milk review**: Open **तपासणी व सूचना**. Rates and amounts for complete
   stored FAT/SNF are previewed with the authoritative rate chart. Click
   **FAT/SNF पूर्ण असलेल्या सर्व नोंदी पुष्टी व पाठवा** to approve complete
   rows for the selected date/shift/centre; the server skips invalid pricing
   and incomplete rows. Individually changed on-screen values must first be
   confirmed; unsaved edits are not silently included in the bulk action.
5. **Weekly backdated milk**: In **संपूर्ण टर्म**, click a **+** empty day cell,
   or **शेतकरी / रिकामी ओळ** to add a farmer missing from the sheet. Set
   litres, FAT/SNF, and save. Newly entered milk remains in Check until owner
   approval; finalized terms remain immutable.
6. **Cattle feed**: **अनेक शेतकरी एकत्र** adds multiple sales by typing part
   of a roll, Marathi/English name, or centre. Confirm each farmer's full name
   and centre (roll numbers may repeat across centres). Up to 250 sales can be
   submitted in **one atomic transaction**; each line retains its request key
   for safe retry. Single-sale flow also offers **जतन व पुढील शेतकरी**.

## Important existing billing limitation

The original code *intentionally blocks finalizing periods containing V3 milk
collections* because its V3-to-legacy-billing reconciliation is unfinished.
This patch **does not remove** that safety check. The new cash settlement
register applies to periods that are actually finalized, and must not be used
to imply that un-reconciled V3 milk has already been paid. A separately verified
V3 billing bridge is required before those terms may be finalized. Do not
bypass the check in a production database.

## Safety checks

- Backup PostgreSQL before running migrations; test on the demo dairy first.
- Preview cash totals and bank rows separately; check that a cash farmer has
  no bank-detail warning, no ICICI line, and no cash-paid button.
- Finalize a small test period with a cash farmer and confirm that an automatic
  cash record was written once, with the expected finalized bill amount.
- Test same roll in two centres for milk and cattle feed; both records must
  resolve by different, stable `customer_id` values.
- Test partial FAT/SNF and missing rate-chart values: these must not be bulk
  approved.
- Test backdated entries in an open term versus locked finalized term.
- Force a failed cattle-feed batch by entering excessive stock quantity and
  verify that **none** of the batch lines was committed.
- Confirm `/api/version` reports `pwa_release: 377`. Installed PWAs use the
  existing update process; users may have to reopen the application or select
  **Check app update** to activate the new service-worker shell.

## Test status

JavaScript syntax and Python byte-compilation pass. Browser-side regression
tests pass except for a pre-existing older `test_scan_review_v323.cjs`
assertion (also failing against the V375 baseline). Full PostgreSQL integration
tests could not be executed in this workspace because SQLAlchemy/Alembic/pytest
are not installed. Validate the Render migration and the smoke tests above
before trusting real cash reconciliations.
