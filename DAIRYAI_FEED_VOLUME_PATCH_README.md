# DairyAI collector feed sales + 10 L milk-volume warnings

This is an **incremental Git patch for the previous DairyAI collector 2-tab + farmer message + FCM release**, NOT a replacement for the whole project. It assumes that version and the previous migrations (including `f0a237fe4c11`) are already applied. Make a database backup before migrating.

## Apply (PowerShell in repository root)

```powershell
git apply --check DairyAI_feed_collector_volume_alerts_git.patch
git apply DairyAI_feed_collector_volume_alerts_git.patch
cd backend
python -m alembic -c alembic.ini upgrade head
```

Restart the API, publish the updated `frontend` directory, and reopen the installed PWA when the update prompt appears. If `git apply --check` fails, inspect `git status` and your installed versions; do not use `--reject` or `--force` on a production checkout.

## Collector app

- Retains the **two main tabs**, `दूध नोंद` and `आजच्या नोंदी`, plus a clearly visible **पशुखाद्य विक्री** action on the daily work header.
- Feed sale: search a farmer from the centre's locally downloaded directory, select product and quantity, see price and stock estimate, submit online. There is **no collector edit/void route or UI**. Acknowledgment means PostgreSQL committed the sale.
- Feed sale submissions use a stable idempotency key for retries so the same request cannot deduct stock or notify twice. If the response times out, retry **in the same open form**, not a new sale.
- Feed sales require internet so stock/price checks are atomic. Ordinary milk entries retain their existing local-first IndexedDB sync behavior.
- For milk quantity, the app loads one centre-scoped set of previous **three calendar days'** averages for the same **shift and milk type** (cow/buffalo) and caches them per dairy/date/shift. When the absolute change is **10.000 litres or more**, the litres field and today's-entry row turn red and show the reference average. This is advisory and never disables Save. If any of the three days is missing, there is no warning, rather than an unreliable estimate.

## Owner and farmer apps

- Owner's main workflow register and quality-test grid show red indicators for saved unusual quantities. Owner still decides whether to accept/correct entries.
- Feed sale **creation**, owner **correction**, **reassignment**, and **void** all write a farmer-scoped in-app notification and durable FCM outbox entry. In a reassignment, both the former and new farmer are notified without exposing the other farmer's private details in the detail API.
- Farmer opens the feed notification to see product, quantity, and charge; milk entry details also show the unusual-volume advisory. Notifications remain available in the farmer inbox even without FCM permission.
- Existing feed stock, balances, owner edit endpoints and the two main collector tabs are retained. New feed sales are rejected for dates in finalized billing periods.

## Firebase delivery

Writing a notification/outbox record does **not** itself push to Android. Configure the existing Firebase Web/VAPID/service-account environment and run the existing push worker:

```powershell
cd backend
python -m app.services.fcm_push --once
# or run the long-lived --loop worker using your hosting process manager
```

Use a public HTTPS origin in `DAIRYAI_PUBLIC_URL`, and obtain the farmer's browser notification permission. Without this configuration, the in-app messages still work, but **phone push will not**. Do not commit private Firebase service-account keys.

## Smoke tests

```powershell
python tests/feed_and_volume_smoke.py
python tests/auth_pin_api_smoke.py
node --test tests/*.test.cjs
```

The tests use temporary SQLite databases and simulated browser flows. Live PostgreSQL migration, real phone installs, Firebase delivery, and internet transitions must still be checked in staging before production.
