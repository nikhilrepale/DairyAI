# V441 — quick milk entry and platform-admin workbook migration

This patch is relative to the supplied latest ZIP, which had some of the withdrawn
farmer-bill V441 changes. It reverses those changes and retains V440's original
farmer bill/PDF/message design. Do **not** apply the withdrawn bill patch afterward.
No database schema migration is introduced. The two new workbook reader
dependencies are pinned in backend/requirements.txt. Use the existing release and
database backup process; deploy backend and static frontend together.

## Mobile smoke test (real Android)
1. Open दूध नोंदी, choose a centre and shift; put the roll and tap Next.
2. The visible farmer and litres field must be above the keyboard. Enter litres and Next.
3. Type 3 then 5 in FAT; check 3.5 and automatic move to SNF. Type 8 then 5.
   Additional digits must not be accepted. Tap Done or Save. Backspace/selection
   should permit editing. For exceptional two-digit readings, paste the full value
   or edit its integer part before the decimal.
4. Verify live chart-based rate and estimated amount; no invented estimate when
   offline or no matching chart. The previous 3-day litres average is shown only
   if all three preceding dates have one reading of the same shift and milk type.
5. Verify the original durable local save/queue and server receipt, then that focus
   returns to a cleared roll field. If save fails, input must remain for retry.
6. Checking and full term: one compact amount/rate cell. Pending rates are
   indicative, not a settlement. Confirming and correcting entries uses existing
   backend workflows. Existing nonzero precision is preserved; trailing zeros
   are hidden rather than rounding historic measurements.

## Admin-only import
1. Back up the target dairy and validate the workbook on a test dairy first.
2. Sign into platform administration, select the target dairy, open farmer setup
   and expand Excel migration. Select the workbook (XLS, XLSX or UTF-8 CSV,
   max 2 MB / 1000 data rows; first sheet only).
3. Select the correct milk category. If categories differ, split the source into
   separate validated files. Import does not assign deductions or opening balances.
4. Preview. Map each legacy source centre code to an existing collection centre
   or enter the name of a new centre. New centre codes use the V440 generator;
   source roll numbers are retained per centre. Resolve all name/roll conflicts.
5. Names with the Shivaji font are converted locally; review spelling of every
   name and explicitly correct unrecognised glyphs (the preview highlights them).
   Skip an unnamed row only when it has no identifying information and you
   verify it is not a farmer. Missing/invalid/shared primary phone numbers are
   omitted, so no invented login identities or invitations are created.
6. Bank import is opt-in after verifying actual beneficiary names, accounts and
   IFSCs; Aadhaar/PAN is opt-in only with appropriate consent. Existing encryption
   configuration is used. Review invalid/incomplete fields and correct separately.
   Bank account data, PAN and Aadhaar are not included in the preview or audit.
7. Run Preview again, verify counts and mapping, tick review confirmation, then
   Import. This is one transaction; no partial insert if a conflict occurs.
8. Check count and roll mapping in each centre. Upload the exact same file again
   to verify it reports already imported. A re-export with the same active
   centre+roll+name also skips existing records. A conflicting roll with a
   different name or duplicate roll inside the input blocks the commit.
9. Existing manual/CSV registration, auto roll, centre and employee numbering
   are unchanged. No payment, notification or onboarding link is sent by import.

For the provided legacy workbook, local read-only inspection found 321 data lines,
320 named records, four source centres, no repeated centre/roll among named records,
one unnamed line, and three names flagged for glyph review. Actual insert count
depends on existing database records and resolved mappings. No real records were
inserted during verification.
