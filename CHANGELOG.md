# Changelog

## v0.1.1 — Precision UI
- Synchronize regression assertions with the new cache-busted CSS URLs; verify the new stylesheet and desktop sidebar control. Restore installer executable permission.
- Refine dark surfaces, controls, navigation, responsive dashboard, destination cards, server statuses, subscription comparison, chat and finance.
- Preserve official platform artwork and existing rank insignia.
- Add server-side transaction filters, CSV spreadsheet export and actual weekly gross-sales breakdown.
- Keep existing streaming, authentication and payment semantics; no database schema changes.

## v0.1.0 — Initial numbered release
- Preserve the existing functionality and UI, including local platform brand assets, chat docks, and subscription/traffic management.
- Reset public release numbering; historical development entries below are retained for reference.

## Retire audience integration
- Remove chat/viewer pages, API routes, private dock links, frontend assets and stored credentials/chat data. Preserve broadcast studio and streaming destinations.

## v0.8.10 — Edit streaming destinations
- Inline bilingual destination editor for administrators and subscribed customers, preserving IDs and enabled status.
- Rename without reconnecting. For connection/platform changes, require both server URL and key; never expose stored keys. Existing validation and customer platform allowlist remain enforced.
- Reconnect only the affected destination, preserving input and other outputs during edits. Add optional customer destination names with additive migration.
- Add tests for authorization, CSRF, secret handling, invalid connection, and isolated relay restart.

## v0.8.9 — compact navigation and subscription result fix
- Remove duplicated visible page headers and dashboard account badge; place account identity above tomato-red logout in sidebar, retain mobile menu.
- Standardize Persian Restream spelling to ری استریم.
- Fix Jinja undefined int on successful subscription extension result; verify full redirect and handle database errors without exposing internals.
- Admin/owner can rename server display names without modifying domain, credentials or leases; preserve custom names on domain change.

## v0.8.8 — Final Noto typography
- Vendor verified local Noto Sans Arabic and Noto Sans variable WOFF2 subsets and SIL OFL licenses.
- Centralize bilingual typography tokens across authenticated pages, auth forms, menus, controls, headings and dashboard statistics; preserve Latin numerals and RTL/LTR.
- Retire legacy Iranian Sans font serving and upload routes; preserve previously uploaded file inactive in persistent data. No external font CDN or manual installation.

## v0.8.7 — Aurora panel design
- Shared, scoped panel skin with visual hierarchy, compact responsive cards, SVG iconography, platform identity, consistent form states, account header and refreshed navigation.
- Refine dashboard, network, broadcast studio, destinations, subscriptions, traffic, payment details, financial history, user directory, bot settings and subscription administration without altering business logic.
- Preserve auth form switching, Persian font provisioning, Latin numerals and existing H1–H6 scale.

## v0.8.6 — Broadcast Studio
- Responsive role-specific dashboard and redesigned administrator OBS studio.
- Admin/owner-only customer search and free individual/group subscription extensions, explicit fallback tier, atomic audit and replay protection.

## v0.8.5 — direct checkout and refined Telegram UX
- Remove wallet purchase and top-up routes, balance displays, standalone receipt menu and legacy payment approvals. All new orders are plan or traffic card transfers. Preserve historical ledger and old balances for reconciliation; never silently erase customer funds.
- Restore subscriptions and traffic packages to customer navigation. Use Latin digits in Persian UI and enforce a unified H1–H6 type scale.
- Business-style Beta welcome message, structured dynamic account summary, product choices and order-specific receipt submission. Website orders continue through scoped Telegram deep links. In-chat payment remains opt-in under Telegram's digital goods rules.

## v0.8.4 — seamless auth and shared design controls
- Replace full-page auth switching with pre-rendered inert templates and in-place navigation, preserving CSRF, localized validation and browser back/forward. Remove repeated entrance animation.
- Shared accessible checkbox design across all pages, local owner-provisioned Persian font, and polished settings, subscription and restream panels.
- Font binaries are not distributed in Git; use owner profile upload with web-embedding rights.

## v0.8.3 — Spectrum auth and OSD navigation
- Color-accented login and registration, custom accessible consent checkbox and shorter privacy copy.
- Ordered FA/EN menus by role, separate customer destinations and restream information pages, centered brand caption and logout.
- Rolling 30-day financial reports with combined website/bot transaction history, gross sales and separate wallet deposits; no double counting.

## v0.8.2 — compact UI, caching and regional traffic
- Public caching for static assets only, consolidated node reservation query, 10-second visibility-aware node polling and compact server cards.
- Foreign relays unlimited under an active plan; Iran relays require a positive byte balance and metering-capable worker. Owner can classify an idle node; new installers ask region, default foreign.
- Iran package purchase via wallet or website card transfer, available only with a ready Iran relay. Metered amount is sampled input media bytes, not ISP-billed total traffic. Live validation is required.

## v0.8.1 — Telegram and card-transfer orders
- Lightweight long polling, one-use account links, synchronized prices, owner-only settings and receipt review, durable notification queue, payment history and owner user directory.
- Card payment in bot is opt-in/off by default; Telegram requires Stars for digital goods sold in-app. Website card orders can submit photo receipts via linked bot. Traffic purchase remains disabled pending verified domestic metering.

## v0.8.0 — subscription commerce and role-specific dashboards
- Bronze/Silver/Gold/Platinum 30-day subscriptions, wallet debit and owner-reviewed top-up requests; enforce per-plan destination caps and expiration.
- Distinct user, administrator and owner dashboard data; plan-aware server availability and average bitrate indicators.
- Domestic traffic package price catalog (purchase disabled pending verified traffic metering).
- Automatic independent master relay on TCP 11937, preserving existing admin ingest and other services. Updated workers support five outputs.

## v0.7.5 — Premium Auth UI
- Redesign both authentication modes with branded glass cards, icon fields, segmented navigation, accessible inline states, grouped birth date, secure CTA and local password strength feedback.
- Preserve FA/EN, existing form contracts, five-second motion, official artwork and server-side validation. Mobile prioritizes the form and keeps the motion below it.
- No database or authentication backend changes.

## v0.7.4 — account dashboard and auth polish
- High-resolution original 192px brand mark and unnumbered input/relay/output captions.
- Reset date validation on placeholder changes and revalidate the complete date.
- Account overview with username, subscription dates and remaining time, real output limit and remaining slots, and integer-toman wallet balance. Existing accounts retain beta access without invented expiry. No online payment provider or paid-plan enforcement yet.
- Remove message bank UI, route and suggestion generation; old stored messages remain dormant.

## v0.7.3 — larger, readable authentication motion
- Widen the desktop hero and enlarge SVG cards, labels, brand mark and stage captions.
- Use a compact vertical network layout on narrow screens so labels do not shrink with a wide diagram.
- Keep the original five-second animation, synchronized outputs, local icons, FA/EN labels and reduced-motion support.
- No database, authentication or cluster changes.

## v0.7.2 — supplied authentication motion
- Integrate the supplied 740×490 SVG network animation in the common login and registration template.
- Preserve the five-second timeline and synchronized output packets; use the official brand icon in the relay core.
- Localize captions in FA/EN and keep animation CSS in the shared stylesheet, with responsive sizing and reduced-motion support.
- No database, authentication logic, or cluster protocol changes.

## v0.7.1 — official D Restream logo
- Use the supplied transparent wordmark and cropped symbol on login, registration, dashboard sidebar, animated network and favicon.
- Optimized local WebP assets; permit same-origin images in CSP. No database or node protocol changes.

## v0.7.0 beta — master/node cluster
- Single-use node enrollment, per-node bearer credentials, authenticated polling, per-user stream leases and atomic capacity-based selection.
- Private ingest keys, independent destination ownership, restricted public relay targets and node status.
- Separate RTMPS media worker, TLS certificate setup, private interactive installer, node menu and automatic enrollment.
- Deployment and real OBS-to-node tests required before production.

## v0.6.0 — D Stream brand and username accounts
- D Stream vector wordmark, lightweight looped OBS-to-platform SVG motion, eye icons and neon field validation.
- Case-insensitive unique username and numeric user ID; support email separate from sign-in.
- Owner Darvish, privileged role enforcement, one-time local password provisioning; public registrations are users only.
- Transactional SQLite migration removes national_id while retaining existing IDs and password hashes; legacy usernames assigned and sessions revoked.
- Shared semantic heading scale and validation styles; calendar and node dashboard retained.

## v0.5.0 — unified UI and localized calendars
- Responsive glass login and registration, animated CSS ambient background, reduced-motion support and password visibility.
- Shared design tokens, standardized form controls, Persian Jalali / English Gregorian date selection with server-side validation and conversion.
- Localized account date and improved server dashboard, live aggregate metrics and utilization ordering.
- Existing SQLite dates, credentials, admin streaming and node enrollment preserved. Independent user broadcasting and real allocation remain pending.

## v0.4.0 — account and telemetry foundation
- HTTPS glass-style FA/EN login and registration, Argon2id, encrypted national ID, SQLite sessions, CSRF and rate limits.
- Separate admin stream/destination/message pages and account dashboard/sidebar.
- Authorized node enrollment, host telemetry and five-second dashboard polling, stale detection and lowest-load preference.
- New accounts cannot access the legacy administrator ingest or destinations. Per-user media isolation, real scheduling/allocation and multi-node forwarding are pending.

## v0.3.0
- OBS credentials in authenticated panel with copy/reveal controls.
- Direct TLS RTMPS setup script for existing certificate, isolated port and renewal hook.
- Platform presets and persistent platform labels; preserves existing destinations.
- Actual platform delivery and public ingest validation pending.

## v0.2.0
- Authenticated local HLS preview and self-hosted HLS.js playback.
- Live input FPS, incoming bitrate and per-destination progress/bitrate sampling.
- Private GitHub token-based quick installer, Docker bootstrap and persistent updates.
- VPS/browser end-to-end testing pending.

## v0.1.0
- Initial development version: authenticated Persian web panel and one OBS ingest.
- Independent authorized RTMP/RTMPS outputs with FFmpeg stream copy and retry.
- SQLite persistence and Fernet encryption for destination secrets.
- Local comment suggestions at eight-minute intervals.
- Docker Compose deployment with loopback-only ports and generated credentials.
- Integration and VPS validation pending.
