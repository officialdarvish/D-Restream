# Responsive audit — 2026-12-11
Baseline f4e0a86, including PR #22 (untouched). Supplied CSV: 380 rows, 80 public live snapshots and 300 fixture snapshots of ea66cd2; zero whole-page horizontal overflow in all rows, not a native Telegram test. Fixes address interaction/contrast in addition to geometry. 
- Auth: remove last-tab override and old active selectors; shared tab/language component, tighter existing form groups, 44px targets, independent artwork alignment. 
- Public: native disclosure plus Escape/focus return; guest plan details at existing /purchase/<plan>/, noindex, no orders created, login preserves plan. 
- Dashboard: authenticated read-only status endpoint now includes current order ID, saved count, limit; CTA is derived from state and open-order priority. Existing output reports and role checks retained. 
- Islands: retain data on temporary failures, busy and stale status/last received, preserve scroll and tabs; unauthorized/expired or unlinked accounts hide previous data. No payment or purchase changes. 
- Table: local scroll region and keyboard guidance retained, visible scrollbar/contained scroll. 
- Tests: full regression plus browser before/after evidence; no VPS or native Telegram/OBS. Existing guide artwork retained; no redesign of official marks.
