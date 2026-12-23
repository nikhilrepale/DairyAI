# v473 — Diwali bakshis, frozen milk pricing and operating reports

## Owner setup

For a chart rate of ₹42 at FAT 3.5 / SNF 8.5, open **Payments → Bakshis / Rebate → Immediate bonus settings**, set ₹1.50/L and choose **Base chart**. Set the effective date; already priced milk is not changed. In the farmer profile select **In milk rate**, **Diwali distribution**, or **Not applicable**. The rule applies to cow milk. Other dairies need not enable it.

| 10 L example | Milk rate | Milk credit | Anamat ₹2/L (if applicable) | Payable before other deductions |
|---|---:|---:|---:|---:|
| Immediate | ₹43.50 | ₹435 | ₹20 | ₹415 |
| Diwali | ₹42 | ₹420 | ₹20 | ₹400 |
| Diwali without anamat | ₹42 | ₹420 | ₹0 | ₹420 |

New Diwali-mode milk is **not** a withheld bonus. The eventual bonus is a separate, agreed amount chosen at distribution; no undisclosed deduction or reduction of accrued balances. Existing gross-chart policies retain their declared basis for new pricing (e.g. ₹43.50 gross chart → ₹42 annual-mode price). With a ₹42 chart use Base chart, not Legacy full chart. Existing COW1/COW2 internal categories and old chart data are unchanged; farmer settings are not inferred from those categories.

## Diwali payment

The annual register lists eligible *unawarded milk litres*, from before or during the selected open payout term. Immediate-mode milk and non-participating milk under an active cow policy are not eligible. Historical milk under the old unconfigured scheme remains eligible; old yearly awards, special awards and allocated milk are excluded. The same farmer may reappear if new unpaid eligible milk exists. Drafts with no remaining eligible milk can be cleared.

Use the common rate as a starting value, then override any farmer. Zero means skip; for example, 100 eligible litres × ₹1.25 = ₹125. Selected rates and eligible litres are saved in the existing settlement credit register; finalization creates the award and allocations once. A changed eligible balance (late sync, correction, separate award) requires review before finalization. Older clients that omit the preview amount still receive a server-side snapshot.

Historical v472 deferred reserves remain fully payable in a separate **Previous withheld bonus · full balance** register. They are excluded from new annual eligibility and are not treated as profit. No history is rewritten.

## Business report

Home's existing milk margin opens the report for the same day without changing the billing term. Range reports use the same raw milk purchase and dispatch sources as the home dashboard. Daily rows separate raw milk margin from annual awards, rate differences, feed margin and expenses. Approved new bonus costs are recognized on the payout term end; scheduled drafts are shown separately and included in the estimate. Releasing an old reserve is not a new expense because the original gross milk cost already included it. Anamat and advance balances are excluded. Subscription costs are recognized once per actual term close. Expenses are based on recorded entries; the report is an operating estimate, not an inventory-adjusted or audited P&L, and incomplete purchase prices suppress profit.

## Deployment and compatibility

Migration `a47300000001` adds nullable pricing snapshots to V3 valuations and V2 scan rows, and an optional eligible-litre snapshot to settlement credit drafts. No historical rows are deleted or repriced. Apply the Alembic head before running the new backend. Downgrade is deliberately rejected once v473 pricing/drafts exist. Do not downgrade the DB to roll back a UI deploy.

PWA release and static cache version are 473; existing offline queue and request-ID storage remain unchanged. Deferred offline records use their collection-date rule when priced; previous acknowledgements and historical valuations remain immutable. Do not clear browser app data to update.

## Verification

Run the backend and frontend suites from their respective roots:

```bash
cd backend
python -m pytest -q tests/test_v473_annual_bakshis.py tests/test_v472_bakshis.py tests/test_v465_upgrade_replay.py tests/test_v466_daily_safety.py tests/test_v468_profile_settlement_isolation.py tests/test_v381_billing_v3_reconciliation.py tests/test_v422_settlement_queries.py tests/test_v471_register_workflows.py
cd ..
node --test frontend/tests/*.cjs
CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v473_annual_report_browser.py
```

Browser checks use isolated synthetic data. Test on staging with a backup of your PostgreSQL database before production deployment.
