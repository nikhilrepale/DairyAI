# v446 — Farmer bills, messages, and economical owner printing

Incremental patch for v445. The existing farmer home screen and its navigation,
owner milk-entry screens, and settlement calculation/finalization remain unchanged.

- Bills opens the most recent finalized bill directly. The arrows and term
  selector navigate historical bills; the download action uses exactly the
  selected period. Both the detailed farmer PDF and app receipt use the finalized
  snapshot, the same ordered financial rows and the date/shift milk register.
- Normal dates in the changed views use DD-MM-YYYY; the receipt shows one period
  label and only the day on each group of rows (day/month across months).
  Missing shifts/values are shown as dashes, not zero; existing milk precision
  is preserved. Milk register outside the bill is otherwise unchanged; its
  duplicate print action is removed. The separate advance application remains.
- The owner can preview the detailed individual bill and download compact
  print-ready copies. All-farmer print/download packs two complete standard
  10/11-day slips on each portrait A4 sheet, with a cut line. Unusually long
  entries/deductions are permitted a full page or overflow pages, never clipped.
- Messages group by day, with routine confirmations collapsed and other
  messages, deductions and revisions visible. A correction compares the
  actual sent revision's before/after litres, FAT, SNF, rate and amount,
  including the signed monetary difference. When trustworthy historical data
  is missing, it is explicitly unavailable rather than inferred from the live
  row. The existing 10-day inbox, access controls and notification delivery
  rules are retained.
- Immutable finalized amounts remain authoritative. If an older snapshot's
  itemization doesn't reconcile to its recorded totals, the bill explicitly
  identifies the difference and does not silently alter the balance.

## Deploy and verify

Apply on v445 (git apply --check followed by git apply). No database schema
migration or additional dependency needed; deploy the normal backend/frontend
release and refresh the PWA to v446.

1. Confirm the home screen and its controls are unchanged.
2. Open Bills: latest finalized bill appears immediately. Select an older bill
   with the left arrow or selector. Confirm the download matches the on-screen
   farmer, dates, totals and daily entries in portrait. Check a payable and an
   amount owed, missing shifts, and a final 11-day term.
3. From owner bill management preview the individual bill and download the
   compact PDF. Print all bills: confirm the page is A4 portrait, two standard
   bills per page, and the final odd bill and unusually long bills are complete.
4. Confirm a milk correction, then correct it again; open Messages as the
   farmer. Check old and new values and signed earnings difference remain
   specific to the original correction. Expand routine milk messages and
   check the read indicator; check feed purchase and dairy notice.
5. Test the same on an actual Android device, including cached bills offline and
   reconnecting to sync. Historic audit values not recorded by past versions
   cannot be recovered by this patch.
