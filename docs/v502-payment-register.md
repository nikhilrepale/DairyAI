# v502 — payment register and compact farmer correction grid

## Owner billing and payroll

The default owner payment workspace is now the payment register. Farmer/employee identity
and payable amount are the first three columns; scroll inside the table for the remaining
bank-format fields. The amount's bank column is represented by the payable column, rather
than duplicated. Draft figures remain estimates, and non-bank warning rows are marked as
excluded from the bank file. Draft accounting differences of ₹5,000 or more are sorted first
using the existing comparison logic, not a new accounting calculation. Open the payee's
receipt to review the amounts and any comparison; closing the receipt restores the register.
PDF and correction routes remain available. The current term, search, pagination and
horizontal offset survive returning from correction views within the current session.

Draft columns are fetched for at most 25 visible payees at a time and masked server-side.
The read-only route accepts no amount or payment instruction; it never creates a payout.
Finalized managed batches display the saved bank-template columns from encrypted row
snapshots. File generation, amounts, digest, row order in the upload file, fee treatment,
finalization checks, and reconciliation state machine remain unchanged. Comparison and
search order in the UI do not alter the actual bank file.

After finalization, a verified managed profile supports one action to create an immutable
batch, download it and open the official bank portal. Existing batches cannot be silently
generated again. In legacy ICICI mode, the same action uses the existing export endpoint.
If a popup is blocked, use the visible bank link. The user still uploads the file and
authorizes payments on the bank's official portal. Neither downloading nor opening the
portal proves that payment succeeded. Existing optional bank report reconciliation and
explicit owner confirmation remain distinct. Bank account and mobile numbers are masked
in JSON; the authorized download contains the full bank fields. No third-party bank
credentials are accepted. Non-ICICI templates must be verified for each dairy as in v501.

## Farmer milk corrections — owner and collector

The shared individual farmer grid shows date, litres, FAT and SNF by shift.
Rate columns are optional, with an existing selected-record rate/amount preview.
The roll input and selected cell input are distinct. Navigation arrows follow the
app's available farmer directory (owner navigation stays within the current centre).
FAT/SNF keypad digits insert the decimal automatically (35 → 3.5, 85 → 8.5,
102 → 10.2). Litres retain their normal decimal key. Existing saved precision is
unchanged unless the user edits the reading. Locked cells, offline drafts, queued
operations, existing review/delete paths and save adapters retain their behavior.

## Release and data

No new database migration or IndexedDB schema change. The release stamp updates all
role shells, the service worker cache name, update manager, and backend version marker.
The existing coordinated safe-update guard remains in force; it waits for idle users
and does not clear IndexedDB. Run the release contract before every deployment:

```sh
python backend/app/services/release_contract.py --check
```
