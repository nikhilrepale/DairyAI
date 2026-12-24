# DairyAI v486 — owner and collector register enhancements

Apply on **v485**. No package or frontend build dependency was added.

## Deployment
- Back up the existing database using the established deployment procedure.
- Apply the incremental Git patch.
- Run the existing Alembic process through revision `a48600000001` before serving the new shell.
- Deploy backend and frontend together; the existing PWA update guard checks matching release 486 and schema readiness.

## Behaviour
- The original milk entry, quality checking, receipt, saving, confirmation and message delivery APIs retain their existing contracts.
- Pending milk deletions are versioned, tenant/role scoped, audited and reversible for 15 seconds. Sent or settled milk must use the existing correction workflow. An unattempted local queue item can be removed without sending it; attempted requests must be reconciled first.
- In the farmer-wise register, both shifts are visible for the selected range. The owner uses the existing durable term drafts and batch staging; the collector uses the existing IndexedDB draft and queue schema. Rates are estimates until existing pricing/approval takes place.
- The progress panel counts confirmed, distinct entries created today, plus missing farmer/date/shift slots in the selected range. Offline records waiting for sync are not misrepresented as confirmed. Supplier status is operational, independent of accounts and dues; a farmer can pause supply or leave the dairy and mark expected shifts with effective dates.
- Sales and feed have a multi-entry register in addition to the previous single-entry form. The same existing endpoints and review/queue rules apply. Pending milk sales can be cancelled without an additional prompt; approved sale and posted feed cancellation keep the pre-existing audited rules. Collectors request cancellation of their posted feed sales, rather than reversing stock/ledger themselves.
- Amber warnings remain advisory. Historical volume/quantity comparisons and unusual-quality hints never relax existing valid input and stock constraints.
- Header Back takes the owner from any milk workflow tab to home; the collector returns to milk entry.

## Validation
The focused regression suite is `backend/tests/test_v486_register_tools.py`. Use the existing backend environment (including all auth dependencies) to run it. The existing Node tests for gross bills, entry fields, PWA coordination, and billing sync remain applicable. Verify the mobile layout and physical keyboard interaction on the deployed owner and collector apps before production release.
