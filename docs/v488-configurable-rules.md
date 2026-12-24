# DairyAI v488 — configurable dairy rules

Incremental release for **v487**. An additive schema; no data backfill or
conversion of the old rate/Anamat/Bakshis/ghasara rules. No new dependencies.

## Deploy

1. Back up the database using the existing deployment procedure. Apply the patch
   at the v487 repository root (`git apply --check <patch>`, then `git apply <patch>`).
2. In the existing backend environment run `alembic upgrade head`.
   Head must be `a48800000001` (previous `a48700000001`).
3. Restart/redeploy the backend and frontend together. Confirm `/api/version`
   reports release 488, schema_ready and shell_ready. Use the existing update
   mechanism in owner/collector/farmer apps. No IndexedDB/register/outbox format
   has changed.
4. Test a synthetic bill first, then inspect the actual open-term billing
   preview before finalizing. Do not downgrade after real rule postings without
   a database backup; the downgrade removes the eight new tables.

## Owner workflow

Management → **कपात व नियम**. New rules are drafts. Choose the calculation,
amount and effective date; use the optional conditions/limits and bill display
sections only when needed. The start of the current unfinalized term is the
default; finalized dates are rejected. Choose **बिल नमुना** for a single
synthetic 10-day, morning/evening register. Toggle rules, select a purchase rate
chart or the explicitly labelled ₹42 example, adjust FAT/SNF/quantity, and check
the result. The sample does not create farmers, milk, notices, debt, balances or
bills. Farmer/group selection only supplies matching settings; sample milk is
always synthetic. The ₹850 sample debt is adjustable. The original sample is
100 L at ₹42/L (20 × 5 L). Preview with no rules shows ₹4,200.

Only the owner can approve the reviewed draft. A newer configuration/audit change
invalidates the preview digest; preview again. Approved revisions are immutable.
To stop a rule, save a disabled revision with the intended effective date.
Discard an unwanted draft; the audit/history is retained.

- Quantity: proportional or full blocks (e.g. 1 L per 100 L), optionally
  calculate subsequent rules on payable litres; actual collection remains raw.
  Monetary shrinkage comes from the approved milk's frozen price.
- Rate: per-litre premium with BASE chart (add premium) or GROSS chart
  (premium included). Group/farmer choice: immediate, deferred, not applicable.
  In GROSS mode deferred/not applicable removes the premium from the regular
  bill; in BASE mode deferred does not add it. Deferred rate premium is not a
  farmer-visible deduction; owner sees the funded reserve for distribution.
- Anamat: optional configured rule replaces the profile/dairy Anamat rate only
  on matching lines, posting into the existing Anamat account. Exemption
  explicitly sets zero for the applicable configured Anamat. Other lines
  retain their existing Anamat rules. Overlapping enabled Anamat scopes are
  rejected conservatively.
- Credit, deduction, reserve and recovery: fixed, per litre or percentage.
  Actual or billable quantity, FAT/SNF/volume/month conditions, milk type, shift,
  centre, group, farmer scope. Conditions at bill level use litre-weighted FAT
  and SNF; entry-level conditions use one entry. Per-rule cap and permanent
  deduction lifetime cap; recoveries cannot exceed actual posted debt.
  Fixed bill fees are once per actual settlement (early segments are distinct).
  Fixed monthly fees run once on month-end settlements with eligible milk;
  arbitrary monthly formulas are not supported.
- All money uses decimal rounding. Quantity takes priority before financial
  recovery; common categories retain the existing owner-defined order; custom
  categories follow and have an independent recovery order. Carry-forward
  deductions are frozen as individual lots. Exemption or deactivation does not
  erase valid existing arrears. For reserve/debt, use बाकी / वाटप: manual
  obligations and funded reserve balances, with dated planned distributions.
  Full-term distributions move to the remaining segment on early closure.
- Groups are independent of physical milk species. Assign farmers in bulk,
  or use the farmer profile → दर व कपात → डेअरीचे कपात नियम. Override the amount
  or payout choice, inherit, or exempt. Overrides cannot expand scope.
- Configure custom bill labels, details, display order and optional zero rows;
  common deduction labels/order are separately configurable. Nonzero financial
  amounts cannot be hidden. Regular rate premiums are shown in the milk rate,
  deferred premiums are not disclosed as a deduction. The farmer receipt,
  owner preview and PDF use one frozen breakdown; Excel includes rule totals.
- Platform admin can draft and preview with temporary authorization from
  the owner (बिल मांडणी → DairyAI मदत); no approval or ledger access.
  History records actor, effective date, rule revision and changes.

## Compatibility and scope

The evaluator is typed, tenant-scoped and separated from collection,
inventory, message delivery and the UI. Existing registers and their rate
entry/send/cancellation code remain unchanged. New rules act on the settlement
snapshot, not on an already-sent collection receipt. Historical finalized
bill amounts and legacy settings stay unchanged. Do not create a second rule
for the same old Bakshis or ghasara policy; the settlement rejects concurrent
legacy and custom litre deductions to avoid double recovery. No automatic
migration of existing COW1/COW2, Bakshis or other agreements is performed.
Rules requiring a new mathematical operator/accounting category need a new
typed handler, not arbitrary user-supplied scripts. Report rule cost adjustments
are recognized at finalized settlement closing dates; raw daily collection
margin remains unchanged. Recoveries of debt/reserve and reserve releases are
not recognized again as profit. A custom permanent charge is not automatically
identified as business income.

## Verification

In the normal backend environment run the direct and authenticated suites:

`python -m pytest tests/test_v488_business_rules.py tests/test_v479_live_split.py tests/test_v484_gross_deferred.py tests/test_v485_open_term_bakshis.py tests/test_v487_feed_register.py`

Run `node --test frontend/tests/test_v487_register.cjs frontend/tests/test_v458_recovery.cjs`
and `CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v488_rules_browser.py`
from the project root. Verify the new owner configuration and actual
bank/payment/PDF flows on staging before a production billing day.
