# Unified panel review (design/unified-panel)
Base: 71355f9f2ac52c1f92de18bd644ed43166a44562. Approved reference: left-hand mobile dashboard and studio.
Scope: view layer only, plus read-only input-state field for the existing customer status response. No entitlement, payment, node allocation, relay, encoding, session, or DB write rules modified.

## Component contract
- design-tokens.css: matte canvas/surface/raised, neutral border/text, single mint action, semantic statuses, spacing 16/24, radius, focus. typography.css remains the font/weight/scale source.
- ui.html: page_header, action, summary_row, status, empty_state; existing platform/brand and emblem macros retained.
- precision-ui.css: reusable card, card-head, summary rows, metric pair, empty, status, responsive shell. Existing section/form/table/notice/dialog selectors continue to be the component adapters in their owning stylesheets. Not every legacy selector has been migrated to a named macro.
- Existing portal/panel/precision/store/traffic/chat/notice/sidebar CSS: appearance declarations simplified in place, decorative hero stripe removed, 10 redundant surface/shadow declarations removed; no new !important rules. Existing legacy declarations and exceptions remain and require further visual review.
- Shared subscription features moved out of four cards into one section. Existing rank artwork, form payloads, quote/lock rules retained.

## Route inventory and migration map
Status refers to implementation, not independently verified acceptance.
| Role | GET route | Original | Replacement / retained |
|---|---|---|---|
| Public | /login, /register | auth glass card and form | shared tokens; native form and validation retained; auth illustration retained |
| Customer | / | welcome banner, large membership KPIs | header, priority status card, summary rows, existing usage chart and output cards |
| Customer | /servers | network metrics and node cards | matte surfaces, same node controls |
| Customer | /my-stream | quota above connection, restream panel | shared header/card; connection before quota |
| Customer | /my-destinations | destination form and records | shared surface/button treatment, existing safe forms |
| Customer/admin/owner | /platform-chat | hero and forms/cards | shared header/card; existing official marks and link actions |
| Customer | /subscriptions | hero + four repeated feature lists | shared palette, one features section, plan imagery preserved |
| Customer | /traffic | hero + packages | shared surfaces, same package purchase |
| Customer/admin/owner | /telegram | hero + link panels | common cards, linking behavior retained |
| Customer/admin/owner | /transactions | hero + records/filter | shared page header, existing filters and records |
| Customer/admin/owner | /profile | profile hero + account cards | common page header and surfaces |
| Customer | /card/<id> | order / bank / receipt panel | common header, plan name catalog, payment flow retained; dynamic receipt state not in route matrix |
| Admin/owner | / | welcome banner and KPI grid | shared header, live card first, actionable KPIs first |
| Admin/owner | /manage/stream | hero / KPIs / preview / connection | shared header + compact connection/preview/outputs, state-based priority |
| Admin/owner | /manage/destinations | destination forms / rows | shared header, surface and buttons; same edit/delete |
| Admin/owner | /servers | nodes and metrics | same shared node cards, enrollment/rename controls |
| Admin/owner | /admin/billing | finance tiles, chart, transactions | shared page header and matte surfaces |
| Admin/owner | /admin/traffic | package hero and editor | owning stylesheet migrated, same controls |
| Admin/owner | /admin/subscriptions | search, extension forms | shared header/controls, permissions unchanged |
| Owner | /admin/users | user records | shared header, existing list and access |
| Owner | /admin/telegram | settings + pricing | shared header, surfaces and controls |
| Admin/owner | enrollment/token result (POST-rendered) | code/token | inherited styling only; not captured to avoid credentials |
| Guest | private chat dock / feed | OBS overlay | shared tokens; overlay deliberately retains transparency option; not included in screenshots |
| Error | generic error response | notice | shared tokens; existing response semantics |
| API/POST endpoints | no visual page | unchanged contracts except additive read-only input_state |

## Test and evidence
Existing Python suite, storefront tests, route matrix (both languages, 320/390/750/751/768/1024/1440), keyboard and fixture-based OBS cases. Comparison workflow renders baseline and current fixture with identical Chromium, viewport and no-store gzip server. Artifacts: PNG mobile/desktop screenshots and transfer.csv (encoded response body bytes, not production network timing). All requests stay local. No screenshot is fabricated. Actual results must be read from Actions; no claim of completion before a successful run.
Remaining: exhaustive per-field/accessibility contrast, visual inspection of every screen and state, real device/Safari/Firefox, payment receipt and enrollment screens, remaining legacy CSS/JS component ownership. No live deployment.

## Follow-up from rendered screenshots
Removed 25 retired selector entries for the old welcome and membership layout; source guard checks templates and JavaScript for references. Corrected shared header stacking, compact credential rows, and preview disclosure. The comparison uses valid empty API fixtures instead of failed requests; failure cases remain covered separately. `/manage` redirects to the management dashboard; preview and receipt endpoints are non-page media responses. Dynamic order details, receipt and enrollment results are not part of the screenshot matrix.
