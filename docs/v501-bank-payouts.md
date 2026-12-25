# DairyAI v501 — bank-file payouts

## Deploy
Apply to the **v500** source tree. Back up the production database, preserve the
existing JWT and BANK_DATA_KEY secrets, run `alembic upgrade head`, deploy the
backend and frontend together, then verify `/api/version` (release and pwa_release
501 and schema_ready true). The migration only adds three tables and indexes;
it does not alter finalized bills, deductions, advance/feed registers, farmer
bank records, payroll amounts or IndexedDB. Do not downgrade after creating batches.

## Onboard one dairy
1. Platform admin → बँक पेमेंट → select dairy and ICICI / AXIS / SBI / HDFC.
2. Confirm the owner has the relevant business internet banking facility and
   bulk payment upload enabled. Confirm that account's charges, per-file/batch
   limits, permissions, approvals and supported mode with the bank.
3. Obtain the actual bank-approved upload format and transaction-status report
   specification (redacted samples). Match the file layout, date, filename,
   reference field, report headers and exact terminal statuses to that facility.
   The fixed ICICI PAB_VENDOR 19-column workbook is based on the previously
   provided sample; **the other defaults are synthetic mapping examples, not
   certified bank layouts**. The common configurable formatter supports flat
   CSV/TXT/XLSX, with ordered columns, constants, delimiter, header, date and
   safe filename placeholders {bank}, {date}, {ddmmyy}, {id}, {ext}.
   TXT uses ASCII; CSV uses UTF-8. XLSX uses text cells (account zero preservation).
   Banks requiring fixed-width, encrypted/signed files, header/trailer records,
   mandatory beneficiary registration, non-flat MIS layouts or other rules need
   an additional adapter. Do not enable such profiles with a guessed template.
   The ICICI format uses its fixed header and DD-MM-YYYY date, REF_NO reference.
4. Test file acceptance and reference round trip with the bank's authorized test
   facility / verified sample; test the report mapping including definitive
   failures, pending and successful UTR. Never use real payment data for a
   synthetic test. Enter the test reference/note, check verification and enable.
5. Owner sets/verifies the existing debit account under Settings. The selected
   source bank must match debit IFSC prefix. Recipient banks may be any valid IFSC.
   For payroll, verify debit/beneficiary details before finalizing payroll.

## Owner
Open finalized milk bills or finalized salary → Payment Excel. Preview masked
accounts and total. Resolve missing accounts and review any shared accounts;
shared accounts can represent legitimate separate obligations. Create batch once.
Download the file and open official bank page. The owner completes upload,
authentication and any maker/checker approval directly at their bank. Mark
submitted only after actual upload/approval. No login/OTP/credentials collected.
The same batch file may be downloaded again before submission only; do not
upload twice. After marking submitted, file download is disabled.

MIS import is optional. If the owner checked every remaining transaction at the
bank, they can record an owner confirmation, clearly separate from bank-report
confirmation. When a report is available, import the batch-specific file. It
must contain the exact generated reference and amount and a valid UTR for
success. Unrecognized/pending reports do not authorize retry. Duplicate UTRs,
mismatched amounts, unrelated references and contradictory terminal states are
rejected. Failed transfers may be selected for a fresh batch only after the
bank's configured **definitive nonpayment** status. Correct recipient details,
confirm the source account and review separate obligations before retry.
No payment is sent from DairyAI. A manually uploaded report is not an independent
authenticated bank API response. Keep the original bank records.
Confirmed milk payouts create farmer notification/outbox records; manual
owner confirmation does not send a bank-confirmed payment message.
The separate audit CSV contains references, amount, statuses and UTRs. Settings
→ Payment history shows cross-term history.

## Migration and coexistence
No profile is created automatically; dairies with no profile retain previous
legacy export. An explicitly configured but disabled profile blocks new
exports, to prevent wrong-bank files. Already exported legacy terms continue
the legacy workflow rather than being auto-converted (prevent paying twice).
New tracked batches block the previous farmer/payroll export routes including
report jobs. Source/dairy locking and a unique initial-batch index plus unique
retry parent rows prevent duplicate tracked batches. Report matching never
modifies finalized amounts. The existing fee/remittance allocation is retained,
and remittance release is blocked for tracked batches (use failed-row retry).
Platform remittance bank-confirmation review remains the existing admin flow.

## Operational bounds
Maximum 2,500 transactions, 1 MiB ICICI output / 2 MiB other output and 2 MiB
report input; XLSX expanded size limited to 12 MiB. Sensitive files and account
snapshots encrypted at rest using existing BANK_DATA_KEY. Bank workspace reads
are fresh/no-store, preview paged (25 rows), no bank files or reports in
IndexedDB. Reports parsed locally at server, not stored raw. Keep database
backups and retention planning for immutable batch records; never delete
financial history just to reclaim space. No bank file upload automation, live
bank API, credential capture, or automatic email reconciliation. Banks may
charge fees or require multiple approvals; no universal zero-fee/one-OTP promise.
