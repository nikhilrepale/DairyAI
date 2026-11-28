# DairyAI V361 — Farmer invitation recovery

Apply **after V360**. This is a small follow-up patch for the WhatsApp onboarding UX.

## Improvements

1. Collector selects an existing farmer in **दूध नोंद** → **WhatsApp लिंक पाठवा**. This works even if the collector dismissed the original post-creation invitation modal. It does **not** create another farmer; the server issues a fresh invitation for the existing farmer.
2. The button appears only within the selected farmer card, keeping the main 3-tab UI simple. An offline attempt explains that mobile data is required without implying milk entries have been lost.
3. The server's existing `staff/farmers/{id}/invite` endpoint enforces dairy and centre access. A repeat invitation invalidates older unredeemed links. Do not send two different links to the same farmer concurrently.
4. Owner farmer creation no longer incorrectly appears to fail if the list refresh fails after the backend has already committed the farmer. The owner still gets the WhatsApp invitation dialog.
5. PWA cache version is incremented to `dairyai-shell-v361-invite-resend`.

## Install

```powershell
git apply --check DairyAI_invite_resend_v361_git.patch
git apply DairyAI_invite_resend_v361_git.patch
```

Restart/redeploy the frontend and backend normally. No database migration; no backend files changed in V361.

## Test

```powershell
node frontend/tests/test_invite_resend_v361.cjs
node frontend/tests/test_people_invites_v360.cjs
node frontend/tests/test_collector_three_tabs.cjs
```

The public onboarding hostname must be stable HTTPS; don't share ephemeral `trycloudflare.com` Quick Tunnel links. WhatsApp opens a drafted message—the collector presses **Send**. This patch does not automatically send WhatsApp messages.
