# v505 — focused billing, register and onboarding

Base: v504. No destructive database or IndexedDB migration. Historical bills use the
same frozen ledger amounts; manual edits continue through the existing validation,
approval, messaging, audit and idempotent queue paths.

* Billing landing loads history, not the settlement calculation. Dedicated Excel
  and PDF views have their own term controls. The owner can finalize from Excel;
  PDF is a reader for draft/final receipts and can download the finalized set.
* Payment register keeps essential columns on mobile, warning rows first, optional
  bank columns, physical-key navigation and selected-farmer restoration.
* Shared farmer receipt has separately bordered date/shift fields and fits ordinary
  mobile milk bills without horizontal scrolling. The server downloads portrait
  A4, two stacked slips with a cut line for normal 10/11-day terms. Exceptional
  lengthy multi-type or itemized bills intentionally occupy additional space.
* The farmer grid opens its touch keypad by touching a cell; physical keyboard
  support remains. Save counts changed shift records rather than individual cells.
  The single milk sale workflow and compact review retain existing authorization.
* Add farmer, collector and employee from their corresponding directory section.
  Phone uniqueness checks only active farmers in the same dairy for new/changed
  contacts and reactivation, not separate owner/collector login identities.
  Legacy duplicated phones and their IDs are preserved; correct them deliberately.
  Changing a phone revokes only the affected farmer's old access.
* Saved offline drafts, finalized archive, queues, database schema and service worker
  update guard stay intact. Every served role shell and API version now uses 505.

Tests: targeted frontend release/register/payment/receipt checks and Python
receipt pagination/contact tests. Apply on the v504 source, then deploy backend
and static assets together. No manual local data/cache clearing.
