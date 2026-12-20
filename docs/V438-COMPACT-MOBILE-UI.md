# DairyAI v438 — compact mobile owner interface

Apply to the committed v437 code. No schema migration, dependency changes,
CI setup or production capacity/configuration changes are required.

## What changed

- Returning-owner login starts near the top; only the masked PIN input is
  required. Four digits and supported existing six-digit PINs still work.
  Account switching and recovery remain accessible.
- Milk entry has a single identity row (roll, centre, resolved farmer), a date
  and shift row, and litres/FAT/SNF side by side. Enter advances through the
  numeric inputs. A scoped, session-only recent register reflects the durable
  local save, the actual server acknowledgement, or a review/unknown outcome.
  It is not a replacement for the durable outbox, checking or full-term data.
- Checking is a real compact table, with one set of labels and compact send
  controls. Shared date, centre and shift are displayed once only if every
  loaded row shares them; mixed context remains visible per row. Tap the farmer
  to see the complete current values, including rate. Vague-volume warnings,
  the single-row validation, and the existing filtered bulk confirmation remain.
- Full term retains its editable cells, date and farmer modes, both shifts,
  locks, draft/outbox behavior and filters, with smaller navigation controls.
- Farmer/centre/collector screens retain all inputs, validation and bank
  conditionality. Compact directory actions and optional sections reduce space.
- Advances show farmer, date and outstanding on mobile; tap the farmer for
  principal, installment and interest. No advances logic is changed.
- Hishob has compact period selection and three financial totals. The farmer
  register is loaded on demand on mobile, avoiding extra reads on ordinary
  summary visits. Main columns are the default on mobile; switch to all
  columns or full screen. Copy to Excel still copies the full register.
  Bank preview similarly switches between the main masked columns and the
  complete 19-column layout. Download/export, permissions, bill finalization,
  bank readiness and duplicate payment warnings are unchanged.

## Before deploying

From the repository root, run the tests from your normal development environment:

    node --test frontend/tests/test_v438_mobile.cjs
    node --test frontend/tests/test_owner_v409_queue.cjs tests/sync_retry_v436.test.cjs

For browser testing (optional, requires Python Playwright and a Chromium browser):

    python -m pip install playwright
    python -m playwright install chromium
    python frontend/tests/test_v430_workflows_browser.py

The browser test uses a synthetic API fixture, not a real dairy or a production
database. It includes 320/360/390px and desktop width checks, the reduced
keyboard-height layout, dense checking rows, mixed-shift context, persistent
full-term drafts and other existing workflows.

## Manual Android PWA smoke test (test dairy only)

1. Open the deployed v438 app, wait for the PWA update and check its release
   marker. Do not clear app storage: pending local entries must survive updates.
2. Open the remembered PIN screen. Tap the masked field; ensure PIN and login
   button remain visible with the actual Android keyboard. Check that changing
   account and forgot-PIN actions still work. Check Marathi and English.
3. Milk entry: type a known roll, use Next through litres, FAT, SNF, and save.
   Repeat for 5–10 farmers. Verify each displayed name and selected centre,
   date and shift. The recent list must not claim server acknowledgement before
   it occurs. In airplane mode ensure local save succeeds, reconnect and
   confirm queued entries sync without duplicates.
4. Checking: test a list of at least 10 farmers, including names with different
   lengths and entries from multiple dates/shifts/centres. Ensure headings appear
   once, mixed context remains visible and tapping the farmer reveals rate
   and full values. Edit a value, verify the new amount, send one entry, then
   filter and confirm the complete visible unchanged entries.
5. Full term: test date and farmer mode, both shifts, blank and existing rows,
   drafts, save, and a finalized read-only row.
6. Add a farmer, centre and collector using the normal validation controls.
   Check cash/bank selection and optional farmer information. Search the
   directory. Add a test advance and inspect principal, interest and outstanding.
7. Hishob: navigate periods; verify credits/deductions/net, review blocking
   warnings, and the finalized term controls. Open farmer register, switch
   main/all columns, use full-screen and scroll both axes. Verify Excel
   values against the existing report, and check masked bank preview, payment
   date, duplicate-payment warning and existing download guards.
8. Repeat the main workflows on desktop. Do not finalize or generate
   payment files for real accounts during UI testing.
