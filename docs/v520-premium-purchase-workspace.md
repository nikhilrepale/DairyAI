# DairyAI v520 — Premium purchase workspace

Incremental update from **v519**. No database migration, journal rewrite, offline-store schema change, activation/session change or cache-clearing instruction is introduced.

## Owner and collector experience

- Feed sales remain the first destination. Purchase & stock opens a purchase overview with a direct Purchase entry / Resume purchase action, and three separate cards: Purchase history, Dealer accounts and Stock.
- The cards read the existing term/calendar, supplier-account and warehouse APIs. Missing figures are displayed as unavailable rather than invented zero balances. Purchase drafts and their recovery keys are unchanged.
- Purchase history keeps its term and all-time dealer filters. Switching to By dealer focuses the dealer chooser; Arrow keys move between receipt cards, and Enter opens the selected receipt. The existing receipt editing and payment workflows remain intact.
- Dealer accounts show one card per dealer, with cumulative paid, outstanding/credit, and purchases as of the selected term end. Opening a dealer exposes Transactions and Payment actions at the top. Wide screens keep cards beside the detail; narrow screens show the detail alone. Back returns to the card list. Dealer creation and owner-only payment permissions retain the original APIs.
- The dealer-payment idempotency key, recovery localStorage key (`dairyai-v519-dealer-payment:<scope>:<id>`), allocation endpoint, decimal amount and retry behaviour are retained. Stale ledger responses cannot overwrite a different dealer.
- Owner milk purchase/sale and checking, plus collector milk purchase/sale date and shift styles, explicitly place date, sun and moon on one row. The existing shared keypad, register row layout, validation, messaging, and bill markup remain unchanged.
- Subtle focus, hover, selected-card and transition effects are scoped to the new workspaces/navigation. Reduced-motion preferences disable transitions.

## Verification

`python scripts/ci/run-js.py` runs the full frontend regression suite including `test_v520_premium_workspaces.cjs`. The new DOM cases exercise the read-only hub, laptop/mobile interaction handlers, supplier focus, payment recovery and duplicate submission protection, manager permissions, stale-response protection, and actual feed route/back handlers.

For physical layout and touch/keyboard acceptance in an environment with Chromium:

```sh
CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v520_premium_browser.py
CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v516_purchase_browser.py
```

The first script uses isolated API fixtures and tests 320px / 390px phone and 1280px laptop layouts; the second covers the existing purchase register and receipt correction/payment workflow. Optional `DAIRYAI_SCREENSHOTS` captures rendered screens. No production payments or farmer messages are sent.

Sandbox limitations: the provided Chromium wrapper could not start because its executable is absent. The full backend integration server also lacks a compatible Linux Argon2 binding. These blocked actual rendered/browser and full API integration verification; isolated backend service, PDF, stock, notification, billing/ledger and migration-related tests that did not require the unavailable dependency were executed.

## Deployment

Apply on v519, using `git apply --check` before `git apply`. Deploy the existing backend and all frontend assets together. The owner, collector, farmer and administration asset queries, service worker cache marker and backend release are all 520. Preserve existing database and device data. The existing safe shell update and unsent-operation guards remain in place. Verify release/schema/shell readiness via `/api/version` and run the real browser acceptance checks before production rollout.
