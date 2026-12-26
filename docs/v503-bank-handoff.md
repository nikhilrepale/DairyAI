# DairyAI v503 — bank handoff and payment results

## Scope and bank feasibility

DairyAI is a web/PWA application, not an authorized bank API client. The
following official corporate portals accept bulk payment files where enabled.
The actual template, report mapping, beneficiary registration, transaction
limits and owner/checker approvals depend on the dairy's bank account.

| Bank | Official destination | Operator action |
|---|---|---|
| ICICI | https://nextcbi.icici.bank.in/ | Transfers & Bill Pay → BizPay360 (vendor/salary) → choose batch file → approve as required |
| Axis | https://nfc.axis.bank.in/ | NEO Payments / New Payments → bulk or salary → choose approved template/file → approve |
| SBI | https://yonobusiness.sbi.bank.in/ | Enabled corporate bulk payments / CMP product → choose approved file → authorize |
| HDFC | https://corpssl.hdfc.bank.in/EnetSSL/ (alternate https://corporatebanking.hdfc.bank.in/cbx/) | Enabled ENet or CBX bulk payment product → choose approved file → authorize |

Public documentation checked during development:
- ICICI BizPay360: https://www.icici.bank.in/business-banking/cms/payment-solutions/bulk-payments/bizpay360
  (single-file bulk payouts; MIS download or email; InstaBIZ can approve
  files, but this does not establish a native file-upload API).
- Axis NEO: https://www.axis.bank.in/corporate/neo-by-axis-bank/neo-for-corporates
  (custom bulk templates, authorized maker/checker steps and reports).
  Official NEO mobile listing gives the nfc.axis.bank.in browser URL:
  https://play.google.com/store/apps/details?id=com.axiscorporatebankapp
- SBI YONO Business: https://sbi.bank.in/web/business/corporate-banking/technology-offering-yono-business
  (bulk file upload and MIS; account entitlements vary).
- HDFC payments: https://www.hdfc.bank.in/wholesale-banking/large-corporates/cash-management-services/payment-services
  (ENet file transfer); https://www.hdfc.bank.in/wholesale-banking/large-corporates/cbx-internet-banking
  (CBX large transaction volumes).
- Browser Web Share API: https://developer.mozilla.org/en-US/docs/Web/API/Web_Share_API
  (user selects a destination; file support and available receivers vary).

An HTTPS link opens the bank's official portal in a separate tab. A device may
handle official bank links in its app, but native app launch or availability is
not guaranteed. No bank has supplied DairyAI a documented file-handoff API or
deep link accepting the specified batch. The web app cannot populate a foreign
website's file input, read its transaction screen or silently confirm payment
results. No credential/OTP/CAPTCHA collection, screen scraping, accessibility
automation or unattended bank submission. If supported by the device, an
optional visible system share sheet can pass the already-downloaded exact file;
the user must deliberately choose their official bank app, and it may not
accept that attachment. The share operation never sets a payment status.
The fallback is always the ordinary bank file picker.

## Owner flow (farmer and employee)

1. Finalize and review the existing payment register. With a verified bank
   profile, Download file & open bank creates/reuses the immutable batch,
   downloads the exact file, opens the correct bank destination. The same
   file can be obtained again only before recorded bank submission. Never
   upload it twice. The file's unique name is visible.
2. Upload and authorize the file in the bank. Return here. Use Uploaded &
   authorized at bank, or directly choose the resulting bank report (no
   redundant separate submission action required for report import).
3. Choose & import bank result opens the file picker and imports the chosen
   report immediately. It is matched using reference, amount and success UTR
   with the existing validated report mapping; no unrelated refs, conflicting
   terminal states or duplicate UTRs. Pending/unknown results remain unresolved.
   Cards filter bank-reported paid, failed and pending rows, and display UTR /
   failure reason. The UI focuses the failed rows after a mixed result.
4. If no report is available, Record results seen at bank enables page-scoped
   row selection, then Paid / Failed / Pending. Alternatively confirm all
   remaining pending rows after checking every one separately. Owner-reported
   success is not bank-reported success, and owner-reported failure remains an
   exception, not a retry authorization. Select and correct an owner record if
   necessary. Confirming all remaining excludes owner-flagged failures. The
   owner cannot overwrite a terminal bank report. No bank-paid notification
   is triggered by owner reports, download, share or portal launch.
5. Retry only definitive failures recognized by the validated bank report;
   the existing duplicate payout guard and source-account check are unchanged.
   Status refresh fetches DairyAI's stored information, not live bank data.
   The audit CSV includes effective owner-only exception states distinctly.

## Production onboarding and verification

The four-bank formatter and upload/result flow were exercised with synthetic
test data. No live bank transfer or logged-in portal upload was performed.
ICICI PAB remains based on the existing supplied sample. Axis/SBI/HDFC default
formatters are mapping examples, NOT certified output. Obtain actual redacted
upload and result samples from the bank; configure and validate the template
and MIS mapping in Platform admin → Bank payment, then enable the profile for
that dairy. Confirm actual charge schedule and account approval requirements.
Test in an authorized bank sandbox/test facility with the correct upload and
partial success/pending/definitive nonpayment report mapping before activation.
Do not automatically switch legacy exports to tracked batches.

## Deployment

Apply to v502. Back up the database. Deploy frontend and backend together and
run `alembic upgrade head`. The single additive migration introduces nullable
`owner_failed_at` on payout rows; existing amounts, bank states, final bills,
registers and previous rows are not rewritten. Do not use an older backend
after recording owner exceptions. Version contract stamps the three PWA
shells and update manager together (503); no IndexedDB schema changes or cache
clearing of user data. Check `/api/version` for release and pwa_release 503,
schema_ready true and shell readiness. No new payment file caching, background
bank polling, or raw bank report persistence. Existing row/file limits and
no-store handling apply. An optional share File is held only in bounded
browser memory until changing batch or recording submission/result; it is not
cached in IndexedDB. The bank payment download remains a user-held file.
