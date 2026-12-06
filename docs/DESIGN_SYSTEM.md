# D Restream design system

Use static/portal.css for shared color, typography, spacing, glass surfaces, controls, status colors and responsive layout. New authenticated screens extend templates/base.html; authentication uses the same design tokens and components. Translate strings with tr(fa,en), set document lang and dir, use logical CSS properties and localize dates. Prefer semantic labels, fieldsets, actual links/buttons, visible focus, accessible status updates, no remote UI assets and reduced-motion-safe CSS. Never display invented metrics or enable unavailable functions. Keep the 5-second node polling incremental and secrets out of telemetry.
Use the D Stream SVG logo macro from templates/brand.html, the shared H1–H6 token scale and field-valid/field-invalid neon states. Positive login field feedback indicates format only, never verified credentials. Keep username availability server-authoritative and motion lightweight, looped and reduced-motion compatible.

Branding v0.7.1: use the supplied D Restream artwork via templates/brand.html, static/brand-logo.webp and static/brand-icon.webp. The existing animated network uses the same symbol. Do not redraw or stretch the logo.

Authentication motion v0.7.2: both auth modes include templates/auth_motion.html. Its SVG is based on the supplied motion artwork, uses the official local brand symbol and localized labels; all animation rules are scoped to .auth-motion-art in static/portal.css. Maintain the five-second loop and reduced-motion fallback. The graphic is illustrative, not live service telemetry.

Authentication motion v0.7.3: desktop uses the wide diagram; screens at 600px and below use the compact vertical SVG with independent unique accessibility IDs. Keep text readable rather than shrinking the desktop art. Both variants share the same five-second motion CSS, local logo, color tokens and reduced-motion fallback.

Account overview v0.7.4 uses shared glass cards and real account data; no placeholder subscription dates or wallet amounts. All money is integer toman. Empty date selectors have no valid/invalid neon state. The original logo uses brand-icon-hd.webp for the network center and favicon.

Premium authentication v0.7.5: scope auth components under .auth-premium; reuse shared tokens, accessible labels and inline SVG icons. Preserve the form input names and IDs, locale-specific birth calendar, native selects, and green/red/neutral validation. Password strength is advisory and calculated locally, never transmitted separately. On narrow screens the auth form precedes the illustrative network graphic. All motion honors reduced-motion preference.

Spectrum v0.8.3: use blue, violet and teal accents on existing dark surfaces. Native form semantics, consent validation and FA/EN calendars remain intact. Navigation order is role-specific and shared across locales. Finance displays gross sales separately from deposits and recorded receipts. Do not equate gross sales with profit.

v0.8.4: all native checkboxes share the root teal control tokens, forced-color fallback, visible focus and disabled styling. Auth views replace only the live card, never reset motion or fetch another page on tab navigation. Font provisioning from v0.8.4 is retired by v0.8.8.

v0.8.5: display Latin digits in both locales, retaining the Persian font and Jalali calendar; use shared H1–H6 type tokens consistently. Telegram messages use plain text, clear sections, blank-line spacing, concise emoji labels and dynamic account values. Receipt upload is order-specific, never a separate main-menu item.

Aurora v0.8.7: authenticated pages share `static/panel.css` scoped to `.panel-ui` and reusable SVG macros in `templates/ui.html`. Accent colors communicate product tier, platform or data category, not fabricated status. Keep compact network cards and existing polling; no extra graphic downloads or JS frameworks. Preserve semantic headings, visible focus, native form actions and the previous auth switch behavior.

## Final typography (v0.8.8)
All application text uses local Noto Sans Arabic for fa and Noto Sans for en, with script fallback and font-display: swap. Use `static/typography.css` as the sole source of typography sizes and weights; do not add font-size or font-weight overrides in component styles. Main 28/700; page 24/600; cards/H3 18/600; H4 16/600; H5 14/600; H6 12/600; body 14/400; control/menu 14/500; descriptions 12/400; statistics 32/700. SVG diagram text uses the same family but keeps geometry-specific sizes. Local Arabic and Latin subsets, OFL notices and provenance manifest are bundled. Legacy TTF upload is disabled. Embedded third-party interfaces retain provider fonts.

## Numeric display
Use ASCII digits 0–9 in all first-party visible strings, prices, statistics, dates and live refreshes in both languages. Use `local_digits` for server-formatted values and `fa-IR-u-nu-latn` or `fa-IR-u-ca-persian-nu-latn` for Persian Intl formatting. Retain the Persian calendar, language, RTL and support for Persian/Arabic digits in user input. Do not rewrite user-generated chat, credentials, or third-party frames. Native browser date controls may use the browser/OS locale.

## Unified errors
All application failures use the localized shared `DRestreamNotice` component. Use `DRestreamIncident` and `DRestreamRecovered` for recurring polling and streaming failures; do not alert repeatedly during one incident. Error banners remain a no-JavaScript fallback and are suppressed after conversion to a notification. Keep field validation guidance and ordinary state indicators, never show raw exception messages or secrets. Preserve status codes, CSRF, native responses that reveal one-time tokens, and direct-navigation error fallback. Do not overlay errors on broadcast-only OBS viewer graphics or third-party frames.

## Traffic administration
Use the scoped `traffic-admin.css` layout, shared checkbox tokens, native expandable editors and consistent Latin digits. Validate active packages have at least one registered server; allow disabled packages with no servers. Changes are transactional, use an optimistic revision to avoid lost edits, and only affect future purchases. Existing orders keep their stored price, volume and server scope; reject stale storefront quotes even when the price remains unchanged. Disabling sales is reversible and does not delete order history.

Traffic management uses full-width records rather than expanding grid cards. Keep input unit shells independent of shared input chrome, use real labels and unique IDs, align the edit/availability actions, and retain native details as the no-script fallback. Cancel explicitly resets unsaved form changes.

Traffic administration reference (0843): four volume accents (green ≤50, blue ≤100, gold ≤250, purple above 250 GB), real package values only, responsive 4/2/1 cards, shared fonts, SVG wave art, chip-based server selection and full-width separate editor to retain card alignment. Scope styles to this page.

## Platform brand artwork
All named broadcast destinations and Telegram branding use the single `brand_mark()` / `platform()` helper in `templates/ui.html`. Use the original local files in `static/platforms/`; see its manifest for the original brand page, downloaded source, dimensions and SHA-256. Do not redraw, recolor, stretch or substitute a letter for a real platform logo. Keep the native platform select and show the selected logo separately; functional navigation icons and the generic Custom RTMP/RTMPS broadcast icon are not brand artwork. OBS dock branding is selected by the authenticated feed's platform value. No browser requests to third-party brand/CDN domains. The trademarks remain those of their respective owners; the logos identify integration destinations, not endorsement.

## Precision UI v0.1.1
Use restrained shared surfaces, 44px main controls, localized role-aware navigation and tokenized typography. Keep official platform marks and rank artwork unchanged. Show destination activation separately from live sending state, and actual node load rather than a cosmetically capped percentage. Finance trends use recognized gross sales in 7-day intervals; filters apply before pagination, and CSV export is permission-scoped and capped at 10,000 rows. Do not equate gross sales with profit.
