# DairyAI v521 — four-card purchase workspace

Incremental release **on top of v520**. The previous v518, v519 and v520
patches must already be present. No database migration, financial journal
rewrite, queue schema change, draft key change, or device-data reset is required.

## Changes

- Purchase & stock now has exactly four cards, arranged two across on phone and
  laptop: Purchase entries, Purchase history, Dealer accounts, Stock.
- The history amount is the current term's total from the existing purchase
  calendar. Dealer outstanding is the existing cumulative account total, with
  up to two positive outstanding balances displayed; stock uses the authoritative
  dashboard valuation and available quantities. Failed reads show unavailable
  rather than an invented zero.
- Purchase entries opens date and dealer setup first. Native mobile date and
  dealer selectors are retained. On laptop Up/Down changes the date or dealer
  and Enter moves to the next field or opens the register. New dealers can be
  created here. After setup, only product, quantity, buy rate and sell rate are
  in the register loop. An empty register can return to setup and change its
  context; an unfinished purchase is offered as Resume, with its original
  date and dealer, rather than silently discarding/reassigning rows.
- The existing server duplicate check is also queried before opening the
  register. Existing receipt, review, left-delete, correction, payment,
  recovery, allocation, and idempotency contracts remain unchanged.
- Stock uses product cards with stock quantity, buy and sell rates, and the
  server-calculated stock value. The cards open the existing stock movement and
  adjustment screen.
- Owner and collector semantic page routes use directional compositor
  transitions (190 ms), with forward arriving from the right and back from
  the left. The header, bottom navigation and docked keypad do not move.
  Data refresh, typing, date/shift changes and same-register saves do not
  trigger a new route animation. Reduced-motion devices skip it. The original
  guarded back-navigation and browser history logic remain the authority.

## Regression checks

- Full frontend Node test suite: 376 cases, 373 passed, 3 skipped, 0 failed.
  Includes mobile and laptop DOM fixtures for the old register and the new
  setup, left-side delete, corrections, separate payments, duplicate
  prevention, durable draft/retry payloads, billing UI, messaging, owner and
  collector entry, direction, focus preservation and reduced motion.
- Isolated backend service suite: 25 passed, covering feed inventory and
  dealer accounting, purchase batches, operational milk summary, quality,
  offline pricing, and PDF layout. An additional 11 release-contract and
  deduction-rule tests passed.
- The existing real-browser acceptance tests were updated for setup and
  responsive cards, and include directional motion and 320 px / 390 px /
  1280 px geometry assertions. The sandbox Chromium launcher could not start
  because its browser binary is absent. Full API integration tests requiring a
  Linux Argon2 binding could not be collected. Therefore real rendered
  mobile/laptop geometry, physical keyboard/IME and production API integration
  remain release acceptance checks; they were not represented as passed.

## Deployment

Apply on a clean v520 tree:

```sh
git apply --check DairyAI_v521_increment.patch
git apply DairyAI_v521_increment.patch
```

Deploy server and all static assets together. All role HTML asset queries,
backend version, update manager and service worker release are stamped 521.
Keep the existing database, offline stores, and safe PWA update guards.

Before broad rollout, run actual browser acceptance in an environment with
Chromium and the normal backend dependencies:

```sh
CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v520_premium_browser.py
CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v516_purchase_browser.py
```

Use fixture accounts, not production payments or farmer messages. Optionally
set DAIRYAI_SCREENSHOTS to save rendered views at each tested size.
