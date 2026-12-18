# v431 — single-shift milk register and compact payments/people

This incremental patch starts from **v430 consolidated mobile workflows**.
No new Alembic revision, index, environment variable, secret or infrastructure
is required. Existing migrations (including v429) must already be applied.

## What's changed

- **Milk / Full term:** date-first register opens on the first day of the
  selected term; previous/next date controls and one Morning/Evening toggle.
  By-date shows all matching farmers for the selected shift, including empty
  rows; By-farmer shows all dates for one selected farmer/shift, with prev/next
  farmer and direct roll/name lookup (Enter). Duplicate rolls require choosing
  their centre. The normal row shows roll/name or date, litres, FAT and SNF;
  milk type/centre appears only when needed to distinguish entries. Enter
  moves across fields and then to the next row. Exact roll search in date mode
  jumps to that farmer without hiding the remaining rows. The range and
  optional centre/type filters are collapsed initially.
- Drafts remain in the existing per-account IndexedDB store while moving day,
  shift or farmer. Save covers **all eligible changed rows in the selected
  term**, not just the visible day/farmer/shift. Incomplete litres drafts stay
  local; missing quality can enter checking after explicit confirmation. New
  records join the existing v429 durable batched outbox. Server-confirmed
  rows can be reopened for correction, without creating a duplicate record.
  Existing records use version-checked corrections; a network connection is
  required to submit a correction, but its draft survives offline. Conflicts
  stay local until the user explicitly discards the stale draft; finalized
  periods stay locked. Correction requests return rows to Checking. A priced
  correction and subsequent checking preview/confirmation keep its recorded
  chart. The farmer is notified only when confirmed. Acknowledged outbox
  entries have a small Saved/edit action to fetch the current server record
  on demand, rather than guessing data from a receipt. A corrected previously
  sent row is temporarily excluded from payable milk until reconfirmed.
  Existing historical immediate-correction API clients retain their old
  behavior unless they send the new optional review flag.
- **Anamat:** held amount only; select a farmer or select all eligible visible
  farmers. No editable distribution amount. Save queues the full selected
  available amount into the selected bill, and does not record an actual
  payout until finalization. A saved legacy partial amount is retained until
  the owner explicitly saves a new selection. Full-balance mode validates
  the amount on the server, rejecting stale selections. Amounts include the
  current approved term milk contribution according to the same per-line
  rounding, profile effective dates and policy used by bill generation.
  If additional milk is approved after saving, revisit and save the selection
  before finalizing if the owner wants to include the increased balance.
  The separate historical cash-payout API is unchanged.
- **Rebate:** compact responsive columns for eligible litres, editable
  per-farmer rate and calculated credit; common rate propagates to all rows.
  Server calculates the actual credit at settlement, using existing
  eligibility since the last distribution. The displayed sum is a preview.
  No new rebate date range or second navigation for this feature.
- **Employees:** compact directory (code, name, role, monthly salary), one
  search and one add action. Tap/click/Enter to edit. Information and Bank
  account tabs share one save; bank details are validated and encrypted on
  the server in the same transaction. Existing bank details stay masked
  and need not be re-entered for non-bank edits. Collector invite/WhatsApp
  is accessible from the individual profile; ordinary workers do not get
  a login invitation because the application has no ordinary employee
  login role. Existing collector-onboarding behavior is preserved. Linked
  farmer bank fallback remains; the employee list now fetches those bank
  records in one tenant-filtered query.
- **Farmer profile:** remove financial transaction history from the editing
  screen, not from the underlying data. Information, bank and rate/deduction
  tabs remain, including anamat/advance balances and the farmer-specific
  rate rules. The profile API includes the editable WhatsApp and payout
  method fields so that opening an editor no longer requires a full customer
  transaction-history request.
- **Responsive and caching:** compact tables, alternating rows, bounded
  numeric fields and sticky save actions. Shift changes reuse the selected
  date/farmer's records (both shifts are loaded together, but only one is
  displayed). A small in-memory selection cache is scope/revision-aware;
  existing durable outbox and read-cache invalidation are preserved. No
  polling added. Anamat avoids N+1 full bill previews. No changes to backup,
  authentication, settlement formulas, reports, bank export format or
  deployment topology.

## Apply and deploy

From a clean v430 checkout, copy the downloaded patch to a path outside the
working tree or keep it untracked:

```bash
git status
git apply --check DairyAI_patch_431_register_workflows.patch
git apply DairyAI_patch_431_register_workflows.patch
git diff --stat
git add backend frontend tests docs
git commit -m "v431: streamline milk register, credits and employee profiles"
git push
```

Use the existing GitHub-to-Render deployment pipeline. Deploy both frontend
and backend. Verify that the installed PWA updates to **DairyAI v431**; do not
clear the application's storage when it still has unsynchronized records.
No one-off database migration is required for v431.

## Tests

Use synthetic fixture databases, never production. The focused regression
commands are:

```bash
cd backend
python -m pytest tests/test_v431_registers.py tests/test_v430_compact_workflows.py tests/test_v429_production.py tests/test_term_ledger_v329.py tests/test_v333_payroll_month_and_nav.py tests/test_v422_settlement_queries.py tests/test_bank_preview_v326.py -q
cd ..
npm install --no-save fake-indexeddb
node --test tests/owner_register_v431.test.cjs tests/owner_term_outbox_v430.test.cjs
# with Playwright and an actual Chromium executable:
CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v430_workflows_browser.py
# Full backend suite
cd backend
python -m pytest tests -q
```

Focused backend result 27 passed; focused Node result 4 passed. The browser
script has been extended to include one-shift date navigation, exact roll
lookup, draft retention across shifts, employee tabs, and credit totals.
The local Chromium launcher could not start because the executable was
absent: visual/browser acceptance is not claimed. Wider suite results and
comparison are recorded in the patch delivery message.

## Staging acceptance

1. At 320/360/390px, enter a day's morning milk from the notebook. Enter
   moves litres → FAT → SNF → next farmer. Switch to evening, enter a row,
   navigate to the next date/back, and check that all drafts remain.
2. By farmer, search roll number and press Enter. Previous/next farmer
   retains the shift and term. Try a duplicate roll from different centres.
3. Save the mixed-day/mixed-shift drafts with the internet disconnected.
   Reopen app, reconnect, verify each valid row appears in Checking just once.
   Edit an existing record inline; save while online, confirm in Checking
   and verify the farmer receives one new notification. Test version conflict
   from a second device and a finalized term; neither can silently overwrite.
4. Anamat: choose one farmer and then all, check the total, save, reopen and
   verify the actual bill credit after finalization in the staging dairy.
   Change the balance from another device before submitting; stale selection
   must be rejected. Rebate: set a common rate and override an individual,
   check totals and the settlement.
5. Open employee list; select an employee; switch Information / Bank account,
   enter a new account and confirmation, save once and reopen. A wrong
   confirmation must not save any part of the edit. Verify existing linked
   farmer bank export fallback and collector WhatsApp invitation.
6. Open a farmer profile: transaction-history block is absent, but bank,
   advance/anamat and deduction fields are retained. Verify on both phone
   and laptop. Do not erase app storage with unsynchronized drafts.
7. Re-test daily entry, checking, bill finalization, reports and bank exports
   on staging. No production deployment or actual bank transfer is performed
   by this patch.

Previously uncached selections need internet to load authoritative records
and lock information. Local drafts depend on IndexedDB/site data being
retained. The app does not bypass existing restrictions on finalized or
legacy-imported milk records. Bank validation confirms the application's
supported account/IFSC format; it does not prove a live account exists.
