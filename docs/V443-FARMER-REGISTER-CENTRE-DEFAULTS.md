# DairyAI v443 — compact farmer register and import centre defaults

Incremental release on top of v442. No new database column, index or migration.

## Owner / manager farmer directory
- Same four-column register on mobile and desktop: farmer name (centre on a smaller second line), savings deduction (₹/L), signed rate difference (₹/L), advance interest (%/term).
- Filter by centre to hide repeated centre names. Roll remains searchable and saved; it is not shown in the directory. Clicking a row still opens the existing detail and edit workflow.
- Rates retain exact decimal precision. An explicit zero interest is 0%; a null per-term override is "Dairy rate". The configured legacy annual rate is not treated as a per-term rate.
- The compact endpoint adds two existing profile fields and a single grouped effective-difference query for the current page; no bank decryption, ledger totals or per-farmer calls. Existing owner/manager permissions, scope and pagination are unchanged. An older offline cache that lacks these fields shows unknown (—), not a fabricated zero.

## Platform admin validated Excel/CSV import
1. Open **Excel / CSV मधून शेतकरी आयात** and preview the file.
2. Select the destination in the top row for each source centre. Every farmer in that source group inherits the destination immediately; no individual selection is necessary.
3. Single-centre files with only roll/code and name columns are accepted. All rows belong to the unnamed source group until the admin explicitly chooses a destination.
4. Manually change individual names or centre exceptions only where necessary. Explicit row overrides survive changes to the source default; select the inherited option to undo an exception.
5. Validate, review conflicts, confirm and import. Existing duplicate checks, original roll preservation, tenant checks and transactional behaviour are unchanged. No auto-merge or renumbering, including when distinct source centres share roll numbers.

## Verification
Run the existing frontend regression suite and backend compact-register/import integration tests, then check the mobile layout with a physical Android device and run a trial import into a test dairy. The direct legacy CSV upload endpoint remains unchanged; use the validated Excel/CSV workflow above for this feature.
