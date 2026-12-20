# DairyAI v441 — farmer register, correction transparency and compact bills

Apply to v440. Deploy backend and PWA together. No database migration, dependencies,
CI configuration, or financial settlement formula changes.

## Workflows
- Farmer home: current 10-day billing term, previous/next arrows, a date once for
  every pair of morning/evening shifts, litres, FAT, SNF, actual rate and amount.
  Missing and pending entries are distinct. Last terms may contain 8–11 days.
- Farmer bills: finalized snapshots only, latest first, historical term arrows,
  receipt totals and daily entries directly in the same view. The selected term
  is also used for the detailed portrait PDF. No duplicate month selection.
- Corrections: exact old and new litres, FAT, SNF, rate and amount plus the
  rupee difference if both valuations are known. A correction notification
  represents its own version even if the entry has subsequently changed. Legacy
  audit rows may not have old values; do not infer a historical price or loss.
  Collection and correction lookups remain dairy- and farmer-scoped.
- Messages: collapse routine milk notices, without removing messages or unread
  indicators. Corrections, deductions and dairy messages remain visible.
- Owner: existing finalized-term PDF action downloads all active bills in one
  A4 portrait document, two half-page slips per sheet when they fit. An odd
  last bill uses one half sheet. A slip with unusually many lines or financial
  adjustments gets extra space/pages, rather than hiding any data. The compact
  print format uses one day per row and AM/PM subcolumns. Individual preview
  uses the detailed PDF; its print-ready PDF button requests the compact copy.
  Use actual size (100%) and portrait; do not force landscape. The old unused
  browser-rendered print helper is not the active PDF endpoint.
- The PDF and farmer UI use the same read-only settlement breakdown from the
  finalized snapshot. Existing posted totals are not overwritten. If the
  itemization does not reconcile, a labelled difference is shown and the dairy
  must check that historical bill. This is not a migration or a repair of
  previously posted balances.
- Farmer register, correction messages, finalized bills, associated PDFs and
  affected owner term/feed displays use DD-MM-YYYY; compact same-month
  table rows show only the day. API dates and native date input values still use
  ISO. Native chooser display follows the device locale.

## Verification
Run in the v440+441 checkout:
```sh
node --test frontend/tests/*.cjs frontend/tests/*.js tests/*.test.cjs
cd backend
DATABASE_URL=sqlite:///:memory: python -m pytest -q tests/test_v441_bill_layout.py tests/test_term_ledger_v329.py tests/test_pdf_download_v367.py tests/test_printable_bills.py tests/test_v381_billing_v3_reconciliation.py tests/test_farmer_difference_and_onboarding.py tests/test_collector_offline_sync_v312.py tests/test_v435_performance.py tests/test_v436_recovery.py tests/test_v440_master_directory.py
```

In the test deployment:
1. Open a farmer with confirmed and pending milk; compare the compact register
   with owner records. Navigate backwards/forwards and check the selected term.
2. Correct a disposable test entry from 10 L at ₹40/L to 9 L. Confirm the
   correction shows ₹40 less, the current amount ₹360, and the old amount
   ₹400. Correct again and verify the first notice still shows its first edit.
3. Check existing finalized bills, positive and negative balances and historical
   items; compare PDF, farmer bill, and owner settlement totals. Investigate any
   discrepancy instead of altering the historical snapshot.
4. Download owner all-bills PDF for 2 and 5 normal farmers: expect 1 and 3
   portrait pages. Verify a full 11-day term, long names, three-decimal quantities,
   and non-zero deductions. Check both individual view and compact PDF.
5. Test a narrow Android screen and offline cached history; verify the register
   is readable, no clipped amounts, and notice opens the correct edit.
6. Confirm PWA displays DairyAI v441 after update. No production data or
   deployment commands were executed by the patch author.
