# DairyAI V380 — cattle feed catalog simplification & automatic date filters

Base version: **V379**. Apply this patch only after V379.

## UI changes

- New feed product: enter **name and unit only**. The backend generates its internal unique code; purchase/selling prices default to zero until stock arrives.
- After creating a product, the stock-arrival editor opens automatically with the new product already selected. Set the quantity and **purchase & selling rates** there. Both prices are required in this UI when recording stock.
- Existing products can still be chosen in the stock-arrival sheet, which prefills their most recent rates. You can edit the rates before saving. The backend continues to own all stock calculations.
- Date ranges in **Home / Billing / Reports**, **Full-term milk register**, **Feed sales**, and **Rebates** refresh automatically after a complete, valid date selection. No separate Show/Apply click.
- Invalid start/end dates are highlighted with an inline Marathi/English explanation and **do not trigger a network request**. The full-term register remains bounded to 35 days.
- Changing Feed sales sort order or the voided-entries checkbox refreshes automatically too.

## Installation

From the repo root:

```powershell
git apply --check DairyAI_V380_From_V379_git.patch
git apply DairyAI_V380_From_V379_git.patch
# review changes
git diff --stat
git add .
git commit -m "DairyAI V380: simplify feed and date filters"
git push
```

Deploy backend and frontend together. No new PostgreSQL migration is required.

Check `GET /api/version` returns `pwa_release: "380"`. Update your installed PWA safely; do **not** clear offline milk collector entries.

## Verification

1. Owner > Feed > Stock > New product: only name and unit should appear.
2. Click Next: the incoming stock form should open for that product. Enter quantity, purchase and selling prices. Save; verify stock and price cards updated.
3. In Billing change From/To to a valid date range: data should refresh without a Show button.
4. Set From later than To: show red warning and keep prior results; no API request.
5. In Full term select dates covering >35 days: show warning without fetching.
6. Confirm Feed sales and Rebate date changes refresh automatically.

## Test scope

- New V380 frontend regression tests: `node --test frontend/tests/test_feed_autodates_v380.cjs`
- New backend regression test: `PYTHONPATH=backend pytest -q backend/tests/test_feed_product_v380.py`
- Full frontend suite: **85/86**. The failing legacy `test_scan_review_v323.cjs` was already failing in the supplied V379 baseline.
- A separate legacy feed-notification suite has unrelated existing failures; it is not covered by this release.
- No live Render/PostgreSQL integration test was performed.
