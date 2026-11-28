# DairyAI: Local phone farmer activation via WhatsApp (pilot only)

This patch fixes actual farmer enrollment, session persistence, and polling. It does **not** implement automatic WhatsApp sending, nor does it enable a secure production passwordless enrollment flow. The `wa.me` composer opens YOUR signed-in WhatsApp app or WhatsApp Web with a prepared message; you press **Send**. WhatsApp Business API messaging may have charges and setup requirements.

## Why `localhost` failed
`http://localhost:8000` on the farmer's phone means the **phone**, not your laptop. Both devices must use the same Wi-Fi/LAN, and the invite must point to your laptop's LAN IPv4 address. **Do not use this on a public network or with real financial data.**

1. In PowerShell run `ipconfig` and find your laptop Wi-Fi IPv4 address (example `192.168.1.23`). Check phone and laptop are on the same Wi-Fi; disable guest/client isolation and allow Windows Firewall TCP 8000 for the **Private** network only if necessary.
2. In the repository root `.env` (not `backend/.env`), add (replace `192.168.1.23` with the actual IP):

   ```dotenv
   DAIRYAI_HTTP_BIND=192.168.1.23
   PUBLIC_APP_BASE_URL=http://192.168.1.23:8000
   LOCAL_FARMER_LINK_ACTIVATION=1
   OTP_DEV_ECHO=0
   ```

3. Keep PostgreSQL port 5433 on loopback, as in `compose.local.yml`. Do NOT publicly forward port 8000 or use a public tunnel with `LOCAL_FARMER_LINK_ACTIVATION=1`.
4. Recreate the API container to pick up env and code changes:

   ```powershell
   docker compose -f compose.local.yml up -d --build --force-recreate api
   docker compose -f compose.local.yml ps
   ```

5. From the phone browser, open `http://192.168.1.23:8000/api/ready` (substitute your IP) to verify connectivity. If it fails, check firewall/LAN first; don't generate invitations yet.
6. From the admin console `http://192.168.1.23:8000/platform-admin/` (or on the laptop via `localhost`), select dairy and farmer, click **WhatsApp लिंक**, then **WhatsApp मध्ये उघडा**. In the WhatsApp account you are signed into, manually press **Send**. The farmer receives a *single-use link valid for 24 hours*. Clicking it on the same Wi-Fi opens the local join page; press **माझे खाते उघडा** to activate once. For best persistence, open the link in normal Chrome/Safari rather than WhatsApp's in-app webview.
7. Revisit `http://192.168.1.23:8000/ecosystem/farmer.html` in **the same browser**. No OTP is needed while the browser retains the HttpOnly 30-day rolling session cookie. Explicit logout or clearing site data removes the session. The join URL itself is one-time and should not be saved as a bookmark.
8. Messages/notifications fetch on first opening, when pressing **संदेश तपासा**, and on returning to an already-open tab if 5 minutes elapsed. **No 8-second polling.** The implementation does not include Firebase or background Web Push; inactive/closed browsers won't receive push notifications.

### Security and release notes

- The local link proves only possession of the WhatsApp invitation; it **does not prove ownership of the registered phone**. If a recipient forwards the URL, someone else could claim the account. Use **fake farmer records only** for this local trial.
- The `/invite/local-claim` API is **disabled by default**, and also disabled in production or when using any public HTTPS origin. For public deployment, use a real phone-verification provider for the existing OTP flow and leave `LOCAL_FARMER_LINK_ACTIVATION=0`, `OTP_DEV_ECHO=0`.
- An HTTP LAN origin is **not a secure PWA installation origin** on typical mobile browsers. The farmer dashboard works in the browser, but normal installability and reliable service workers require HTTPS. On Render you get HTTPS automatically; this local mode is only for browser testing.
- Cookies are browser-profile-specific: WhatsApp in-app browsers, Safari, Chrome, and installed PWAs may not share authentication storage. Keep the test in the same browser; after HTTPS deployment, test the installed PWA separately.
- This patch removes a critical temporary OTP verification bypass found in the uploaded source. Wrong OTP, expiry, consumed challenges and max attempts are now enforced.
- No new database tables or migrations required. Do not reset your PostgreSQL volume.

### Verify

```powershell
docker compose -f compose.local.yml logs --tail=60 api
# From a computer on the same Wi-Fi:
# curl http://192.168.1.23:8000/api/ready
```

If the Docker bind fails with an address not found, you can use `DAIRYAI_HTTP_BIND=0.0.0.0` **only on a trusted private network with firewall rules restricting port 8000**. Never expose your local development instance publicly.
