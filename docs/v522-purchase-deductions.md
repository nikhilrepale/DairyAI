# v522 — purchase register and term deductions

Apply to the v521 release. There is no database schema migration and no reset of
the owner/collector local databases. The release, shell cache and asset query
versions are 522.

## Purchase workflow

- Four balanced purchase home cards: entry, history, dealer accounts, stock.
- Select date and dealer first. On the entry register both are preset and locked;
  the product, quantity, buy rate and sell rate form the repeating keyboard loop.
- Finish entries opens the editable list. Payment is optional on this same review.
  Finalize posts all stock rows and optional initial payment in a single database
  transaction with a retained idempotency key, then returns to the purchase hub.
- Older in-flight v514/v516 requests retain their original wire body and the
  historical phased payment workflow. Existing grouped drafts are not reassigned.
- Open a receipt from purchase history or the dealer account to change eligible
  rows, add an omitted stock line, or record/correct a payment. Actual payments
  are preserved on stock correction; reducing a total below payments leaves a
  supplier credit. Corrections to payments carry expected prior values, a request
  key and an audit trail. Stock changes after later inventory movements remain
  blocked when exact reversal cannot be established; never rewrite old sales.
  Legacy receipts without original inventory snapshots retain their existing
  correction safety restrictions.

## Billing and admin

- The owner-only Adjust deductions screen edits two open-term amounts: feed
  recovery and advance principal installment. Blank means normal policy; explicit
  zero postpones recovery. The authoritative settlement preview supplies the
  actual deduction, outstanding balance, anamat, interest and payable totals.
- Instructions use the existing audit journal, scoped to the dairy and unsettled
  segment start; save is revision-checked. The ordinary bill calculator reads them
  and existing finalization posts actual recovery; no loan contract is rewritten.
  Existing finalized snapshots and bank export layouts remain unchanged.
- Draft payment Excel displays all-term accounting totals, with bank-only
  columns opt-in on laptop, and arrow navigation; mobile remains compact.
- Invitation directory exposes pending billing approval and direct access to the
  setup. A platform admin can restore an inconsistent readiness flag only when
  the stored approval, matching published policy audit and purchase chart prove
  the previous approval. Missing approval must be published normally.

## Verification

- Frontend regression: 376 passed, 3 existing skips, 0 failures (Node/jsdom).
  Includes mobile keypad/laptop arrow entry, duplicate handling, exact retry,
  one-step purchase payment, deductions worksheet and draft Excel navigation.
- Backend regression: 33 passed across feed, inventory, recovery, deductions
  and Kapat service tests using isolated SQLite fixtures.
- Full authenticated HTTP suite could not run because the provided environment
  lacks Linux Argon2 bindings. Real Playwright mobile/laptop test was attempted,
  but the Chromium executable is missing in the sandbox. The visual flicker fix
  has not been certified on the real browser or Android keyboard.
- No production data or WhatsApp/SMS recipients were touched by tests.
