# DairyAI v442 — quick milk entry and admin workbook validation

Apply this incremental patch to the v441 milk-entry/admin-migration release.

- The quick entry page shows the selected farmer only. Date and shift share a compact row, roll and centre share a row, and the keyboard flow remains roll → litres → FAT → SNF → save → roll. Full-term and checking are the registers for other farmers.
- The previous reading is the most recent earlier record for the same farmer, shift and milk type (yesterday preferred). It displays its actual date. An offline lookup is not required to save a milk entry. Prior values are not automatically copied into new entries.
- Platform admin: select workbook → preview → map each Excel source centre → validate again. Resolve every highlighted roll conflict or name issue; existing rows with matching roll/name are not re-created. Use the per-row centre selector only when it represents the actual farmer's centre. Roll numbers are unchanged; if two distinct farmers genuinely have the same roll in one centre, resolve the source data before importing — do not create artificial centres. Review bank/identity options before confirming. Confirm and import only after validation. On success the imported count and refreshed farmer directory are shown.
- Re-uploading an already imported workbook is a no-op. Conflicting writes are rejected atomically. No database migration or new index is needed. The existing tenant-scoped centre and roll constraints remain in force.
- Validate the mobile layout on an Android device (especially with the keyboard open) and use a test dairy to verify real workbook import before using a production dairy.
