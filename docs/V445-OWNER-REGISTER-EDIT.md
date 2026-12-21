# v445 — Direct date-wise owner entry correction

Incremental patch for v444.

- Remove the repeating dairy name and branding from the owner page header. Page title, language and logout remain. Dairy identity still appears in settings, the desktop sidebar and bills.
- Date-wise register initially displays every farmer for the selected day and shift. Search immediately filters by name/roll; Marathi digits and multi-word names are accepted. Exact roll numbers rank first. Enter jumps to the unique editable record, restoring the full list for previous/next navigation. Ambiguous rolls, incomplete roll numbers and genuine dual-type records are not automatically selected; choose the corresponding row or centre.
- Keep a single Centre selector. Cow/buffalo is inferred from stored/queued/draft entries, or a farmer's default milk category for new entries. If both genuine records exist they remain distinct and labeled. No phantom alternate-type row is introduced just because a farmer's default category changed.
- Date input and previous/next controls can directly browse earlier dates, including crossing term boundaries. The owner must load the selected term's lock information before editing. Finalized periods remain read-only exactly as before.
- On mobile, focusing a milk field immediately puts that same row into keyboard-safe editing, before keyboard viewport resize. Visual viewport changes also handle taller keyboards; the full register returns after the keyboard closes or the Register action. Search keeps results visible while typing. Existing values are prefilled without rounding, and a single before-values line appears when a draft is changed.
- Selection changes remove stale editable rows before asynchronous fetching. Background refreshes never replace a focused term input. The existing version-checked correction endpoint, review workflow, offline draft handling and locked-period checks are unchanged.

## Acceptance checks
1. Check header on milk collection, checking and full term; the dairy name should not appear above the page title.
2. Select yesterday in date view, then a date from an earlier term. Verify all farmers load, even those without an entry. If the old term is finalized, verify the values remain visible and cannot be modified.
3. Type a Marathi or English farmer name or roll in search. Confirm rows update live. Try the same roll in two centres; use the centre dropdown or select the intended row. Clear the search to see all farmers.
4. Tap an existing editable record. Verify saved litres/FAT/SNF remain populated and all inputs are above the keyboard. Change one value, verify the original values line, use the next/previous row buttons, then return to the register.
5. Save a correction, confirm it enters the existing checking workflow, and verify there is no extra entry for the same farmer/date/shift/type. Reload and verify values, including after a connection interruption.
6. Confirm farmer-wise editing, current term shift selection and offline pending/error states still work.

No new API, schema migration, billing logic or deployment changes. Device keyboard rendering must be verified on the actual Android phone.
