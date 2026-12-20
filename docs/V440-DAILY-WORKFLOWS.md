# DairyAI v440 — daily owner workflows
Incremental patch for an already applied v439. Backend, owner PWA and public referral page belong in the same deployment. No schema changes, migration, package installation or CI configuration changes.

## Changes
- Feed stock: action buttons, compact total inventory value, meaningful low-stock warnings only and a four-column register. Product codes remain in storage but aren't presented in the daily register.
- Feed sales: date headings once per date, also across pagination; name only in the farmer cell, no unnecessary trailing quantity zeros. Roll/name filtering and stable sale/customer IDs are unchanged. Tapping a row still accesses recorded price, corrections and void rules. Date/filter and bulk/scan remain available.
- Employee and collector registration: no job-title or manual employee-code fields. Existing employee codes and custom roles survive ordinary edits. Owner-created collection centres require only names. Server allocates the next numeric employee code or CC-prefixed centre code under a tenant row lock, keeps inactive codes in the sequence and retains database uniqueness. Legacy explicit-code calls remain supported.
- Bank: /api/v3/banks/directory returns only bank name, branch name and IFSC, restricted to the current dairy. The existing bounded, user/device-scoped IndexedDB read cache stores a directory snapshot with a five-minute online freshness window and invalidation after relevant saves. No beneficiary/account numbers included. Matching requires both full bank/branch names (case, whitespace and common Bank/Ltd suffix variations accepted) and a unique IFSC in a complete directory. Unrecognized or ambiguous entries require manual IFSC; no third-party lookup or speculative IFSC. First successful bank save adds reusable routing data. Cache clears at owner logout following existing policy. Ordinary owner name fields suppress app suggestion popups and request browser autocomplete off; Marathi phonetic entry remains for names. Native keyboard suggestions are controlled by Android. Bank fields preserve literal text (use a Marathi keyboard if desired). Always verify IFSC before saving.
- Anamat and rebate remove repeated heading/legacy migration text. The selected full Anamat balance and confirmation amount retain the previous financial rule. No calculation changes.
- Public referral landing and calculator omit DairyAI pricing, display estimated avoided operating costs rather than net savings. Real referral discount, billing and accounting rules are unchanged.

## Deployment
From the v439 working tree, run git apply --check, git apply, commit and push as usual. Deploy the combined backend and frontend. Confirm v440 version marker and refresh the installed PWA; do not clear storage with unsent entries.

## Regression and manual device checks
- Node: set NODE_PATH to the installed fake-indexeddb dependency and run node --test frontend/tests/*.cjs frontend/tests/*.test.js tests/*.test.cjs.
- Backend: PYTHONPATH=backend python -m pytest backend/tests/test_v440_master_directory.py backend/tests/test_v431_registers.py backend/tests/test_v433_recovery_centres.py backend/tests/test_v334_grouped_people_payments.py backend/tests/test_center_roll_bank_marathi_v372.py backend/tests/test_v426_referrals.py tests/test_v437_release_gate.py.
- Real phone: open Stock and see register immediately; verify stock, buy/sell rates and valuation. Check sale date grouping and filtering by roll as well as name. Edit/void only disposable test sales.
- Create two workers, one collector and two centres, and verify generated distinct codes; edit names/salaries without changing codes. Verify collector invite, centre assignment and existing bank verification.
- In test data, save a genuine verified bank+branch+IFSC once; open another account form, enter same bank and branch, leave the field, and inspect filled IFSC with blank account numbers. Try unknown branch, manually edited IFSC, and two same-name branches with distinct IFSCs. Confirm no guessed routing. Reload the app and recheck cached directory. Use a second dairy to confirm isolation.
- Check Anamat selection and total before confirming; ensure correct bill credit. Visit both tabs of the public referral link and verify no DairyAI fees are shown and owner reward still works.

Automated SQLite API and Node tests do not establish PostgreSQL concurrency performance or actual Android visual layout. Browser smoke coverage was extended but could not run where Chromium's executable is unavailable.
