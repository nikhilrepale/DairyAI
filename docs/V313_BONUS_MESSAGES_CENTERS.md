# DairyAI V3.13 — Bachat, year-end awards, simple messages and collector setup

**Prerequisite:** Install the V3.12 Collector Offline & Batch Recovery patch first. This is an additive Git diff, not an independent project. Back up the production database before any migration; test on a staging copy.

## Install (PowerShell, from repository root)

```powershell
git apply --check .\DairyAI_V3_13_Year_End_Bonus_Messages_Centers.patch
git apply .\DairyAI_V3_13_Year_End_Bonus_Messages_Centers.patch
cd backend
python -m alembic upgrade head
$env:PYTHONPATH='.'
python -m pytest -q tests/test_bonus_broadcast_centers_v313.py
```

Restart FastAPI and reload the app/PWA after deployment. The service-worker cache key changes to force an application shell refresh. Preserve existing OTP/JWT/SMS environment values set up in V3.10–V3.12.

## What the farmer sees

- **अनामत (बचत) / Anamat (Bachat)** means *one* per-litre saving/withholding; it is not a separate second charge.
- The term statement shows the **actual anamat deducted for the term** separately from the setting above.
- **वर्षअखेर रिबेट / year-end rebate** and **विशेष बक्षीस / special award** appear as separate credits in the ten-day bill, including the farmer's statement and the WhatsApp bill text.
- If V3 milk records are not reconciled with V2 final financial data yet, the farmer app says that the final financial statement is not ready; it does not pretend V3 cash earned equals final payout.

## Annual rebate calculation — never twice

The owner chooses a farmer, a **completed calendar year**, rate (e.g. Rs 1 per litre) and a **future 10-day payout term**. Before approval, Preview shows eligible approved litres, excluded rows and rupee amount. Approval freezes each included milk entry's ID and litres to `milk_bonus_allocations`; `uq_bonus_milk_once` prevents the same milk entry being credited by another V3.13 year-end or special award.

Example: in 2025, approved eligible milk totals **1,200 L**. In June a special award was already approved on **200 L**. A subsequent year-end award at **Rs 1/L** uses **1,000 L**, so the year-end credit is **Rs 1,000**; the previously rewarded 200 L cannot be awarded again by this system. The previously approved special payment remains separately recorded. Previously approved V3.9 `annual_milk_rebates` conservatively exclude their **whole calendar year**, because those legacy records did not identify individual milk entries. It is safer to underpay temporarily pending review than to double-credit silently.

Only **approved V2 `scan_rows` milk entries** are eligible for this workflow. **Important current limitation:** If there are V3 collection records in the proposed earning period, the API **blocks awarding** until V3 collections have been reconciled with the authoritative V2 billing ledger. This patch does **not** implement that reconciliation. It deliberately refuses to compute a possibly incomplete annual award. A full year's payment must not proceed until those collections have been properly reconciled and verified. Payable bonus snapshots appear only in the selected **unfinalized, future ten-day settlement**, not in past finalized bills. Year-end awards cannot be approved until the full year has passed.

This patch uses a per-farmer owner approval workflow; it does not silently approve the whole dairy at once. No automatic rollback/downgrade of financial records is provided.

## Editable festival and special messages

On the owner's regular DairyAI screen, choose **संदेश / Messages**. Tap a short occasion preset or type/edit one free-form message, choose all farmers or one center and click **Send in app**. Each recipient has a stored inbox entry that they see when they open their farmer app. The optional WhatsApp action opens **one** selected farmer's chat with the **same editable message** prefilled; **a human presses Send**. This does **not** automatically deliver 250 WhatsApp/SMS messages, trigger push notifications, or use an official bulk-message API. There are no per-farmer chargeable WhatsApp sends in this implementation.

## Admin center and collector setup

On `/platform-admin/`, select a dairy and create a **center** (name + code). Then enter **collector name + phone + center** on the same page. The collector signs in with SMS OTP using their phone plus dairy code, so no manually assigned password is needed. The old password login stays available for pre-existing collector accounts. SMS delivery needs the existing configured SMS webhook; developer echo works **only in local development** and must remain disabled on a public endpoint.

A collector who registers a new farmer via the collector screen automatically attaches that farmer to **their active center**, using the existing V3 farmer-create endpoint. Owners may reassign the farmer by choosing a center directly in the farmer register; historical milk transactions are retained. Current assignment is **center-level**, not a dedicated collector-person-to-farmer-per-shift mapping. Existing unique `(dairy, farmer, day, shift, milk_type)` and V3.12 conflict controls prevent two confirmed rows for the same key; conflicts must be reviewed instead of overwritten.

For new collectors to access the app, have them open the collector app on a connected phone the first time. The offline queue and sync behavior from V3.12 are unchanged.

## Suggested verification

1. Approved 2025 milk rows: preview Rs 1/L, approve a special award on some rows, then verify the year-end preview excludes them. Repeating an approval should fail.
2. Generate and finalize a future term in staging; verify bonus credit appears in the correct farmer invoice, totals, and WhatsApp bill content.
3. As OWNER, broadcast a custom Diwali greeting to one center and inspect its farmer inbox. Verify a farmer cannot send broadcasts.
4. As PLATFORM ADMIN, add a center and collector. As COLLECTOR, register a new farmer and confirm that its `center_id` is the collector's center. As OWNER, reassign that farmer and check their history persists.
5. Test with production-like PostgreSQL and backing up your real DB before deployment.
