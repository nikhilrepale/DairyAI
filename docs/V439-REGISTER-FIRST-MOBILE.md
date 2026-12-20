# DairyAI v439 — register-first mobile workspace

Base: committed v438. No database migration, dependency, infrastructure or CI
configuration change is required. Existing authentication, tenant boundaries,
offline queue and server idempotency semantics remain unchanged.

## What changed

- Rate chart: cow/buffalo switch and active effective date above a compact,
  scrollable FAT × SNF spreadsheet. The real grid cells are still editable;
  sticky axes, paste, keyboard motion, zoom, add FAT/SNF, photo import,
  sample review, chart settings, reset and Excel copy remain available.
  Configuration and infrequent actions are collapsed by default. A compact
  save/activate bar preserves existing validation and expected-active-ID check.
  The confirmation includes the effective date; old priced records are not
  rewritten by this patch.
- Cattle feed: register rows share one column header and date groups, including
  across pagination. Search, term arrows and new sale are prominent; custom
  dates, sorting, voided rows, bulk sale and scan remain available. Recorded
  price and locked/voided details remain accessible on row tap; owners still
  use the existing correction workflow and confirmation. New-sale form uses
  existing farmer selection (roll/name/centre), product/date/quantity,
  calculated price/amount and existing Save / Save & Next actions. Final
  amounts remain server-calculated. Late filter responses cannot overwrite a
  different search.
- Hishob: single term label and previous/next arrows; finalized historical
  terms are available from the same selector instead of a second month
  picker. The compact farmer register is the default with the main columns,
  full-screen control and a menu for all columns/Excel copy. The same full
  preview supplies the totals and rows, so the server does not have to
  calculate a separate summary and then the same preview again.
  Finalized bank details, bank Excel, print all bills, fee consent, review
  blocking and offline/finalization restrictions remain. An older cached
  summary may still be displayed if the full register cannot be fetched, but
  finalization is disabled in that case.
- Full term: the actual focused input stays in the register, not in a second
  copy of the editing form. On narrow keyboard-resized screens the surrounding
  filter/navigation chrome is temporarily hidden. The date/shift and
  selected farmer/date context, original row, previous/next editable row and
  original save action remain available. The viewport observer adjusts the
  scrolling area when focus or the visual viewport changes; dismissing the
  keyboard or leaving the input restores normal navigation.
- Three equal mobile bottom navigation targets; no new tabs or routes.

## Apply and run checks

From DairyAI_V2 repository root:

    git status
    git apply --check DairyAI_patch_439_register_first_mobile.patch
    git apply DairyAI_patch_439_register_first_mobile.patch
    git diff --check
    node --test frontend/tests/test_v439_registers.cjs
    node --test frontend/tests/test_owner_v409_queue.cjs tests/sync_retry_v436.test.cjs
    python -m pytest tests/test_v437_release_gate.py -q

For the full existing JavaScript suite, use the v437 release-gate tooling or
your installed fake-indexeddb dependency. For browser checks install Python
Playwright + Chromium in your development environment and run:

    python frontend/tests/test_v430_workflows_browser.py

This test intercepts the API with synthetic data. It does not use a real
tenant. The reduced viewport check simulates keyboard height; real Android
PWA keyboard behavior must also be checked. The browser executable was
unavailable in the patch preparation environment, so the browser checks
could not be executed there.

## Manual smoke test before promoting

Use a disposable test dairy and do not delete local storage or clear data while
testing a PWA update; ensure all local entries are synchronized.

1. Start v439, verify displayed version, and open Management → rate chart.
   The grid should be immediately visible. Scroll both axes, check the sticky
   axes and change a rate. Dismiss keyboard; ensure the edited cell remains.
   Change configuration, test adding FAT/SNF and undo, try invalid and blank
   cells, then save/activate only a disposable chart. Verify matching and the
   old milk amount do not change unexpectedly. Test both milk types.
2. Open cattle feed → sales. Check compact date groups and dense list; scroll
   and navigate terms, filter by farmer, inspect a locked/voided row, and open
   correction on an editable row. On a test farmer, select product and
   quantity, verify displayed estimated total against the server record,
   Save & Next, repeat offline/online, and check exactly one sale per
   request. Check bulk and photo import remain accessible.
3. Hishob: navigate across month boundaries; verify totals and rows, negative
   amounts, search, all columns, Excel copy, full screen (both axes) and
   review blocking. Finalize only a test term with no review pending. Verify
   bank and cash details, PDF and bank Excel actions on test accounts.
4. Full term: load a long list (at least 20 farmers), tap a row far below
   the fold and enter litres/FAT/SNF. Verify that real farmer row and original
   input stay in view above the keyboard, use previous/next entry and Enter.
   Close keyboard and confirm filters/nav are restored. Change shift and
   farmer mode; return, reload and verify draft survives. Save and confirm
   no duplicates, and verify finalized cells are not editable. Repeat with
   Android system font enlarged and in desktop browser.
5. Quick milk entry/checking, PIN, farmer/collector and desktop: verify v438
   behavior has not regressed, including retry and owner visibility.
