# DairyAI v504 — Payment review and farmer register

Apply to the v503 tree. No database migration or IndexedDB version change.

- Hishob and payroll open their document overview, rather than the bank grid. Payment Excel defaults to roll/name/payable on mobile and expanded on desktop. The column icon changes the view only: exported bank headers, order, masked preview and immutable batch format are not changed.
- Draft payment rows with accounting differences of ₹5,000 or more appear first (advisory only). Tap the name to open the selected farmer's term register, with milk and feed/advance tabs. Back returns to the same payment view and remembers page, query and scroll position. Finalized bills remain read-only. Employee adjustments retain the payroll run's expected version.
- Existing communicated milk records corrected by an owner in this workspace use the audited correction/notification path. New or pending records preserve the established approval workflow. Feed and advance revisions use the existing audited endpoints and their notification rules. Unsaved drafts remain durable, not silently transferred to another farmer.
- Farmer register uses direct exact roll lookup, explicit centre disambiguation for duplicate rolls, fixed-decimal FAT/SNF entry, always-visible rate, a four-way keypad, and viewport-aware grid scrolling. Missing entries and collector recent entries remain accessible. Large positive milk readings are flagged, not rejected solely for exceeding 200 litres; positivity, finite values, database precision, quality, role, version and finalized-term checks remain.
- Bank portal and file handoff remain explicit. Downloading does not establish a successful transaction; retain existing reconciliation/owner-reported distinctions.

Release: backend API, all role shell asset URLs, worker and update manager are 504. Shell replacement keeps IndexedDB, stored sessions, queues and document caches. Existing updater defers activation for unsafe in-flight edits.
