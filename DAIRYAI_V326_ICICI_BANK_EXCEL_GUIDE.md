# DairyAI V3.26 — ICICI payment Excel in Owner → 10-Day Billing

**Baseline:** Your V3.25 DairyAI code, including the existing `/api/v2/bank` routes and 19-column ICICI PAB_VENDOR exporter. Apply this patch **once**. Do not replay earlier patches.

## What changes

- Owner → **१० दिवसांचा हिशोब / 10-Day Billing** always displays an **ICICI Payment Excel** action. The old button was shown only when the *currently selected dates* matched an already finalized term.
- The **Finalized periods** list also has an Excel action for each finalized term. The popup can switch between finalized terms without leaving the page.
- Clicking **Preview payment Excel** shows the same **19 column names and column order** as the supplied ICICI RTGS workbook (`Sheet1`, `PAB_VENDOR`, `NEFT`/`FT`/`RTGS`, DD-MM-YYYY payment date). The on-screen bank account and phone numbers are masked. The real Excel contains full authorized numbers.
- The popup shows payout count, total, date selector, missing bank details, and repeated-export warning. The first **100** rows appear on screen; the actual XLSX includes **all eligible rows**.
- Click **Download ICICI Excel** to generate an `.xlsx`. This button is disabled when missing bank details would produce an incomplete batch, or when the period has no positive payable rows. Fix the listed bank accounts first.
- No database migration, new bank dependency, sample-data overwrite or payment execution.

## Install (PowerShell)

1. Back up your working files and database. Put `DairyAI_V3_26_ICICI_Payment_Excel_Visible_Preview.patch` in your `DairyAI_V2` project root.
2. If you are currently in `DairyAI_V2\\backend`, run:

```powershell
cd ..
git -c core.whitespace=cr-at-eol apply --check .\DairyAI_V3_26_ICICI_Payment_Excel_Visible_Preview.patch
git -c core.whitespace=cr-at-eol apply .\DairyAI_V3_26_ICICI_Payment_Excel_Visible_Preview.patch
cd backend
py -m uvicorn app.main:app --reload --port 8000
```

3. Open `http://localhost:8000/`, sign in with your **dairy owner** account, then **10-Day Billing**. Hard-refresh the browser with **Ctrl+Shift+R**, particularly if you previously installed the app as a PWA.
4. If the selected term is not finalized, click **Finalize bills** *only after reviewing the real entries*. Or open Excel from an earlier **Finalized period** in the history. The bank export never uses draft/estimated payouts.
5. Click **ICICI Payment Excel** → review rows, choose **Payment date** → **Download ICICI Excel**. Find the `.xlsx` in your browser's Downloads folder and open it in Excel. The workbook is a **bank-upload file**, not an instruction to send money. Verify it with ICICI before uploading.

## If the Export button is disabled

The system deliberately prevents silently excluding farmers with missing account details.

- Add **dairy debit account** in **Owner → Settings**.
- Add each beneficiary's **bank holder name, full bank account number, IFSC, and intended NEFT / FT / RTGS mode** through farmer bank details.
- Set `BANK_DATA_KEY` in `backend/.env` as a persistent Fernet key. If your existing bank data is encrypted, **never replace your current BANK_DATA_KEY** or it will become unreadable. To generate a key only for a fresh development setup, run: `py -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` and keep it private.
- If platform fees were actually withheld from farmer payouts, the platform fee beneficiary must be configured through Platform Admin; do not treat the owner subscription as part of farmer payments.
- Click the Excel preview again after fixing details; it refreshes from the finalized bill records.

## Banking safeguards

- **Only OWNER** can preview and download; routes are dairy/tenant-scoped.
- Values come from **finalized** `CustomerBill` payout snapshots, never OCR assumptions or an unapproved draft; zero/negative payables are skipped.
- Bank account numbers are masked in the JSON preview and browser. The actual XLSX holds the full encrypted-at-rest bank details (decrypted server-side only to produce the file).
- The workbook uses **19 columns**, the ICICI `PAB_VENDOR` format, **literal text cells** for accounts (leading zeros preserved), correct debit/beneficiary details, two-decimal amounts, and DD-MM-YYYY payment date.
- An export audit row and SHA-256 hash are saved. **No payments are sent or marked paid.** Re-downloading the same term raises a warning to prevent accidental duplicate uploads.
- The original private ICICI workbook is **not included** in the patch or ZIP.

## Verify locally

From `backend`:

```powershell
py -m pytest -q tests/test_bank_preview_v326.py tests/test_term_bank_and_camera.py
```

If Node is installed, from project root:

```powershell
node --check frontend/app.js
node frontend/tests/test_bank_preview_v326.cjs
```

**Implementation notes:** Adds `preview_rows` (masked, max 100), `can_export`, `preview_limit` to existing read-only bank preview JSON; existing fields and the bank Excel export route remain backward-compatible. On-screen previews are never a replacement for checking the downloaded workbook.
