# DairyAI V381 — Verified 10-day billing reconciliation (apply after V380)

## Root cause

The old `SettlementService.customer_preview()` read only approved V2 `scan_rows`.
Collector/owner milk in V3 lives in `v3_milk_collections`, approved quality
in `v3_quality_tests`, and **frozen** rate/amount in `v3_milk_valuations`.
The owner `/api/v2/billing/finalize` handler rejected every term containing
any V3 row, even when it had already been approved, valued, and sent.
That produced the misleading screen: milk ₹0, feed deductions, and a blanket
V3 warning. Do **not** fix this by dropping the guard alone.

## Changes

- One term-scoped V2/V3 read reconciles milk into billed litres/amounts and
  immutable `CustomerBill.snapshot` lines; it does not copy V3 into V2.
- V3 is payable **only** if its owner-approved quality, valuation and `SENT`
  status are consistent. Invalid, unsent or duplicated milk blocks finalization.
- V2/V3 rows that identify the same farmer, date, shift, and milk type are
  flagged. No automatic duplicate removal because financial evidence matters.
- Historical priced V3 entries left in old `CHECK` delivery state now appear
  in owner Ready/Send so they can be explicitly sent.
- Owner billing shows record-level reasons and a Review/Send action.
- Owner `bills.pdf` and settlement `.xlsx` and farmer's own bill PDF continue
- Settlement Excel includes the collection-centre name beside each roll number,
  because roll numbers are unique per centre, not per dairy. The Centre column
  shifts later financial columns one position to the right; ICICI PAB column
  order is unchanged.
  using the immutable finalized snapshots, now containing approved V3 milk.
- No database migration or new external service is required.
- The backend continues to reject finalization for ongoing terms, unapproved
  scan rows, or overlapping finalized billing periods.

## Installation

From the project root, after applying V380:

```powershell
git apply --check DairyAI_V381_From_V380_Billing_Reconciliation_git.patch
git apply DairyAI_V381_From_V380_Billing_Reconciliation_git.patch
git add .
git commit -m "V381: reconcile approved V3 milk into term bills and exports"
git push
```

Wait until Render deploys and check `/api/version` shows `pwa_release: 381`.
Open/update the installed PWA; do not delete offline queue or site data.

## Your November 21–30, 2026 settlement

1. **Owner → Milk Management → Checking & Send.** Choose November 21–30,
   reviewing individual days and both morning/evening shifts.
2. Complete FAT/SNF and rate approval for records listed as `NEEDS_APPROVAL`.
   If the chart lacks a rate for the measured FAT/SNF, correct the rate chart.
3. Send rows in `READY` status, including historical priced `CHECK` rows.
4. **Owner → Billing → 2026-11-21 to 2026-11-30.** The preview should show
   included V3 count, nonzero milk earnings, and any remaining issues.
5. If there are V2/V3 duplicates (`DUPLICATE_V2_V3`), stop and reconcile them
   manually. Do not finalize a duplicate or guess which value is correct.
6. Once zero blocking records remain, and the term has ended, click
   **Finalize bills** once. That freezes farmer-specific figures.
7. Download **Settlement Excel** and **All farmer bills PDF**. A farmer can
   download only their own finalized PDF from the farmer app.
8. The separate ICICI bank batch still requires correctly configured debit and
   beneficiary bank accounts for **bank-payment farmers**. Cash farmers are not
   included in the bank batch. Excel/PDF settlement reports don't require bank
   details.

### Diagnostic API

Use the owner authorization token in the existing app:

`GET /api/v2/billing/preview?start=2026-11-21&end=2026-11-30`

Fields: `v3_included_count`, `unreconciled_v3_count`, `v3_issue_counts`,
`v3_issues`, `pending_scan_count`, `totals.milk_amount`.

`NEEDS_APPROVAL`: missing approved quality/valuation; `NEEDS_SENDING`:
priced but not sent; `DUPLICATE_V2_V3`: same farmer/day/shift/type found in
both ledgers; `INVALID_VALUATION`: rate, chart or amount fails consistency;
`UNKNOWN_FARMER`: V3 points at a missing tenant farmer.

**Frozen terms are not silently recalculated.** If a prior term was already
finalized incorrectly, do not change its DB rows manually. Handle it through
an audited adjustment or a carefully reviewed administrative correction.

## Verification

New tests create representative V3 milk, check approval/send gating,
prevent duplicate V2/V3 payouts, finalize the term, and export a real PDF and
XLSX from the same snapshot. Existing billing and PDF tests also pass.
Run:

```powershell
$env:PYTHONPATH = "backend"
python -m pytest -q backend/tests/test_v381_billing_v3_reconciliation.py backend/tests/test_pdf_download_v367.py
node --test frontend/tests/test_v381_billing_ui.cjs
```

A legacy V323 scan-review browser test fails in the unmodified V380
baseline; this patch does not alter that scan workflow.
