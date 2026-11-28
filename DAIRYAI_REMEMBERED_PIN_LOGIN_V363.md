# DairyAI V363 — PIN-only return login

This incremental Git patch applies **after V362** (three separately installable
owner, collector and farmer PWAs). It changes only the login interface and
account-hint storage. **No new Render environment variables, database migrations,
or Python packages** are required.

## What changes

| App | First successful setup/login | Subsequent login on the same device |
| --- | --- | --- |
| Dairy owner `/owner/` | Email/phone + dairy code (when needed) + PIN/password | **PIN only** with remembered account and dairy shown |
| Milk collector `/collector/` | Phone + dairy code + PIN/password | **PIN only** with remembered account and dairy shown |
| Farmer `/farmer/` | Existing WhatsApp invite and device session | **Unchanged**; the farmer app uses a different invitation-based authentication flow |

- **Change account / dairy** removes that app's saved account hint and returns
  to the full login screen. A different dairy link also opens the full login
  form when its code does not match the last remembered account.
- An ordinary logout ends the current login session but retains the account
  hint, so a returning person enters only the PIN.
- Only the last verified **account identifier, dairy code, and display labels**
  are stored on the device. **PINs, passwords, and API tokens are not saved** in
  that remembered-account record. Login still goes to the existing backend
  authorization endpoint, including existing incorrect-PIN protections.
- Owner and collector save to **different storage keys**, allowing their
  installed apps to coexist. Browser site data clearing or uninstalling and
  clearing its data can remove the saved hint.
- Older staff accounts using a password can still enter it in the PIN field.
  Staff who have not set a PIN can do so using their existing activation link.

## How to deploy

From the **Git repository root**, after V362 has been applied:

```bash
git apply --check DairyAI_Remembered_PIN_Login_v363_git.patch
git apply DairyAI_Remembered_PIN_Login_v363_git.patch
git add frontend DAIRYAI_REMEMBERED_PIN_LOGIN_V363.md
git commit -m "Remember owner and collector accounts for PIN login"
git push
```

Render's auto-deploy runs after the push if enabled. Visit `/owner/` and
`/collector/` on Render. Sign in fully once, sign out, and confirm the PIN-only
screen appears. Test **Change account / dairy**, then test an incorrect PIN
(the server must reject it). No manual SQL changes are needed.

**Important:** remembering a login on a device is not the same as assigning
multiple dairy roles to one user. V362's backend multi-role restrictions still
apply. The farmer's invite-based login remains independent of this PIN change.
