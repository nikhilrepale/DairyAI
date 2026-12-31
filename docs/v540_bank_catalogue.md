# DairyAI v540 — shared IFSC directory and automatic payment routing

Apply to v539, deploy the usual migration (alembic upgrade heads), and
retain the original BANK_DATA_KEY. No account numbers are copied into the
public catalogue. The app recovers each dairy's existing farmer, worker and
debit-account branch records once on first directory access; these remain
available in the existing scoped offline cache.

## Populate all banks once (operator, not dairy owner)

The authoritative RBI list is at:
https://www.rbi.org.in/Scripts/bs_viewcontent.aspx?Id=2009

From the backend directory, with the normal deployment database environment:

    python -m app.services.bank_catalog --rbi --source "RBI NEFT directory, 2026-12-15"
    python -m app.services.bank_catalog --rbi --source "RBI NEFT directory, 2026-12-15" --apply

The first command is a dry run; the second commits a full snapshot only when
every workbook is downloaded and parsed successfully. Use the actual RBI
snapshot date on later updates. If RBI is unavailable or changes its workbook
format, download a verified complete list and supply normalized CSV or XLSX
(headers Bank, Branch, IFSC), all files in one invocation:

    python -m app.services.bank_catalog /path/to/catalogue.csv --source "RBI snapshot YYYY-MM-DD" --apply

No per-dairy setup or bank maintenance UI. Search cached branches immediately
or explicitly search all banks, select the branch and get the IFSC.
Manual entry remains available for exceptional cases; account confirmation
and encryption are unchanged. The official index was accessible in the
development sandbox; the linked workbook host was not, so an operator must
run/validate the import before relying on nationwide branch coverage.

## Payment routing (backend only)

New tracked batches use automatic routing. Existing downloaded tracked
batches, references, amounts and stored templates remain unchanged.
The ICICI PAB layout uses FT only when source and destination identify the
same bank, otherwise NEFT. For other approved bank templates, default to
NEFT until admin validates bank-specific mode codes. The verified profile's
JSON can explicitly enable the other modes:

    "mode": "AUTO",
    "routing": {"same_bank": true, "rtgs": true, "rtgs_min": 200000}

Enable those flags only after validating the actual debit account and bank
upload format; the RTGS threshold cannot be below 200000. FT has priority
for confirmed same-bank transfers. The new template and selected mode are
frozen in the tracked batch; existing bills and payroll remain untouched.
Historical retries use their original template. New legacy ICICI exports
use automatic routing; pre-v540 legacy re-exports retain the earlier policy.
Other banks should use a validated tracked profile instead of an assumed
compatible legacy layout. The owner-facing preview hides payment mode;
the bank file retains the exact upload column and value. No money is sent.
