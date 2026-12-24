# DairyAI v483 incremental update (from v482)

## Highlights
- Owner farmer profile: full-width, mutually exclusive regular-bill or Diwali Bakshis checkboxes in दर व कपात; both unchecked means no preference. Preferences can be saved before the dairy-wide premium rate is configured. Save the profile before opening the existing Bakshis settings to configure the rate.
- Dairy-wide premium remains configurable; no rate is invented. Explicit choices and configured rates take effect from their applicable dates. Already-priced milk and finalized bills keep their frozen values; a changed preference starts after the latest priced/finalized date.
- Bill detail and farmer receipt show how Bakshis affects the recorded milk rate, including unset-rate and mixed-rate periods. PDF/print/share notes explain the same pricing without changing the existing totals or print format.
- Example: a base chart of ₹42/litre and a ₹1.50/litre premium yields ₹43.50/litre for regular-bill Bakshis and ₹42/litre for Diwali choice. A gross chart of ₹43.50/litre with that premium produces the same result. Anamat remains an independent deduction; separate Diwali distribution continues through the existing register.
- Owner home: purchase and sales quantity, approved amounts, average FAT/SNF, approval-dependent milk margin (other expenses excluded), review counts, and existing feed/advance cards. Business report remains under Reports, with no duplicate home shortcut.
- Milk-entry numeric fields opt out of browser autocomplete and correction while retaining the decimal keyboard; actual native keyboard behavior varies by Android/browser.
- Existing v482 collector submissions, purchase/sale review and register navigation are preserved.

## Update from v482
Back up the existing database and commit or stash local changes first.
From the project root, check and apply the incremental patch:
```sh
git apply --check --ignore-space-change DairyAI_v483_increment.patch
git apply --ignore-space-change DairyAI_v483_increment.patch
cd backend
python -m alembic upgrade head
```
Run your normal build/deploy/update process, including the frontend static assets. PWA assets carry the v483 version.
Migration `a48300000001` adds a nullable frozen Bakshis premium to legacy V2 milk rows. Existing rows are not backfilled or repriced. A historical bill that lacks the actual premium will not show a guessed formula.

## Regression checks
- `node --test frontend/tests/*.cjs` from project root.
- `python -m pytest -q tests/test_v483_ui_bakshis.py` from backend, using an isolated test database.
- `python frontend/tests/test_v482_review_browser.py` from project root with Playwright and Chromium installed.
