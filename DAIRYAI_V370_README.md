# DairyAI V370 — Farmer notification identity

Incremental Git patch for an existing **V369** DairyAI checkout.

## What changes

- FCM web pushes include **माझी डेअरी** in the heading and the DairyAI icon, badge, Marathi language, and a unique message tag.
- Foreground notifications use the installed PWA's service-worker registration instead of constructing a generic browser `Notification` object.
- Background and foreground notification taps navigate into the farmer app inbox; milk/feed notification taps can open their matching detailed entry.
- The farmer PWA gets a V370 cache and version bump so previously installed clients are offered an update.
- The Firebase project/service credentials and phone registration setup remain unchanged.

## Apply

From your DairyAI repository root, after applying V369:

```bash
git apply --check DairyAI_V370_Farmer_Branded_Notifications_git.patch
git apply DairyAI_V370_Farmer_Branded_Notifications_git.patch
```

Commit and push to deploy on Render. Verify `https://YOUR-RENDER-HOST/api/version` reports `"pwa_release": "370"`. On the farmer PWA, use **अ‍ॅप अपडेट तपासा** or reopen the installed application and accept the update prompt. Send a new milk or feed notification and test with the farmer app in the foreground and background.

## Important Android limitation

Web push is delivered by the browser engine. Android can still identify **Chrome** as the notification provider even when the installed PWA shows the DairyAI icon and name. This cannot be force-disabled through Firebase, a manifest, or a web notification payload. Install the application using Chrome's **Install app** option (not just a website shortcut) for the best OS integration. A fully native Android app/wrapper is needed if eliminating the browser attribution is a strict requirement.

Browser notification permission is still controlled by Android/the user; this patch does not bypass it.
