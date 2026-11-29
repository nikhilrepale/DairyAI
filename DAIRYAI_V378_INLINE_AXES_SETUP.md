# DairyAI V378 — Add FAT/SNF coordinates inside the rate chart

Apply **after V377**, from the Git repository root:

```bash
git apply --check DairyAI_V378_From_V377_git.patch
git apply DairyAI_V378_From_V377_git.patch
git add .
git commit -m "DairyAI V378 inline FAT SNF rate axes"
git push
```

## Rate chart screen

- The separate FAT and SNF axis inputs/buttons above the table have been removed.
- The last **FAT column header**, at the right edge, now contains an editable
  proposed FAT coordinate and a **+** button.
- The last **SNF row**, along the bottom edge, contains an editable proposed
  SNF coordinate and a **+** button.
- Suggested values automatically advance by `0.1` without displaying floating
  point artifacts (`3.8000001` / `8.7999999`). Owners may replace them with
  any valid coordinate (up to four decimals).
- Limits match the application's existing milk entry input validation:
  **FAT > 0 and <= 15**, **SNF > 0 and <= 20**. Duplicate coordinates are rejected.
- A new column/row does **not** invent rates: new cells stay empty until the
  owner enters or explicitly copies valid rates. Save/Activate remains disabled
  if the chart still contains unfilled or invalid cells.
- Press **Enter** in either new axis field, or press its **+** button. Existing
  rate values are preserved. Existing chart versions are not modified until
  the owner explicitly saves/activates a new version.

The update changes the PWA release to `378` and refreshes the service worker
cache. Installed owners may need to reopen the application or use its built-in
update check after Render deploys the commit.

## Verification

The focused V378 UI tests cover inline placement, default suggestions, axis
limits, and Enter navigation. Node syntax and all new tests pass. One unrelated
legacy V323 scan-review assertion still fails on the original V375 baseline.
