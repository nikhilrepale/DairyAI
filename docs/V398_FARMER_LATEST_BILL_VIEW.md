# V398 — Farmer latest finalized bill view

## Scope
- Keeps the existing farmer navigation and visual shell unchanged.
- Removes period arrows/swipe navigation from the farmer bill screen. There is no upcoming/unfinalized bill selector.
- Displays only the most recent finalized statement: current-period finalized bill when available, otherwise the latest prior finalized bill returned by the dashboard.
- Removes the duplicate finalized bill from the milk-records screen. The bill appears in the Bills view only.
- Keeps Anamat as one item inside the Kapat/deductions breakdown; it is not a separate bill or section.
- Mirrors the printable statement's hierarchy: final payable, Ekun Jama, Kapat, and one daily row with morning/evening side-by-side. Each shift exposes FAT, SNF, litres, rate, and amount.
- Uses normal page vertical scrolling for the bill details. It removes the nested fixed-height daily-list scroll area and horizontal overflow requirement.
- PDF download uses the selected latest finalized bill's exact start/end range. No billing calculation or API contract is changed.

## Verification
Run from repository root:

```bash
node --check frontend/ecosystem/app.js
node frontend/tests/test_farmer_latest_bill_v398.cjs
node frontend/tests/test_farmer_offline_bills_v394.cjs
node frontend/tests/test_print_bills.js
node frontend/tests/test_v381_billing_ui.cjs
```
