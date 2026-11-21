# DC1 / CC1 demo phone-number collision — safe recovery

Your `setup_dc1_cc1_demo.py --apply` stopped with:

```
Demo setup blocked: Phone for DEMO-02 already belongs to another farmer; stop and review
```

This is expected when `7020444988` is already assigned to a different *active*
DC1 customer. The original seed preflight refuses to put the same test number
on two farmer records. No farmer rows were created by that blocked seed call.

## One-time recovery (PowerShell, inside `backend`)

1. **Back up the development database first.** Verify the database connection
   shown by the preview command — never run this against a production database.
2. Ensure `backend/.env` has `DAIRYAI_ENV=development` and the normal demo OTP
   configuration (`OTP_DEV_ECHO=1` for local testing only). Restart the server
   after changing its environment.
3. Preview the conflict. This is read-only:

   ```powershell
   py scripts/repair_dc1_demo_phones.py
   ```

   It prints the **current roll ID**, intended demo code, last four digits,
   whether an old login exists, and which database you connected to.
4. If the current farmer is test/demo data you are permitted to modify,
   explicitly release only the conflicting demo phone assignments:

   ```powershell
   py scripts/repair_dc1_demo_phones.py --apply --confirm DC1/CC1
   ```

5. Then run the **existing** V3.20 bootstrap:

   ```powershell
   py scripts/setup_dc1_cc1_demo.py --apply
   py scripts/setup_dc1_cc1_demo.py --report
   ```

6. Open `http://localhost:8000/ecosystem/farmer.html` and sign in with dairy
   `DC1` and the chosen demo number, using a fresh dev OTP.

## What the repair changes

- Only **DC1**, and only the two reviewed test numbers in the existing seed CSV.
- The existing farmer's **contact phone** is cleared, but their customer ID,
  name, milk collections, bank details, advances and bills are preserved.
- If the old farmer had an OTP account, its farmer membership, pending invites,
  OTP challenges and refresh sessions are revoked. The old user is deactivated
  only when it is exclusively that farmer in DC1; otherwise the repair refuses.
- An audit event records each phone release (phone masked to last four digits).
- No other dairy's account or a privileged (owner/collector/platform admin)
  identity is altered.
- The new demo login is created later by V3.20's normal seed script.

**Important:** This is for *disposable local development* only. Verify the
original farmer is truly a demo/test person before releasing their number.
If the preview points to a real farmer or a login belonging to an owner or another
company/dairy, stop and correct the data with the account holder's approval instead.

## What this does not do

It does not delete real history or bypass global user uniqueness. It does not
convert notifications into background phone push. The farmer app still shows
in-app notifications while opened; Web Push/FCM delivery is not implemented.
