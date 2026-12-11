# Active public and panel platform assets
Brand identification only, never endorsement. No artwork is traced, recolored or recreated. Historical files retained for compatibility; rendering allowlists below decide what is displayed.
| Provider | Active public file | Active panel file | Source / status |
|---|---|---|---|
| Aparat | /static/platforms/public/aparat-official.svg | /static/platforms/aparat.svg | https://www.aparat.com/logo ; official dark-surface wordmark and official zip member recorded in manifest.json |
| Kick | /static/platforms/public/kick-official.svg | same | https://about.kick.com/brand ; https://static.kick.com/kick-logo.svg ; original upstream SVG, digest pinned by test |
| YouTube | /static/platforms/youtube.png | same | https://brand.youtube/youtube-icon/ ; original 79×55 PNG from gstatic, displayed at 24px, not stretched into article cover |
| Twitch | text | text | https://brand.twitch.com/ ; https://www.twitch.tv/p/en/legal/trademark/ ; permission for service use not established |
| TeleLive | text | text | https://telelivee.ir/ ; original site icon recorded in manifest but permission/brand use not verified |
| Facebook | not a public customer destination | text | https://www.meta.com/en-gb/brand/resources/facebook/logo/ ; cropped preview not approved as production artwork |
| Telegram | link label | /static/platforms/telegram.svg | https://telegram.org/tour/screenshots ; official kit member and digest in manifest |
The original manifest records historical files including excluded marks; test checks bytes and hashes, not a legal license. The two public wordmarks are tested against pinned digests. Twitch, TeleLive and Facebook are text until appropriate permission/asset is verified. Existing article records are not rewritten; legacy unverified or low-resolution brand covers are not displayed, and approved wordmarks use original files.

## Public image inventory
- Home/header/footer: /static/service-gaming-mark.svg, local Service Gaming vector; identity, not decoration. Platform badges use the allowlist above at their actual CSS sizes.
- /guide/: three responsive HTML diagrams (destinations, obs, dock), not images or screenshots. Text remains selectable and single-column on phones. No keys/account data. /features/: same dock diagram. No blurry guide rasters on these pages.
- /blog/obs-multistream/ and other articles: existing editor-managed media may vary by production DB, unavailable here. Legacy guide-obs (/static/site-guide/obs.webp, 760×580) is a sanitized fixture, linked to original-size zoom and readable /guide/. Old chat (755×88) and destinations (755×256) WebP are retained for historical/static compatibility but not rendered on guide/features. No live article media overwritten. Uploaded media /blog/media/<key>/full.webp and small.webp use stored dimensions and optional srcset; actual production content must be inventoried separately.
- /plans/ and legal pages: no new decorative raster. Plan icons, if present elsewhere, are product tier marks, not platform marks.
- Public direct contact: https://t.me/itsme_Darvish, owner approved; messaging is not ticket creation.
