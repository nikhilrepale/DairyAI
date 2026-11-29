# DairyAI V371 — Owner PIN, desktop keys and Marathi names

This incremental Git patch was prepared against the code supplied in `docs.zip`
(which reports `pwa_release: 370`). It does **not** include database dumps, `.env`,
credentials, virtual environments or other local data.

## Included

- After first activation/login, the **owner returns using only a PIN** on the
  remembered device. The WhatsApp activation link transfers only an account
  identity hint, not a PIN or bearer token. Valid signed-in sessions also
  refresh that hint from `/api/auth/me`.
- Changing accounts no longer deletes the previous remembered identity; the
  owner can go back to the PIN screen. If no account hint is available, the
  first login still requires an identifier (and dairy code when necessary).
- **Desktop keyboard navigation:** `F6` jumps between sidebar and workspace;
  `↑` / `↓` focus sidebar items; `Enter` opens; `→` enters subtabs; in subtabs,
  `←` / `→` switch, `↑` returns to sidebar, and `↓` enters workspace controls.
  Existing milk-entry, spreadsheet and modal keyboard shortcuts are preserved.
- Marathi typing handles common name variants such as **Sarika → सारिका** and
  provides local spelling suggestions and a correction tool. A blur fallback
  also converts Latin text inserted by keyboards that bypass `beforeinput`.
  Name spellings are inherently ambiguous: users should review important
  names once before saving.
- Updated owner/collector/farmer script URLs and PWA cache to **V371**.

## Apply and deploy

Run from the Git repository root:

```bash
git apply --check DairyAI_V371_Owner_PIN_Keyboard_Marathi_git.patch
git apply DairyAI_V371_Owner_PIN_Keyboard_Marathi_git.patch
git add .
git commit -m "V371: owner PIN return login and desktop keyboard workflow"
git push
```

On Render, check `/api/version` returns `"pwa_release":"371"` and then use
the installed app's update action. On a device where no previous account hint
was saved, sign in once with the usual identity so it can be remembered; future
logins should require only the PIN. If the activation and installed app use
different browser profiles, open the **Open app** link from the activation page
once to hand over the non-secret account hint.

No database migration is needed. Test with multiple dairies and the same
person holding owner, collector and farmer roles before rolling out broadly.
