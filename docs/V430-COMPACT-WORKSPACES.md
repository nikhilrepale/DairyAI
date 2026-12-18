# v430 — consolidated owner mobile workflows

Apply this single incremental patch to the v429 source (the predecessor is
v429 production optimization, not a separate v430/v431/v432 design branch).
No new database migration, infrastructure, environment variable or GitHub
secret is required. The v429 migration still must have been deployed in the
normal manner. No new physical indexes are created or removed by v430:
models.py declares indexes and an FK already installed by historical Alembic
revisions, so ORM metadata matches that schema. Keep the existing database,
bank encryption key, backups, auth and financial policies.

## Workflows

- Milk entry: roll, centre, name, date/session and measurements fit in one
  compact workflow. Scan and centre summary remain available, collapsed.
  Save locally, continue immediately; the existing v429 outbox confirms
  pending records only on server acknowledgement.
- Checking: compact alternating register rows, inline quantity/quality,
  visible-row bulk confirmation, per-row confirmation, and one source of
  pending count plus pagination. Dirty inline edits defer background refresh.
  Existing notification and valuation APIs remain authoritative.
- Full term: choose dates, then **By date** (all farmers for one selected
  date/shift; enter down the notebook) or **By farmer** (all dates for one
  person). Choose centre and milk type if needed. Drafts are identified by
  farmer ID, date, shift, milk type; both modes share them. The Save count
  covers eligible drafts in the currently visible selection. Missing FAT/SNF
  can be saved for checking after confirmation; entries without valid litres
  remain drafts. An atomic IndexedDB transaction moves each saved draft into
  the existing durable outbox. No new schema or network request per keystroke.
  Existing records open the audited, version-checked correction form; locked
  finalized periods stay read-only. Existing pending checks must still be
  confirmed before bills are finalized.
- Farmer directory: paginated compact view (roll, name, centre; desktop also
  phone). Tap/click or press Enter on a desktop row to edit. Search and filter
  by centre. The new compact response avoids fetching balances, cow IDs,
  bank details or rate history for every list row. The full legacy register
  contract remains the default.
- Add/edit farmer: three local sections — Information, Bank account, Rates
  & deductions — retain form values across tab switches. One profile save;
  existing bank data stays masked and unchanged unless replacement details are
  entered. Bank payout requires account and IFSC for new bank profiles; cash
  payout does not require a bank account. Account validation checks the
  existing supported format, not whether a bank account actually exists.
  Existing anamat, interest, effective-date, difference and advance
  information remains available. The effective-dated difference rule is
  still intentionally saved separately. Invitation sending is explicit after
  creating a farmer or from the open profile.

## Deployment

From your clean v429 checkout:
```bash
git apply --check DairyAI_patch_430_consolidated_mobile_workflows.patch
git apply DairyAI_patch_430_consolidated_mobile_workflows.patch
git diff --stat
git add -A
git commit -m "v430: consolidate compact owner workflows"
git push
```
Deploy through the same Render/GitHub pipeline; the existing migration
startup procedure is unchanged. Confirm the owner header shows DairyAI v430
and use the installed application's update check if it still shows v429.
Do not clear browser data while there are local pending entries.

## Tests

The initial v429 backend run (258 tests) had 210 passed, 48 failed; the same
48 tests failed on v428 before production optimization. Failure categories
include outdated mobile SMS OTP expectations (the intentional invitation/PIN
flow returns 410), old collector and owner onboarding route/credential
contracts, demo seed fixture expectations, Gemini mocks, feed notification
table expectations and an outdated migration head/metadata test. This is
not evidence that all 48 failures were harmless: remaining old auth, collector,
demo data, and integration failures need separate validation under current
contracts before production sign-off.

Changes verified:
- Migration head regression now reads the actual Alembic revision graph.
  Upgrade twice and Alembic check pass on a synthetic SQLite DB.
- Marathi transliteration normalizes the Latin name before forwarding to Azure;
  the existing mocked Azure test passed (no external credential required).
- The legacy register N+1 test compares 1 vs 100 rows (constant SELECT count),
  instead of an obsolete fixed cap; the new compact register test verifies
  fewer queries and constant query counts.
- Feed assertions now test actual farmer-scoped V3Notification/outbox rows,
  counts, messages and existing accounting/stock assertions rather than old
  broadcast tables. A staff test checks that same-phone farmer/collector
  accounts remain independent; an explicit attempt to bind a farmer login as
  collector and a duplicate payroll link are rejected.
- Full backend rerun: 216 passed, 46 failed (262 tests); all 46 failure names
  were present in the v429 baseline. The run began before the final six legacy
  test updates; those six passed in subsequent targeted runs. Forty original
  failures remain unaddressed; a new complete suite run was not executed
  after the last test-only changes.
- Focused backend run: 14 passed (compact, v429 production features,
  migration, old/full farmer register).
- Corrected feed/term/staff regression run: 17 passed.
- Full JavaScript suite: v429 77 passed/32 failed; v430 79 passed/32 failed
  (111 tests, two new durable-draft tests; no new failures).
- Browser integration test supplied, but Chromium launcher could not run in
  the test environment because the actual executable was absent. Responsive
  visual behavior must be checked in staging. No live production data tested.

Run against a disposable test DB (the included tests use local fixtures):
```bash
cd backend
python -m pytest tests/test_v430_compact_workflows.py tests/test_v429_production.py tests/test_alembic_schema.py tests/test_farmer_master_register_v37.py tests/test_feed_reassign_void_v331.py tests/test_term_ledger_v329.py tests/test_v334_grouped_people_payments.py -q
cd ..
npm install --no-save fake-indexeddb
node --test tests/owner_term_outbox_v430.test.cjs frontend/tests/test_farmer_form_v375.cjs frontend/tests/test_invite_resend_v361.cjs
# after installing playwright and a Chromium executable:
CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v430_workflows_browser.py
```

## Staging acceptance checklist

1. Mobile 320, 360 and 390 px; daily roll visible immediately, date/shift and
   save usable with keyboard open. At laptop width verify the same workflow
   and keyboard navigation.
2. Enter two rows in date view, switch to farmer view and back, reload:
   draft values and identity must stay. Go offline, save, reconnect, check
   the acknowledgement and then validate exactly two pending server entries.
3. Try an existing record, a locked term and a conflicting record from
   another device. No silent overwrite; review the preserved local draft.
4. Confirm one checking row, refresh, confirm all other eligible visible
   rows once, and verify farmer inbox notifications and count.
5. Add a farmer using bank payout; enter name/centre, matching account+IFSC,
   anamat and interest, switch sections repeatedly, save once, and reopen.
   Verify the existing bank export with test records. Repeat with cash payout.
6. Edit an existing farmer without re-entering account number: verify masked
   bank and rate information remains. Test WhatsApp invite from detail.
7. Re-test reports, advances and billing on staging. Backup workflows were
   not changed.

## Limitations

A previously unseen term/date must first be loaded online to know existing
entries and finalized periods; cached terms can be opened offline. Entries
already saved locally survive reload and cannot be discarded by read-cache
eviction. They still depend on browser site data being retained. Conflicts
are kept in the outbox or as local drafts for manual review rather than
overwriting server records. Rate difference rules remain independent,
effective-dated transactions. The browser UI test and actual bank/PWA
integration are still required on staging. No real deployment capacity or
live PostgreSQL migration rehearsal is claimed here.
