# DairyAI v482 — owner approval, Bakshis preferences and registers

## Applying the increment to v481

This Git patch is an incremental source update against the supplied v481 baseline. It includes updated frontend and backend, migration, regression tests and this guide. Do not replace the existing database, configuration, secrets, virtual environment or local app storage.

1. Back up the production database and the v481 project; first sync outstanding operator/collector drafts and review any failed sync records. Test in a staging copy before production.
2. From the v481 repository root, run `git apply --check --ignore-space-change DairyAI_v482_increment.patch`, then `git apply --ignore-space-change DairyAI_v482_increment.patch`. If the check fails, stop and review local changes before applying.
3. In the existing backend Python environment, using the correct deployment's database configuration, run:

   ```bash
   cd backend
   python -m alembic upgrade head
   ```

   Confirm that the Alembic head is `a48200000001`. Do not run a database downgrade: it is deliberately blocked to preserve sales review history.
4. Deploy/restart the backend and the entire updated static frontend together. Verify that the backend and PWA release are 482. Let each installed PWA update through its normal safe-update workflow; do not clear browser app data.
5. Review any pre-existing sales dated on or after the migration day. Older sales are explicitly marked LEGACY because v481 had no sales approval; their historical report totals remain available. They are not represented as owner-approved records.

## Farmer Bakshis

Under **शेतकरी → दर व कपात**, choose either:
- **नियमित बिलामध्ये**: immediate Bakshis, already included in the milk rate/earnings.
- **दिवाळीला**: Diwali distribution, no immediate bonus credit.

Only one can be ticked. Neither ticked preserves the existing opt-out (NONE). The existing effective-date rules remain in place and prevent silently changing previously priced milk. The saved preference effective date is displayed. The farmer register can be filtered by latest saved preference (a scheduled preference is shown with its start date). Anamat remains a distinct per-litre deduction and never automatically assigns a Bakshis preference.

The existing dairy Bakshis policy must be configured with a positive rate to enable the selection; the existing cow-milk-only eligibility and chart basis are preserved. Existing already-withheld balances remain separate. New Diwali-mode milk is eligible for an eventual separate payout, but its rate/amount is not promised in the regular bill. Detailed bills, PDF/print views and bill sharing show preference/eligible litres when the frozen billing snapshot has that information. An immediate amount shown is informational, not an extra credit; no historical bill is repriced.

## Sales Sankalan and checking

Collector → दूध विक्री: choose day, morning/evening, buyer, milk type, litres, FAT and SNF. Existing sale rate chart provides pricing. Save submits a **pending** entry (not a confirmed sale); collector can correct or cancel their own pending/returned entries, and cannot approve or edit approved entries. Only active collectors assigned to a collection centre can use this flow. The new sales form requires a network connection; retry an unacknowledged save using its original request ID while the form remains open. The existing offline milk purchase/feed queues are unchanged.

Owner → दूध विक्री → तपासणी: select day/shift, inspect the record and approve, or return with a reason. Returned entries require a new review. Changes to an approved sale and term-wide sale repricing that changes money revoke approval. The API checks permissions, tenancy and record version.

## Main dashboard and navigation

- Each milk purchase/sales card shows confirmed litres and amount, and small litres-weighted FAT and SNF. Missing quality data shows a dash.
- V3 purchase counts only priced, owner-sent records without pending changes; approved V2 scans are included. The sale side includes only approved sales (and legacy historical dispatches).
- Profit/milk margin is sales minus purchase, unavailable until both sides have records, pending items are resolved and known shifts match. It is not an inventory-adjusted cash profit. Older unshifted records are compared by day. Date-range business report uses the same completion rules.
- Opening milk purchase initially displays the three tabs (entry, checking, register), not the register. Register views include explicit back navigation; nested register histories go back to the parent view rather than requiring reopening the app.

## Verification

From the project root, using isolated test configuration (never production data):

```bash
cd backend
python -m pytest -q tests/test_v482_sales_approval.py tests/test_v481_bill_rate_register.py tests/test_alembic_schema.py tests/test_farmer_master_register_v37.py tests/test_v471_register_workflows.py
cd ..
node --test frontend/tests/*.cjs
CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v482_review_browser.py
```

The increment was tested using isolated SQLite databases, Node tests and a Chromium mobile-sized synthetic owner/collector flow. Production deployment, PostgreSQL staging, real Android hardware and live data have not been tested in this workspace. Verify those before rollout.
