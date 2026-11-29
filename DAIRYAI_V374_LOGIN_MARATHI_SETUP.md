# DairyAI V374 — PIN-only re-login and Marathi configuration diagnostics

Use **one** of the two available Git patches: the incremental V374 patch for a
repository already on **V373**, or the combined V372-to-V374 patch for a
repository still on **V372**. Do not apply both or reapply old patches.

## Changes

- Existing valid owner sessions now establish/refresh the signed account cookie
  when `/api/auth/me` runs, even if the owner did not manually log in after V373.
- The returning owner can recover the account from the signed cookie even if
  `localStorage` is unavailable. The owner page also tolerates blocked browser
  storage at startup and during logout. **Every new session still requires the PIN**.
- The normal three-field form remains available only for the first visit to a
  browser, a different account/dairy, or where identity cannot be recovered.
- An authenticated `/api/v3/transliteration/status` endpoint reports whether
  `AZURE_TRANSLATOR_KEY` exists on the Render server (never the key itself).
- When Azure is missing, the Marathi editor uses its offline typing support and
  stops repeatedly making failed online requests. When Azure is configured, the
  editor continues using the authenticated, server-side Azure translation API.
- The PWA release is bumped to **374** to make updates visible to installed apps.

## Required Render configuration for ONLINE Marathi suggestions

The error **"Online Marathi suggestions are not configured"** means the
`AZURE_TRANSLATOR_KEY` environment variable is missing from the running FastAPI
process. This patch cannot create a Microsoft Azure subscription or secret.

1. Create an **Azure AI Translator** resource (not a Gemini or Firebase project).
2. Copy its Translator **Key 1** or **Key 2** and its **Region** from Azure.
3. In Render → FastAPI Web Service → **Environment** add:
   - `AZURE_TRANSLATOR_KEY` = your actual Azure Translator key, kept secret.
   - `AZURE_TRANSLATOR_REGION` = exact Azure resource region (for example,
     `centralindia`).
4. Save the environment variables, deploy and wait for the new service to be
   healthy. Never put the key in Git or frontend code.

An Azure Translator key is **not** your `GEMINI_API_KEY`, `FIREBASE_*` key, or
other Azure subscription identifier.

## Verify after deployment

1. Visit `/api/version` and confirm `"pwa_release": "374"`. Update the
   installed DairyAI PWA when prompted. Avoid clearing site data: that could
   remove a milk collector's unsynced entries.
2. Log in as owner in the browser/PWA you will use daily. The first login on
   a new browser may need your phone/email, dairy code and PIN **once**.
3. Close and relaunch **the same app icon**. The PIN screen should be shown
   without mobile/email and dairy-code fields. Signing out should also return
   to the PIN screen. Password changes or revoked memberships invalidate the
   old account hint.
4. After logging in, the authenticated status endpoint should report
   `{"configured":true,"provider":"azure"}`. Test the online API with
   `{"text":"Sarika"}` to check that the Azure key and region actually work;
   `configured:true` alone does not prove the key is accepted by Azure.
5. If `configured:false`, offline suggestions still work, but you **must**
   configure Azure on Render to enable genuine online suggestions.

## Security and deployment

No new database migration or environment variable is needed for the PIN
improvement. Keep the original `JWT_SECRET_KEY` stable. The signed device cookie
is an **account hint**, not a login token; the server verifies the PIN every
time a new session starts.

Different browsers, browsers that erase cookies, and apps installed from a
different browser may not share remembered account information. A one-time
full sign-in is needed in each new browser. Never implement a global PIN-only
login without a bound device account: a 4-digit PIN cannot identify or safely
authenticate an unknown person across all dairies.
