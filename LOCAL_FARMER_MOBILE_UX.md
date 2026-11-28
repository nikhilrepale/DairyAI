# DairyAI: Farmer link activation and simplified mobile home

## Why the laptop invitation works but the phone does not

1. **`localhost` is the current device**. A phone opening `http://localhost:8000` contacts the phone, not the laptop. Set the root Docker `.env` to your laptop's Wi-Fi IPv4 address.
2. **The URL must be the complete invitation:** `/onboarding/join.html?invite=...`. `/ecosystem/farmer.html` is the ordinary farmer sign-in screen; it can't activate a new account without the invitation token. The patch now redirects `farmer.html?invite=...` to the correct join page.
3. **Invitations are single-use.** If you claimed the link on the laptop, it will not activate on the phone. Create a new invitation from Platform Admin; don't open it on the laptop before sending it.
4. **The local link-only activation is deliberately opt-in.** If `LOCAL_FARMER_LINK_ACTIVATION` is not `1`, the join page correctly requires OTP.
5. **Same network and firewall:** For HTTP LAN testing, both devices must be on the same Wi-Fi, the Windows network profile should be Private, and TCP 8000 must be reachable. Do not expose the local-development OTP or link-only mode to the public internet.

Root `.env` (not `backend/.env`), for example:

```dotenv
DAIRYAI_HTTP_BIND=192.168.1.23
PUBLIC_APP_BASE_URL=http://192.168.1.23:8000
LOCAL_FARMER_LINK_ACTIVATION=1
OTP_DEV_ECHO=0
```

Replace `192.168.1.23` with your real laptop Wi-Fi IPv4 address (from `ipconfig`). You may need to allow **inbound TCP port 8000 from the Private local subnet** through Windows Defender Firewall while testing. Keep this rule scoped to the local subnet and remove it afterward. Leave PostgreSQL port 5433 bound to `127.0.0.1`.

```powershell
.\scripts\check_local_phone_setup.ps1
docker compose -f compose.local.yml up -d --force-recreate api
docker compose -f compose.local.yml ps
```

On the PHONE test `http://YOUR_WIFI_IP:8000/api/ready`. If that doesn't open, fix Wi-Fi isolation / firewall / port binding *before* generating another invitation. If it does open, test `/onboarding/join.html?invite=...` from a freshly generated WhatsApp message, not `/ecosystem/farmer.html`.

### Installation limitations

**A WhatsApp link cannot silently install a PWA.** Android Chrome can show a browser-controlled installation prompt after a user gesture, but only when eligible. iPhone users must use Safari's **Share → Add to Home Screen** flow. WhatsApp's in-app browser may not expose installation options, so open the link in Chrome or Safari. PWA installation and service workers require an HTTPS origin (or `localhost` on the **same device**); a private `http://192.168.x.x` URL is not a secure origin on the phone.

For your first live dairy, use Render's free HTTPS service URL, configure `PUBLIC_APP_BASE_URL` accordingly and use proper SMS OTP verification. **Never enable local link-only activation on a public server.** The existing 30-day refresh-session cookie is used to avoid repeated logins in the same browser context. An installed app and WhatsApp's in-app browser may use different cookie stores, so a one-time sign-in in the installed app may be necessary. It cannot be bypassed securely just by installing.

### Farmer UI changes

- **Home:** farmer name/roll, clear milk earnings label (not a false "final payable"), today's litres and verified amounts, last collections.
- **Milk records:** date filtering, all measurements and rate status, print/PDF, finalized deductions when applicable.
- **Messages:** messages and notifications loaded **on demand**, not on an eight-second timer.
- **My details:** roll number, milk category, farmer ID, cattle IDs, reserve settings, logout.
- A small install card uses the real browser install prompt when available; otherwise gives short browser-specific instructions.
- Tab switching does **not** call FastAPI. Dashboard reads run in parallel; inbox is lazy-loaded. PostgreSQL remains authoritative and financial data is never stored as an offline cache.

### Local verification

```powershell
node --check frontend/ecosystem/app.js
node --check frontend/platform-admin/setup.js
docker compose -f compose.local.yml up -d --build api
```

Try `/ecosystem/farmer.html?demo=1` for a no-database demonstration of the redesigned UI. For real farmer data, activate a test farmer and open `/ecosystem/farmer.html` in the same browser. Confirm the full invite was used, session persists after refresh, and both the Home and Messages tabs work. If you previously installed the PWA, close and reopen it or refresh to update its service-worker cache.

No schema changes or new Python dependencies are needed.
