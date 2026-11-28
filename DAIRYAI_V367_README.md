# DairyAI V367 — combined update for the attached V365 project ZIP

This is **one cumulative patch against the `local-import.zip` uploaded on 28 November 2026**. It includes the V366 PIN/FCM/PWA updates because that ZIP still contained the `dairyai-shell-v365-*` service worker. Do **not** apply V366 first when using the ZIP supplied with this request.

## What changes

- Removes the owner Payments page's **"टर्म फी आणि विशेष समायोजन"** breakdown (milk difference, rebate, bonus, platform fee, and owner invoice summary). The underlying accounting, fee approvals, rebates and bill snapshot calculations are **not removed**.
- **Owner → Payments & Salary → Farmer 10-day payments:** after a term is finalized, **"⬇ सर्व शेतकऱ्यांची एकत्र PDF बिले"** downloads **one PDF with every finalized farmer bill that has activity**, whether or not the farmer has an installed app or bank account. Each farmer starts on a new A4 page. A single-farmer PDF remains available in bill details. Previous finalized terms have their own PDF button.
- **Farmer → Bills:** downloads a genuine server-generated PDF using the farmer's own authenticated account. **Advance request** downloads a genuine PDF and does **not** create or approve an advance. The old browser-popup/print-after-await approach was unreliable on mobile and has been removed from these actions.
- The owner mobile **More** sheet has three compact categories: **People (Farmers, Workers, Centres, Messages)**, **Business (Rate Charts, Advances, Reports, Assistant)** and **Settings (Settings, Check update)**. It opens on the relevant category.
- Includes the prior **PIN-only return login**, collector PIN change, PWA update controls, farmer Firebase dispatch support, owner broadcast push queue, and clickable farmer notification scope fix.
- Adds **Owner → Settings → Farmer phone notifications** diagnostics, plus **Farmer → Messages → Enable notifications → Test notification** (at most one test per 3 minutes).

## Applying the Git patch

In the local Git repository matching the uploaded ZIP, ensure your own uncommitted changes are backed up, then run:

```powershell
git status --short
git apply --check DairyAI_V367_Combined_FCM_Bills_Mobile_git.patch
git apply DairyAI_V367_Combined_FCM_Bills_Mobile_git.patch
git status --short
git add backend frontend DAIRYAI_V367_README.md
git commit -m "DairyAI V367: downloadable bills, Firebase diagnostics and mobile More"
git push
```

If the `git apply --check` step fails, **stop** and send its output: your GitHub branch may differ from the attached ZIP. Do not force a patch over unrelated edits or database migrations. Render should redeploy your configured branch automatically after GitHub receives the push.

On Render, confirm **`/api/version` returns `"pwa_release":"367"`**. Existing installed owner, collector and farmer PWAs should update their service workers. Use each app's **Check app update** action, close old app windows if necessary and sync offline milk entries first.

`reportlab>=4.2,<5` was added to `backend/requirements.txt`. Two bundled Noto Sans Devanagari fonts make the PDF render independently of installed system fonts. The generated PDF contains no farmer bank account numbers. **No new database migration is needed for the PDF routes.**

## Firebase: exact Render settings

Go to **Render → DairyAI FastAPI Web Service → Environment**. Values shown below are examples except where stated. Keep private keys **only** in Render's secret configuration, not Git.

| Name | Value |
| --- | --- |
| `DAIRYAI_ENV` | `production` |
| `PUBLIC_APP_BASE_URL` | **Your actual HTTPS Render origin**, for example `https://dairyai-oezd.onrender.com` (no trailing slash). Verify your service URL. |
| `DAIRYAI_FCM_INLINE_DISPATCH` | `1` for the **single-worker free Render demo**. |
| `FIREBASE_WEB_CONFIG_JSON` | Firebase Console → Project settings → Your apps → Web app config JSON; include `apiKey`, `appId`, `messagingSenderId`, `projectId`, optionally `authDomain`, etc. This is **not** the Admin SDK service account. |
| `FIREBASE_VAPID_PUBLIC_KEY` | Firebase Console → Cloud Messaging → Web Push certificates → **public key**. |
| `FIREBASE_SERVICE_ACCOUNT_JSON` | **Recommended on Render:** the complete Admin SDK private service-account JSON as a **secret environment variable**. |
| `FIREBASE_SERVICE_ACCOUNT_PATH` | **Alternative** to JSON: `/etc/secrets/firebase-service-account.json` only if that file is actually uploaded via Render **Secret Files** with that exact filename. **Do not paste JSON into a path field.** |

**Use one of the last two settings, not both.** Set `WEB_CONCURRENCY=1` / `UVICORN_WORKERS=1` if those variables are present. Ensure your backend's build command installs `backend/requirements.txt` (or `requirements.txt` when Root Directory is `backend`). Save the Render environment values and deploy again so the startup task can read them.

### Test notifications without guessing

1. Owner app: **Settings → Farmer phone notifications → Check Firebase status**. `Web configuration` and `Service credentials` should show ✓; **Dispatcher** should show **Running** when inline mode is enabled. The number of registered devices is displayed without exposing tokens.
2. Farmer: open the installed `/farmer/` app on an HTTPS site. Go to **Messages → Enable notifications**, and grant notification permission in the browser and Android/iOS device settings. Confirm the app says the phone is registered.
3. After registration, choose **Test notification**, send the app to the background, and wait. The message is queued in PostgreSQL before Firebase sends it; the in-app inbox is still authoritative.
4. If the test fails, check Render logs for `Inline FCM dispatcher started` or `Inline FCM disabled`. A **missing/invalid Admin SDK credential**, incorrectly formatted `FIREBASE_WEB_CONFIG_JSON`, wrong **VAPID** key, wrong Firebase project, disabled device permissions, or the free Render instance sleeping can each prevent push delivery.

This demo sends Firebase push to **registered farmer devices**. Dairy owner and milk collector devices are **not yet registered for FCM push**. Firebase is an external provider: working credentials and a real device test are still required.

### Important free hosting limit

Render's free web service can sleep after inactivity. The inline Firebase sender runs **only while FastAPI is awake**, so a push can be delayed until a later request wakes it; the notification remains in PostgreSQL. For reliable delivery, use an always-running paid background worker, `python -m app.services.fcm_push --loop --interval 5`, with `DAIRYAI_FCM_INLINE_DISPATCH=0` on FastAPI and shared DB/FCM secrets. Do not run multiple independent uncoordinated dispatchers.

## Print and operational checks

- A term must be **finalized** before it is available for download. Draft term figures are never printed as final bills.
- For a farmer with no app, the owner still gets a PDF in the **All Farmers** file; the app does not yet track a physical-bill selection list, as requested.
- For a farmer with no finalized bill in the selected date range, the farmer app displays a clear error instead of downloading a blank PDF.
- Owner PDF/advance form requests require authenticated user roles; farmer bill PDFs are restricted to the farmer's own linked customer account.
- Test on a phone after deploying because a local test cannot verify Safari/Chrome download-manager behavior or actual Firebase cloud delivery.
