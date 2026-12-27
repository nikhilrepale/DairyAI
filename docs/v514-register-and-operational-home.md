# DairyAI v514 — operational home and common register controls

Incremental release against v513. No database schema migration is required by v514;
the existing v513 dealer/payment schema and all farmer billing, session, notification,
offline queue and finalized document records remain in place.

## Behavior
- The home owner summary keeps the confirmed accounting fields unchanged and adds
  a separate operational projection of saved purchase and sale entries, including
  unconfirmed entries. It shows average FAT/SNF and quantity/amount on both milk
  cards; task counts are outside the cards. Morning and evening margin are compact.
  This is **not** a finalized bill or net business profit. Missing prices produce
  unknown totals; litres mismatches are labeled a purchase/sales difference.
- The pending-review task opens a combined review. The existing version-checked
  sale approval and purchase confirmation endpoints are reused. Complete,
  unchanged, non-warning readings may be approved/sent without a duplicate
  confirmation prompt. Warning, stale, incomplete and dirty rows remain pending.
- Milk landing pages offer entry, review and history; subordinate pages do not
  repeat the landing navigation. Existing billing drill-return remains first priority.
- Shared numeric keyboard controls provide selector/date stepping with Up/Down,
  movement with Left/Right, final forward/Down/Enter saving. The original select
  remains the submitted value. The original custom farmer grid is retained;
  display rounds to one decimal without modifying stored legacy readings.
- One cattle-feed purchase receipt can contain several different products and a
  single actual dealer payment. Receipt lines and payment are posted together.
  The original request key/body are kept in device-scoped storage before sending
  so a lost response can be retried with the identical request; acknowledgement
  clears that recovery record. Later payments still go through the dealer ledger.
  Add-line is intentionally separate from the final receipt save to allow several
  products and the actual payment to be entered before posting. Existing purchase
  and feed-sale APIs remain compatible.
- Daily feed sale continues to default to bill deduction, with cash/UPI available
  separately. Existing notification and billing posting pathways are unchanged.
- All served shell release markers are 514; cache upgrade uses the existing
  safe-update protocol and does not rename or clear the offline data stores.

## Validation in the development sandbox
- Node suite: 372 passed / 0 failed / 3 skipped (375 tests).
- Database/service suite: 12 passed, including v514 read-only operational totals,
  receipt idempotency, atomic rollback, tenant scope and single-day outlier baseline;
  existing v513 dealer/payment and notification tests, v505 PDF layout, v506
  offline pricing and billing presentation tests.
- Release contract: all runtime markers match v514.
- Actual Playwright browser smoke: **blocked at startup** because the sandbox's
  Chromium wrapper points to a missing executable. The new browser script and
  the existing browser suite are retained. The DOM-mode tests exercise mobile
  and laptop event handling, not pixel geometry or the Android system IME.
- Authenticated full application backend HTTP tests are blocked by the missing
  compatible native argon2 binding in this sandbox. No production system was
  accessed or deployed. Do not treat these results as a full end-to-end sign-off.

## Re-run before production
On a workstation/CI runner with the project requirements and Chromium installed:
```sh
python backend/app/services/release_contract.py --check
python scripts/ci/run-js.py
cd backend && python -m pytest -q
```
From the repository root:
```sh
CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v514_home_browser.py
CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v511_compact_milk_browser.py
```
Also run the existing billing/PDF, farmer session, collector and register browser
scripts on the intended devices. Check the keyboard/scroll geometry with actual
Android IME and on laptop, and exercise a staging receipt with response loss and
subsequent replay before deploying.
