# DairyAI v484 — Gross-rate and three-day actual settlement

## Why the v483 bill could show the base rate
v483 records an effective-dated preference separately from the dairy premium.
It deliberately freezes the rate at pricing time; a later profile edit does not
retroactively change an already-priced collection. A rate not configured for the
milk date likewise cannot result in a premium. v483 also deliberately valued
Diwali milk at the reduced base rate instead of recording a funded withholding internally.
The screenshot does not establish which saved rule or chart applied to the
specific live entry. Do not guess a rate or overwrite a finalized valuation.

## Pricing and billing
- For a BASE chart, opted-in regular and Diwali cow milk records both use chart
  rate plus the configured premium. For a GROSS chart the premium is already
  included; do not add it twice. An explicit opt-out receives the base rate.
- Diwali entries freeze the per-litre premium and the cash withholding. Settle
  on gross milk amount, subtract the withholding once, and recover Anamat and
  other deductions using the existing owner-configured recovery policy.
- No automatic opt-in based on Anamat. Existing legacy choices and dated rules
  remain valid. The existing Diwali distribution register allows a common
  payout rate and a farmer-specific override. New withheld amounts are distinct
  from historical reserve-only amounts. Award snapshots store the actual payout
  and withheld amount covered; the difference is not treated as paid to the farmer.
- Farmer-facing register, PDF, print, WhatsApp and daily notifications show the
  regular-bill milk rate without revealing base/premium composition. For Diwali
  farmers the displayed rate and milk amount exclude the deferred reserve; only
  actual other deductions appear (e.g. Anamat). Never display a Bakshis deduction
  or gross amount including unpaid Diwali money. The owner ledger retains gross
  procurement and reserve. Actual final payable is unchanged and authoritative.
- Historical finalized bills are not repriced. Historical data lacking a frozen
  rate/withholding is not backfilled. Current-term repricing is the existing
  explicit digest-confirmed repair, using the original rate chart and the saved
  rules chosen by the owner. It refuses reductions in previously priced net milk
  amounts and requires individual review for legacy reserve or allocated milk.
- Notification milk-only estimates use the same effective-dated Anamat formula
  as settlement; the actual funded deduction can differ when there are competing
  obligations, a confirmed current-term change, or insufficient earnings.

## Upgrade, then close 21–23 December 2026
1. Back up the production database and commit/stash local source changes.
2. From v483 project root, check/apply the v484 patch; then run the migration.
   `git apply --check --ignore-space-change DairyAI_v484_increment.patch`
   `git apply --ignore-space-change DairyAI_v484_increment.patch`
   `cd backend && python -m alembic upgrade head`
3. Deploy both backend and v484 frontend; allow the existing safe PWA update to
   complete. Sync collectors and validate pending purchase entries.
4. Configure the actual dairy Bakshis rate and chart basis in Bakshis/Rebate,
   then save farmer preferences and Anamat independently.
5. In the billing workspace, use Apply saved Bakshis rates. Select the date of
   the saved settings. Inspect the exact affected open-period range, rate and
   changes. Confirm only if agreed with farmers. This is an actual correction
   that sends updated notices only when a previously communicated rate or amount changes.
6. In the same billing workspace, select the actual early-settlement end date
   **2026-12-23**, with the first unsettled date **2026-12-21**, and preview.
   Open the farmer row to demonstrate the bill. Verify deductions, total payable
   and the period. This is not a trial.
7. When ready, finalize the actual dairy-wide settlement. Finalized history,
   notifications, PDF and bank Excel use the frozen snapshots. No live dairy
   data or bank payments have been accessed or executed by this patch.
8. The next open period is 24–31 December; once closed, the normal 1–10 January
   cadence resumes. Period-based installments and fixed fees belong to the
   closing bill, term interest prorates and per-litre withholdings follow milk
   entries. Do not finalize the 21–31 range again. The system blocks overlapping
   periods and links each newly settled V2/V3 row to its frozen CustomerBill.
   Early close applies to the current calendar term.

## Migration
a48400000001 follows a48300000001. Nullable columns: V2 frozen withholding,
V2 and V3 settled bill references, and the award's deferred amount snapshot.
Existing data is left alone; historical date locks still prevent duplicate
settlements. Do not downgrade the schema to roll back application code.
