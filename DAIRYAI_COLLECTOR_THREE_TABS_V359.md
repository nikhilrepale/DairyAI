# DairyAI Collector V359 — Three equal-level tabs + combined Today register

**Base version:** `complete(2).zip` **after** `DairyAI_collector_feed_fix_v358_git.patch` was applied. The patch intentionally does not modify owner/collector permissions or the inventory transaction logic.

## What's new

- The collector's top navigation has **three equal-level tabs**: `दूध नोंद`, `पशुखाद्य विक्री`, and `आजच्या नोंदी`. Removed the redundant feed action in the page header and the separate Back-to-milk button.
- `आजच्या नोंदी` groups activities **by farmer**, with a roll/name search and All / Milk / Feed filters. Expand a farmer to see each milk entry and every dated cattle-feed sale, its products, quantity, receipt ID, and rupee amount. Voided feed sales are explicitly labeled rather than silently erased.
- Milk entries show phone-only, review, server-submitted or owner-finalized states. A collector can open **editable milk entries** through `सुधारा` only until owner validation; cattle-feed sales remain **create-only**.
- Cattle-feed sales are *date-wide* rather than shift-specific; they appear on the chosen date in both morning and evening views and are marked `पूर्ण दिवस`. Milk entries remain shift-specific.
- After a feed sale the app displays a server-confirmed receipt and a shortcut to Today's Entries; the daily register refreshes. An unchanged duplicate request remains protected by the existing idempotency key.
- Original offline milk queue, numeric keypad, 10L abnormal-volume warning, centre permissions, and farmer push-notification pathway are preserved.
- The daily progress API now returns scoped feed sale receipts and milk created-at timestamps in the **existing** `GET /api/v3/collector/shift/progress` response; no extra client fetch per farmer.

**Offline distinction:** Milk records on the phone remain visible when offline. Feed sales require internet because stock validation and billing happen on the server. Previously fetched feed receipts can remain visible in memory until the app is closed; the app explicitly warns when feed history could not be obtained offline. A green check for a feed sale means the **server confirmed it**, not merely a local save.

## Apply from project root (PowerShell)

```powershell
git apply --check .\DairyAI_collector_three_tabs_unified_register_v359_git.patch
git apply .\DairyAI_collector_three_tabs_unified_register_v359_git.patch
```

If `git apply --check` fails, verify that `DairyAI_collector_feed_fix_v358_git.patch` has been applied. Do **not** force with `--reject` on production code until the conflict is reviewed.

**No database migration required** for this patch. Deploy both FastAPI code and the updated collector frontend; restart FastAPI, then reopen the installed PWA and accept the update. Shell cache version is `dairyai-shell-v359-unified-register`.

## Verification

1. Sign in as collector and confirm exactly three tabs across the top.
2. In **दूध नोंद**, enter a milk record for an assigned farmer. The save should acknowledge local storage immediately; **आजच्या नोंदी** should show pending or server-confirmed status, never claim server success prematurely.
3. In **पशुखाद्य विक्री**, select that farmer and complete an **online** sale. Verify a receipt and tap **आजच्या नोंदी पहा**.
4. In Today's Entries, expand the farmer. Confirm both the milk record and the feed purchase appear, with stock/ledger-backed feed amount and receipt ID. Check All / Milk / Feed filters.
5. Switch between morning and evening: the milk record should follow its shift; feed purchases should appear on both since they are daily transactions.
6. The farmer with a finalized milk entry must have no collector **सुधारा** button. Feed entries never have collector edit/cancel actions.
7. Turn off mobile data: queued milk is visible with its phone-only warning; feed sales cannot be created without server confirmation.
8. Sign in as a collector assigned to another centre and ensure they cannot see this centre's farmers' feed receipts.

## Tests run for this release

```powershell
node frontend/tests/test_collector_three_tabs.cjs
node frontend/tests/test_collector_feed_fix.cjs
cd backend
$env:PYTHONPATH = '.'
python -m pytest -q tests/test_collector_unified_activity.py tests/test_feed_collector_ui_regression.py tests/test_center_bank_keyboard_api.py tests/test_ecosystem_flow.py
```

At patch creation: 3 unified-register frontend test cases, 4 existing feed UI regression cases and 14 backend API tests passed using a temporary SQLite test database. Git patch application was checked against the v358 baseline. This is **not** a live-device or production PostgreSQL verification.
