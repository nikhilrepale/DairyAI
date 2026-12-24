# DairyAI v485 — Bakshis effective dates and direct open-term application

Apply this incremental patch to v484, then deploy the frontend and backend
together. No database migration is added in v485. Existing v484 migrations
must already be applied. The service worker and release identifiers are updated
to v485; let the safe PWA update complete.

## Accounts → Bakshis / Rebate

The status cards now distinguish the currently effective rate and date from
future scheduled changes. The earliest permitted prospective date is displayed
only in the new-date option, not as the active date.

1. Enter the agreed positive per-litre rate and the real rate-chart basis.
2. Choose **चालू टर्मच्या सुरुवातीपासून** (start of the current open term).
3. Press **दर तपासा**. Check the open dates, affected farmers, milk amount
   changes and owner-only deferred reserve changes.
4. Press **जतन करा व दर लागू करा** and confirm.

The server calculates the open start (21 December if nothing has closed;
24 December after a finalized 21–23 settlement). There is no need to schedule
a rule for tomorrow first. The direct action uses existing farmer preferences
effective today or tomorrow within the term, recalculates already-priced
unsettled cow milk against its original chart, and creates the rule from the
open start. Scheduled dairy rate changes within the current term are reconciled
to the reviewed rate; later-term scheduled changes are preserved. The preview
indicates any scheduled dates whose rate or chart basis would change. Later
farmer preference changes are preserved. This makes no change to Anamat or
finalized bills. From the open start the rate remains active until another
scheduled rule takes effect.

The preview is read-only. Confirming requires its digest; changed entries or
settings require a new preview. Existing safeguards reject reduced farmer milk
amounts, already allocated or settled milk, incomplete charts, and unexpected
future-dated priced entries. Only changed farmer-visible rate/amounts generate
correction notifications for previously notified milk. The ordinary new-date
option preserves the previous prospective-only restrictions (including 0=off).

After applying, open the billing page and verify the actual 21–23 December
preview before finalization. No production data or payments are affected by
the patch itself.
