# DairyAI V369 — Automatic farmer notification setup (incremental Git patch)

Apply **after V368** from the repository root:

```bash
git apply --check DairyAI_V369_Farmer_Auto_Notifications_git.patch
git apply DairyAI_V369_Farmer_Auto_Notifications_git.patch
```

Review with `git status` and commit only the intended changes; avoid staging `.env` or Firebase private-key files.

V369 changes:

- The farmer's **सूचना सुरू करा** button is removed; push registration happens automatically once the browser has granted permission.
- First-time WhatsApp activation uses the existing **खाते सुरू करा** tap to request Android's *one mandatory system permission confirmation*. On a previously activated device, tapping the existing bell can request permission once.
- If permission was denied, the app continues to work and displays guidance for enabling notifications in Android/Chrome settings; **a website cannot force or silently grant notification permission**.
- Failed registration now reports the actual stage (HTTPS, unsupported browser, unavailable Firebase library/config, service-worker startup timeout, token, server POST).
- Registration is retried on a new app session and when permission is granted later. Concurrent requests are deduplicated.
- V369 bumps the service-worker cache, app script URL, and `/api/version` release so installed PWAs can receive the update. Existing collector entries are not discarded.
- A missing optional offline asset no longer breaks the entire service-worker installation and leaves registration waiting indefinitely.
- Farmer's **सूचना तपासणी** section remains collapsible for a test notification and PWA update check.

After deploying, use **farmer WhatsApp link → खाते सुरू करा → Allow (Android prompt)**. The phone should then register without a separate button. On an already activated phone, open the installed farmer app, tap the bell once if permission was not previously granted, and let registration run. Return to **owner → More → Settings → Farmer phone notifications**; Registered devices should increase from 0. Use the diagnostics test notification for a fresh push; old queued notifications are not proof of current delivery.

Keep `FIREBASE_WEB_CONFIG_JSON`, `FIREBASE_VAPID_PUBLIC_KEY`, `FIREBASE_SERVICE_ACCOUNT_JSON`, `DAIRYAI_FCM_INLINE_DISPATCH=1`, and `PUBLIC_APP_BASE_URL` configured on Render. The inline sender on free Render may sleep. This release configures **farmer** FCM devices; owner/collector device push registration is a separate feature.
