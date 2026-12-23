# DairyAI v468 — Farmer profile bank and rate tabs

Incremental release from v467. No new Alembic migration, data backfill, API contract change, or change to advance/settlement services.

## Profile UX
- Create and edit use the same Information, Bank account, and Rates & deductions tabs.
- Bank picker filters the existing dairy-scoped cached branch directory locally. A selected branch supplies its IFSC. No per-keystroke network calls or third-party banking lookup.
- New bank/branch is an independent draft, with Back and Cancel. Cancelling never clears the committed branch, account or other farmer inputs. Selecting a different branch clears any typed account number and requires explicit account confirmation. The new branch is persisted only on successful farmer save.
- Existing bank account remains masked; account numbers are never fetched into the editor. Account holder defaults to the new farmer name, unless edited. Account type and transfer mode remain available under Other bank details; existing values are preserved. New accounts default to Savings/NEFT.
- Cash payout disables Bank account and never submits unfinished bank details.
- Rates & deductions retains milk category, savings/anamat rate, default term interest, ghasara and the date-effective difference rule on edit. Financial effective date remains accessible. Advance installments and outstanding balances are not shown on the profile; existing Advance workflow continues to own them.

## Regression coverage
- New front-end tests exercise the actual profile JS functions using a DOM-shaped fixture: tab structure, local branch filtering, cancel/restore, duplicate IFSC handling, confirmed account numbers (including leading zeros), cash and legacy accounts.
- New backend integration test exercises the existing create/edit farmer, advance and finalization routes: create two loans, finalize a term, reject an invalid bank update atomically, update the bank and default interest, verify prior loan/installment terms and finalized bill are unchanged, create a new loan, finalize next term, and retry idempotently.
- Whole JS suite: 286 passed / 289; identical three failures reproduced on untouched v467 (auth login UI, staff activation UI, old register inline-edit test).
- Targeted backend regression suite: 56 passed / 58; identical two failures reproduced on v467 (old correction fixture uses three decimal places, old advance fixture expects recovery without funded milk income). These were not changed in v468.
- Additional financial regression suite: 12/12 passed, including the new profile/settlement isolation test, financial rules, bank export/term queries, and actual Alembic upgrade plus pending operation replay from v458, v459 and v464.
- Chromium mobile browser test expanded to check draft cancellation and typed account preservation. It could not run here because the installed launcher has no Chromium executable. Real Android browser and Render production smoke test remain to be done.

## Deployment
Apply after v467. The regular existing deployment/migration process is unchanged. Do not clear PWA site data or local queues. Verify /api/version reports pwa_release 468 and schema_ready true; then verify a saved farmer's mask, branch selection/cancel, rate defaults and the Advance page on a phone. Existing installments and finalized settlements should remain as before.
