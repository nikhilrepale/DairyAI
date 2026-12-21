# v444 — Compact full-term editing and daily screens

Apply to v443 (farmer register and centre defaults).

- The full-term register uses a single compact period label and date/farmer mode selector. Search, centre, milk type, date and shift remain available.
- When the real milk input has focus and the mobile visual viewport is keyboard-sized, the register displays the active row's identity, date and shift, the three original inputs, a rate/amount line, previous/next entry controls and Save. Register returns to the full table without discarding drafts. No duplicate editor, new API or saved-data format is introduced.
- Blank future dates in farmer mode are folded into one expandable line. Existing rows, pending writes, acknowledgements and drafts are never folded. Future dates remain locked. Past finalized rows retain their lock status.
- Save count appears on the button only; remaining/error/cache statuses are kept. Pending local operations appear in one expandable status, with authentication and review actions retained.
- Employee directory shows name and monthly salary with one column header; worker code remains searchable. Collector/centre and inactive status remain visible as needed.
- Stock forms, farmer milk history, farmer bill list and reports remove repeated labels, redundant guidance and duplicate navigation. Stock fields and report actions remain unchanged.
- No schema migrations, new dependencies, billing changes, import changes or deployment configuration changes. Original draft, queue, authorization and API write rules are retained.

## Mobile acceptance checks

1. Open full term by date, focus litres, enter a value and advance with keyboard Next/Enter. Confirm the farmer/date/shift and input are visible above the keyboard; use the previous/next-entry arrows.
2. Repeat in farmer mode. Return to register; confirm typed values remain and Save count is correct. Save once and verify checking, including after reload/offline recovery.
3. Verify blank future days can be expanded and cannot be edited. Existing, queued and acknowledged entries remain visible. Check prior terms and both shift selectors.
4. Select two farmers with the same roll at different centres and confirm the editor identifies the correct centre. Verify FAT/SNF keypad behavior remains unchanged.
5. Inspect employee directory, cattle-feed stock entry, farmer records and report actions at narrow mobile widths. Verify no horizontal page scroll and no text lost.
6. When offline or with queued errors, ensure review/reauthentication warnings still appear and pending rows are accessible.
