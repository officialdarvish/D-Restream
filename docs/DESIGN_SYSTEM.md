# D Restream design system

Use static/portal.css for shared color, typography, spacing, glass surfaces, controls, status colors and responsive layout. New authenticated screens extend templates/base.html; authentication uses the same design tokens and components. Translate strings with tr(fa,en), set document lang and dir, use logical CSS properties and localize dates. Prefer semantic labels, fieldsets, actual links/buttons, visible focus, accessible status updates, no remote UI assets and reduced-motion-safe CSS. Never display invented metrics or enable unavailable functions. Keep the 5-second node polling incremental and secrets out of telemetry.
Use the D Stream SVG logo macro from templates/brand.html, the shared H1–H6 token scale and field-valid/field-invalid neon states. Positive login field feedback indicates format only, never verified credentials. Keep username availability server-authoritative and motion lightweight, looped and reduced-motion compatible.

Branding v0.7.1: use the supplied D Restream artwork via templates/brand.html, static/brand-logo.webp and static/brand-icon.webp. The existing animated network uses the same symbol. Do not redraw or stretch the logo.
