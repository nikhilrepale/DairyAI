# DairyAI V3.9 — Finance, annual rebate and platform administration

This patch assumes **the user's V3.8 code and Alembic chain** are already installed. It does not replace the original Marathi UI or the independent collector/farmer pages.

## What is implemented

1. **Advance rate per term** — optional explicit percentage when creating each advance. E.g., ₹200 outstanding at **1% per term** over a full 10-day term accrues ₹2. If issued mid-term, accrued interest is prorated by days active / term days. Leave blank to retain existing dairy annual interest method. Rate and outstanding are shown in the farmer app.
2. **Per-farmer milk difference** — effective-dated signed ₹/litre adjustment (+ boosts farmer earnings, − reduces them). Only new/current/future dates may be configured. Backend calculates each approved legacy collection with `Decimal` and stores the total in the finalized bill snapshot; it cannot exceed the value of that individual milk collection when negative.
3. **Annual बक्षीस / rebate** — farmer-specific ₹/litre, once per farmer per calendar year. Configure as draft, approve **only after December 31** of that year; approved litres/amount are snapshotted from the legacy approved milk ledger. Payout appears exactly once in its chosen year-end billing period. V3 milk entries block rebate approval until reconciled.
4. **Platform farmer management fee** — platform administrator proposes an effective-dated fee per farmer per term, optionally overriding it for individual farmers. **The dairy owner must explicitly accept the schedule in Billing before the fees take effect.** It is charged only for farmers who supplied milk in that term, and collected amount is limited to available net payout. Every collected rupee is stored in a per-bill platform allocation.
5. **Dairy owner subscription** — a separate per-term platform invoice, never deducted from farmers' payouts. The admin can mark receipt manually (with an audit trail) after reconciling actual bank credit.
6. **ICICI sample-format XLSX** — includes one additional PLATFORM beneficiary row **only for the exact sum actually withheld from farmers**. The export validates the amounts against frozen customer bill snapshots. The platform beneficiary is configured securely in the platform admin. Export prepares a file; **it does not transfer any funds**.
7. **Standalone platform admin** — `/platform-admin/`, separate JWT/role, explicit local CLI provisioning; tenant bearer tokens cannot access platform data and platform tokens cannot access dairy APIs. Admin sees registered dairies, counts, accepted/priced schedules, per-farmer rates, invoices, collected fee totals, and their masked beneficiary bank account. No real PAN, Aadhaar or full bank numbers are exposed in listings.
8. **Farmer mobile** — displays term-based advance rates and, where the legacy V2 ledger is authoritative, frozen/draft adjustments, rebate and fees. V3-only collections are clearly marked *unreconciled*; it does **not** fabricate an official net payout.

## Accounting example (fictional)

| Line | Amount |
|---|---:|
| Gross milk (10 L × ₹40) | +₹400.00 |
| Farmer milk difference (10 L × ₹1) | +₹10.00 |
| Advance principal instalment | −₹50.00 |
| Advance term interest (₹200 × 1%) | −₹2.00 |
| Platform management fee actually withheld | −₹5.00 |
| **Farmer bank payout** | **₹353.00** |
| **Platform bank beneficiary row** | **₹5.00** |
| **Total dairy debit from payment Excel** | **₹358.00** |
| Separate dairy owner subscription invoice | ₹50.00 (outside Excel) |

`353 + 5 = 358`; no duplicate ₹5 deduction and no fictional platform payout. If the farmer can only afford ₹2 of a ₹5 fee, the bank beneficiary receives ₹2, while ₹3 is shown as *uncollected* in the immutable bill snapshot (not treated as transferred). Uncollected fees are not automatically recovered in later terms.

## Install from Windows PowerShell

Back up your **actual production/development SQLite database**, `.env` secrets and current project. Apply this patch in the root containing sibling `backend/` and `frontend/` directories:

```powershell
 git apply --check .\DairyAI_V3_9_Platform_Fees_Rebates_Term_Interest.patch
 git apply .\DairyAI_V3_9_Platform_Fees_Rebates_Term_Interest.patch
 cd backend
 python -m alembic current
 python -m alembic upgrade head
 python -m pytest -q tests/test_platform_finance_v39.py
 python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Migration `e53d4b9c7a12` depends on the **V3.8 migration `a87c6d13e492`**; do **not** change revision IDs or `stamp head` to skip database work. If using SQLite, stop Uvicorn before migrating and use the same `DATABASE_URL` and working directory for migration and startup.

Grant platform access from an already-created, active account (trusted machine only):

```powershell
cd backend
python scripts/assign_platform_admin.py --email your-admin-email@example.com
```

It prompts for the account's password and the literal `GRANT`. The administrator signs in separately at `http://127.0.0.1:8000/platform-admin/` using that account. This action cannot be performed over public API.

**Order of setup:** admin configures his/her bank beneficiary; admin proposes per-term dairy and farmer fees; dairy owner visits **१० दिवसांचा हिशोब → नवीन प्लॅटफॉर्म शुल्क — मालक मंजुरी** and accepts. Choose effective dates no later than the *start* of a future term. Admin configures per-term dairy subscription separately. Owner adds term interest under अॅडव्हान्स and individual milk difference / annual rebates there. Billing preview shows all amounts before finalization.

## Critical limitations — no live payouts until addressed

- **V3 collector/Check/Ready/Sent milk valuations are NOT yet merged into V2 legacy settlement.** This patch **blocks `POST /api/v2/billing/finalize`** for any term with V3 collections, rather than silently underpay or double-count farmers. The annual rebate approval similarly refuses years containing V3 entries. A separately tested one-time V3↔V2 reconciliation with immutable settlement mapping is required before a production go-live.
- The additional PLATFORM row uses the dairy bank as **debit account**, and the admin bank as beneficiary. This is netting a management fee against what the dairy would otherwise pay its farmers; the system never directly debits a farmer bank account. Verify the third-party beneficiary and any contractual/payment/compliance requirements with the dairy and the bank before actual upload. ICICI bank acceptance of this generated file is not independently verified.
- Platform subscription invoices are tracked separately; there is no automatic payment collection, settlement provider integration, refund/reversal handling or bank acknowledgement import.
- Do not change an already finalized settlement. Adjustments to past periods need controlled, audited later-term corrections. Owner/administrator must agree to fees and communicate deductions clearly to farmers.
- Service worker code is version-bumped, but clients might require `Ctrl+Shift+R` once; use HTTPS, secure cookies and more robust admin identity/rate limiting for production. Real FCM push delivery remains a separate feature.
- Initial query targets should be benchmarked against a PostgreSQL fixture of at least 250 farmers; no real production latency, bank transfer or end-to-end payout was measured in the build environment.

## Verification performed

- Clean SQLite Alembic upgrade from initial migration to `e53d4b9c7a12`.
- Isolated FastAPI tests for platform-role isolation, explicit consent, 1% per-term interest, per-litre changes, frozen rebate, absent/duplicate fee and year-end award protection, fee cap to available payout and the additional bank beneficiary.
- Targeted legacy + V3 Check/Ready/Send regression tests.
- `git apply --check` against reconstructed V3.8 baseline and JavaScript parse checks.

Test results are from synthetic data; **not** verification of your own Windows/Neon database. Stop and report any schema mismatch rather than deleting/recreating customer data.
