# DairyAI V362 — Three independently installable role apps

This is a **Git patch for the FastAPI-hosted PWA**, not a native APK/EXE.
No new Python packages, environment variables, or SQL migrations are needed.

## Install links on your Render deployment

| Role | Install URL | Existing URL still works |
|---|---|---|
| Dairy owner | `/owner/` | `/` |
| Milk collector | `/collector/` | `/ecosystem/collector.html` |
| Farmer | `/farmer/` | `/ecosystem/farmer.html` |

All three manifests have **different stable IDs and separate launch scopes**.
Existing PWA IDs are preserved so browsers can recognize updates to installed apps.

After WhatsApp staff activation, users see both **Install app** and **Open app**.
Farmer activation opens the farmer app with the same install invitation.
The install button opens Chrome/Edge's native prompt where the browser offers it;
iPhone users receive the Share → Add to Home Screen steps. The application
cannot force browser installation without the person's action.

## Roles and accounts: important distinction

**Installing multiple apps on one device** now works by separate app IDs and
role-specific session token keys. A user can open the three interfaces without
one app's session token being treated as another app's token. The collector's
offline IndexedDB drafts and center scopes remain intact.

**Assigning all three roles to one phone number** is a separate backend change
that is **not** part of this patch: the current `User.phone` constraint is
unique, `DairyMembership` allows only one role per `(dairy_id,user_id)`, and
farmer activation deliberately rejects an existing staff account. Do not try
to work around that with duplicate user rows or SQL changes; it needs a proper
multi-role membership model, role selection at login, and authorization tests.

## Safe deployment and verification

1. Apply the patch at the repository root (`git apply --check`, then `git apply`).
2. Commit/push. Render auto-deploys if you have enabled it.
3. Check `/owner/manifest.webmanifest`, `/collector/manifest.webmanifest`, and
   `/farmer/manifest.webmanifest` each return HTTP 200 on the HTTPS host.
4. Visit `/owner/`, `/collector/`, and `/farmer/` in Chrome or Edge, and install
   each one. Verify the three app names/icons appear separately on desktop or
   the home screen. Test Safari's Add to Home Screen on iOS.
5. Activate a new staff invitation and use **Install app** on its success page.
6. Before updating a collector app, **sync all offline drafts**. The safe-update
   confirmation continues to protect collector sessions at the new `/collector/` path.

Do not treat an installed app as having a valid login session automatically:
opening a newly installed app can require the user to sign in again.
