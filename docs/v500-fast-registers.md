# DairyAI v500 — fast registers

Incremental on the v499 release (the rate-chart UI hotfix does not overlap these changes).

## Owner
- Advance register opens on advance given. Enter the roll number (choose the centre only when the same roll exists in more than one centre), amount and optional per-bill installment. Annual rate is read from the effective dairy/farmer policy; legacy per-term rates are labelled as such, never silently converted. Save and send records an outbox notification, clears the row and focuses roll.
- Direct cash repayment is a separate transaction, applied to outstanding principal oldest-loan-first. The farmer sees a dated receipt, remaining balance, cash repayment, bill repayment and advance history. Finance mutations require the server; the form retains its request ID on retry.
- Term/farmer history is available with date arrows and dated add actions. Corrections are allowed only in open terms, require the expected amount (and installment on issuance), post ledger deltas and queue notices. Existing finalized statements are read-only.
- Feed sales, purchases, and stock are separate. Sales history opens a date or farmer list before the register. The shared entry editor uses exact roll resolution and product chips; the three most frequently sold feed types are counted from non-void dairy receipts in the last 90 days, with alphabetical tie-break. Other products are searchable. Existing stock and receipt correction, send, void and sync endpoints are retained.
- Milk-sale checking uses compact actions without changing approve/return/delete behavior. All entries groups dates with morning/evening choices. The farmer milk register accepts a roll directly and returns focus after a successful save.

## Collector
- The existing assigned-centre permissions remain in force. The same shared ranked feed chooser and exact roll input are used, with date arrows and date/farmer register navigation. Existing durable offline queues and owner-controlled approval/receipt sending are unchanged.
- Collector does not acquire loan-disbursement, cash-receipt or stock-purchase permissions. Corrections to already-sent feed receipts still require the owner; a collector can delete their own eligible pending receipt and re-enter it.

## Accounting and deployment
- Additive Alembic revision `a50000000001` creates `advance_cash_repayments` and adds a feed-sale date index. Existing advances, bill repayments, milk records, saved bill snapshots and outbox rows are not migrated or rewritten. Cash repayment ledger entries remain outside milk settlement payable.
- Cash receipts reduce principal for the existing term interest/installment calculation; this release does not replace the configured interest formula with a daily-interest engine. Repayment requires an open date and, where a finalized history exists, the next open regular term. Later cash receipts that affect an earlier draft block closing that earlier draft to prevent incorrect historical balances. If needed, finalize the previous period before recording a new repayment.
- The backend version, PWA manager, service worker cache version and all role shell asset versions are stamped together. IndexedDB schemas, keys and durable outboxes are unchanged.
- Run the existing release deployment process (including `alembic upgrade head`). Do not clear site storage. The new service worker updates when existing update guards permit. Back up the database before deploy; downgrade is refused if direct repayments exist.

## Verification
- Backend: `python -m pytest -q tests/test_v500_advance_register.py tests/test_v498_farmer_and_comparison.py tests/test_v499_billing_preview.py tests/test_v482_sales_approval.py`
- Feed: `python -m pytest -q tests/test_v500_feed_preferences.py` in a separate test process.
- Frontend: existing v487 register, v497 update-blocker, v498 accounting, v499 finalized archive tests.
- Browser: `python frontend/tests/test_v500_register_browser.py` and `python frontend/tests/test_v500_collector_browser.py` (isolated fixtures; set `DAIRYAI_CHROMIUM` to the Chromium executable). Smoke checks at 360px and 1280px for owner, 360px for collector. These are not live deployment tests, nor a delivery check for an external notification provider.
