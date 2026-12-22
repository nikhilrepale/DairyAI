# DairyAI compact UI standards (v454)

The approved owner home screen uses one native button per daily function. These
standards are Material-inspired; this is not a Material component library or a
claim of full WCAG conformance.

* Reuse the shared tokens and metric-card primitives in frontend/ecosystem/branding.css
  and the functional SVG sprite in frontend/icons/ui.svg. They are available in
  each role shell and cached for offline use. Use labels with icons; color alone
  must never carry meaning. Incoming milk = green; outgoing = blue; feed = amber;
  advance = violet. Warnings retain the existing amber alert treatment.
* Spacing: 8px rhythm, 4px half-steps; 12/16px card insets, restrained rounding,
  white surfaces and high-contrast text. Use the same symbol,
  wording and spacing for the same function, including Marathi and English.
* Prioritize a single main metric, secondary rupee value and short contextual
  label; a native full-card button replaces duplicate navigation rows. Keep
  real pending rates, stock and review alerts; don't show empty alerts.
* Typography: Devanagari-capable local font stack, 14–17px headings, roughly
  23–34px figures, smaller labels, tabular numerals. Never abbreviate or clip
  a balance; reduce the type size or allow wrapping. The home card uses Indian
  grouping and Western numerals in both languages. Whole advance balances
  omit zero paise; fractional balances retain two decimal digits. Litres have
  at least one and up to three decimal places. Unknown figures display an
  em dash, not a fabricated zero.
* Responsive: two equal columns at phone/tablet sizes; four at >=1200px.
  Preserve bottom navigation on phones and the sidebar on larger screens.
  Use native focusable controls, visible keyboard focus, at least 48px touch
  targets for new interactive controls and no forced horizontal scrolling.
* Test at 320/360/390/768/1024/1280/1440 CSS pixels in Marathi and English,
  including large balances, offline/missing data, alerts and keyboard navigation.
  Keep styling responsive without changing transaction, sync or billing logic.
* Incremental adoption: use the tokens/primitives on new screens. Do not
  globally resize existing entry registers, compact forms or keyboards without
  separate testing and approval.
