# DairyAI V372 – centre roll numbers, bank suggestions and Marathi typing

Apply on the source revision that already contains V371; **do not apply earlier patches again**.

## Render deployment

1. Back up your live PostgreSQL database. The new migration removes the old
   dairy-wide farmer-roll uniqueness constraint; the migration is intentionally
   not automatically reversible once different centres reuse roll numbers.
2. Apply the `.patch` file with `git apply --check DairyAI_V372_Azure_Roll_Bank_git.patch`
   and `git apply DairyAI_V372_Azure_Roll_Bank_git.patch` from your repository root.
   Commit and push.
3. Keep the database migration in your Render start/deploy workflow:
   `cd backend && alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port $PORT`.
   Ensure the migration finishes successfully before people use the updated app.
4. In Render **Environment**, add `AZURE_TRANSLATOR_KEY` (secret) and
   `AZURE_TRANSLATOR_REGION` (Azure resource region, e.g. `centralindia`, if
   required by your Azure resource). These are **not** Firebase keys. Never
   paste the Azure key into frontend code or GitHub.
5. Redeploy. `/api/version` should return `"pwa_release": "372"`. Reopen an
   installed PWA or use its update check; its assets are versioned as V372.

## Behaviour

- In both owner and collector **Add farmer** flows, choose a centre; the screen
  previews the next unused positive roll in that centre. The final roll is
  reserved by PostgreSQL when Save is pressed. A deactivated farmer's roll can
  be reused. Restoring that farmer preserves their internal `customers.id` and
  financial history, assigning another roll if the old one was reused.
- Different centres can have the same roll. Owner quick milk entry now requires
  centre selection so it never silently attaches entries to the wrong farmer.
- Existing farmer bank details saved by an owner populate a **dairy-scoped**
  bank/branch/IFSC suggestion list. Branch or village names can repeat across
  banks; users select the exact bank and branch to fill the IFSC.
- Marathi name/village typing first works offline. When a staff member is logged
  in and online, the name editor offers Azure transliteration suggestions after
  a short pause. A single Latin word is sent through the authenticated backend;
  no bank details or farmer records go to Azure. Azure outages do not block entry.

## Checks after deployment

- Create farmer rolls `1` and `2` in centre A; deactivate `1`; create another
  farmer in A and confirm the new farmer receives `1` while retaining a new ID.
- Create a farmer in centre B and confirm roll `1` is allowed there.
- Add two branch presets for one bank. Confirm selecting the branch fills the
  matching IFSC instead of picking an arbitrary village match.
- In the owner milk form, use the same roll from A and B in turn; confirm the
  centre-specific farmer name is shown before saving.
- With Azure configured, type `Sarika` in a Marathi farmer-name field and
  inspect the word suggestions. If Azure is not configured, offline typing and
  spelling correction remain available.
