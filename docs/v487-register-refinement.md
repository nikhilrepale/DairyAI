# DairyAI v487 — compact owner and collector registers

Apply to **v486**. Deploy the owner/collector shell and backend together. No new package dependency.

1. Back up the database using the existing deployment procedure.
2. Apply the patch from the project root.
3. From the backend environment run the existing migration command: `alembic upgrade head` (new revision `a48700000001`, following `a48600000001`).
4. Restart the backend and allow the existing PWA update guard to update both apps to release 487. Pending phone queues remain intact.

## Register workflow

- Owner cattle feed tabs: विक्री नोंदी, सर्व नोंदी, साठा. Collector cattle feed has the first two (stock management remains owner-only). Daily entry uses the current Indian business date, displayed rather than editable. All records supports day navigation and farmer/range filters, multiple entries, and the existing audited owner corrections/scan/stock options.
- The owner sends stored feed receipts individually or for the selected date/range and farmer. Stock and debt are committed when the sale is saved; send only creates the notification/outbox and audit. Legacy sales default to SENT; they are not requeued. Collector has no permission to send.
- A pending feed receipt may be voided without notifying the farmer. Collector can void only their own unsent sale in the assigned centre and an unfinalized term. Sent receipts retain the original cancellation request/owner correction flow. All cancellations preserve receipts and post compensating stock and ledger movements.
- Milk quick/date-filter/farmer register recent entries reconcile durable local IDs with actual acknowledgement versions. Both owner and collector can delete eligible pending entries with one icon and the existing undo receipt. Sent, settled, conflicting, in-flight or finalized entries remain protected. Milk send/approval APIs and accounting are unchanged.
- The collector's day history can open the entry register directly. Farmer-wise term grid keeps both shifts and existing durable entry processing and now shows recent entries. Numeric fields suppress browser autocomplete. Unusual quantities remain advisory, subject to actual stock and valid-input constraints.

## Validation

Run `python -m unittest discover -s tests -p 'test_v487_feed_register.py'` and the v486 register tests in the normal backend environment. Run `node --test frontend/tests/test_v487_register.cjs` from the project root. Check on a real Android phone at narrow width, especially keypad focus, offline reconnect, back, and owner send-all. The focused tests are not a substitute for the full authenticated integration suite or mobile browser/device testing.
