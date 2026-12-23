# v476: historical milk register aligned with daily entry

The date/shift list remains read-only until its register is opened or a row is
selected. The historical editor now puts the previous two entries first, then
an inline roll number and collection centre (one centre is selected by default).
The exact roll is resolved within the selected centre; duplicate rolls, multiple
milk types, locked rows and conflicts are not auto-selected. Press Next/Enter
or tap the unique farmer name to load the quality fields; existing records are
prefilled, new records are blank. The square page header returns to the selected
list and restores the previous centre filter. After Save & Next, the register
returns to roll entry (farmer-wise mode advances to the next eligible date).

The existing historical correction/cancellation review, new-entry durable
outbox, version checks and offline draft writes are unchanged. No Alembic
revision or accounting changes are required.

Validation: owner real-browser workflow with fixture records at 320–1440px,
including 360×390 keyboard-sized viewport and staged correction request.
The existing v475 → v476 release-handover browser test checks that all three
roles update and that local queues, drafts and cached farmer data survive.
