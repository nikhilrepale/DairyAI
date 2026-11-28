# DairyAI V364 — Dairy owner mobile layout and navigation

This is a frontend-only PWA improvement for the **dairy owner app**.
No Python dependencies, PostgreSQL changes or new Render environment variables
are needed. The collector and farmer workspaces are unchanged.

## Owner experience on a phone

- The fixed bottom navigation keeps **Home, Milk, Feed, Bills, More** visible.
- **More** is also available beside the language and logout controls at the
  top. It opens a large, accessible bottom sheet with **People & Centres,
  Messages, Rate Charts, Advances, Reports, Settings, Assistant**.
- Farmers, workers and collection centres remain together inside the existing
  People & Centres workspace tabs. Monthly salary and annual rebate remain
  under Bills, rather than adding more main navigation buttons.
- Small screens get compact page titles, mobile-friendly cards and actions,
  better wrapping of titles and buttons, and horizontally scrollable tables.
  Dense milk/rate-chart grids remain editable and can be scrolled sideways.
- Sticky save buttons on farmer and rate-chart editors move above the bottom
  navigation, avoiding blocked controls.
- The service-worker cache version is refreshed to deliver the new layout
  assets on installed PWAs through the existing update mechanism.

## Which patch should I apply?

| Already on | File to apply |
| --- | --- |
| **V363** (PIN-only return login installed) | `DairyAI_Owner_Mobile_Responsive_v364_git.patch` |
| **V362** (three role apps, no V363 yet) | `DairyAI_PIN_and_Owner_Mobile_v364_from_v362_git.patch` |

Choose **one**, not both. Check before applying from the repository root:

```bash
git apply --check PATCH_FILENAME.patch
git apply PATCH_FILENAME.patch
git add .
git commit -m "Improve DairyAI owner mobile navigation"
git push
```

Render auto-deploys after the push if enabled. Once it is live, open `/owner/`
in a phone browser, install/update the owner PWA, and check these widths:

1. **320–360 px:** top title, Home/Milk/Feed/Bills/More bar, and all menu options.
2. **375–430 px:** three tabs in Milk and three tabs in People & Centres.
3. **Tables and editors:** scroll large tables sideways; scroll to the bottom of
   a rate chart and confirm the Save controls are above the bottom bar.
4. **Navigation:** open More, visit Rates/Reports/Settings, and return to Home.

The owner desktop sidebar continues to work as before. Clearing the PWA's
cache should not be needed when the new service worker activates.
