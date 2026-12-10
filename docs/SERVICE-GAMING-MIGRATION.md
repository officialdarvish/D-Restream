# Service Gaming — staged domain migration (not executed)
Code baseline 7103af3; web identity only. Repository, database, Compose project, node identities, tokens, RTMP/RTMPS and relay remain unchanged. The new public web default for a fresh configuration is https://servicegaming.ir. The explicit .env PUBLIC_PANEL_URL is authoritative; absent it, the existing validated Telegram website setting is retained for compatibility. Both generated dock URLs and Telegram web links use the same resolver. The saved setting remains editable as a legacy fallback only when no explicit env setting exists. No session cookie Domain is added; sign in again on the new host. Existing fragment tokens remain valid at both hosts if both vhosts proxy to the same instance and database. 
## Gates (operator executes later, separately approved)
1. Record existing web origin, PUBLIC_INGEST_URL, node endpoint/domain and TLS lineages privately; back up database, .env, override and Nginx configs securely. Do not copy secret values into a ticket or log. Before any code deployment while new HTTPS is unverified, set PUBLIC_PANEL_URL=https://stream.botgiftshop.ir in .env (preserving all other settings), or the actual current web origin. Do not change /etc/d-restream/domain, node JSON, ingress URL, cert lineage or Compose ports.
2. Provision DNS A/AAAA only after verification of the intended VPS; obtain HTTPS for servicegaming.ir with existing dedicated vhost script: bash scripts/domain-ssl.sh servicegaming.ir master. It creates a separate vhost and refuses unrelated conflicts. Verify certificate hostname/chain, expiry and both domains from an independent client. Keep old vhost and renewal. No claim that DNS or HTTPS is currently ready.
3. Deploy reviewed image only in an authorized maintenance window. On new hostname, sign in separately as customer and manager; verify session cookies are Secure/HttpOnly/host-only, permission and CSRF behavior. Test static assets, account, plan and transaction pages.
4. With staging/synthetic data verify existing private dock fragments at old hostname and new URL at new hostname, OBS browser dock reconnect, guest read-only feed, existing node heartbeat and enrollment of a disposable test node. Node requests do not follow redirects. Check bot links, receipt/approval workflow and return navigation (current checkout is card/receipt based; no external payment gateway callback assumed). Test old OBS ingress with a test relay in staging; do not modify any existing node JSON or RTMPS endpoint.
5. Only after gates pass set PUBLIC_PANEL_URL=https://servicegaming.ir in the deployed .env, recreate panel using normal maintenance procedure. Verify new links, login and payment return. Existing old docks and nodes stay reachable. Optionally add narrowly allowlisted GET/HEAD redirects for ordinary web pages after acceptance; leave /chat-dock, /api/chat-dock, /api/cluster/*, other API/media routes, POSTs and RTMP/RTMPS untouched. Do not use blanket old-host redirects. RTMPS certificate/port migration is a separate change with separate testing; scripts/enable-rtmps.sh resolves existing configured ingest domain, not public panel origin.
6. Rollback: remove only new web redirects, restore previous public origin in .env and recreate panel from known-good image as needed. Keep both vhosts available while old links exist; restore old vhost config if necessary, verify nginx -t before reload. Retain database, sessions on their original host, node config and stream certificates. Never roll back by regenerating tokens or reinstalling.
## Separate verification
No DNS, TLS issuance, production deployment, node enrollment, live stream, order or payment performed during this PR. Browser fixture results do not prove network readiness. Real Safari/Firefox/device and end-to-end migration gates are required before changing production DNS or ingest.

## Web-only helper for the existing Service Gaming master
The 503 source must still be diagnosed on the host. This helper is not a claim that the public route is fixed. To download ops-only changes without invoking the normal update/rebuild/relay procedure, run as root:

```bash
cd /opt/d-restream
git pull --ff-only origin main
python3 scripts/web-domain.py check
```
The check reports direct upstream, DNS and loopback HTTP/HTTPS, certificate SANs and server-side DNS-path results; it prints no environment secrets. It is not an independent external network probe. Review the output and obtain operator approval before applying:

```bash
python3 scripts/web-domain.py apply --confirm-web-only
```
The helper refuses existing explicit Service Gaming vhosts, differing DNS address sets, IPv6, unhealthy legacy HTTPS or panel upstream, and invalid or incomplete dedicated certificate lineages. Those cases require manual diagnosis; it will never overwrite an existing vhost or lineage. A retained valid dedicated certificate is reused after checking both hostnames, trust chain, leaf and public-key match, without requesting a new certificate. It creates a new dedicated Nginx configuration and ACME webroot certificate for both names, tests certificate validation and proxying locally before www redirect, and rolls back only its own config on failure. Certificate issuance can leave a retained lineage; a retry validates and reuses it. Reload readiness is checked through bounded verified HTTPS probes. Failed probes report curl exit status, HTTP status, TLS verification and the public served certificate before rollback. No private material is printed. It never writes .env, changes DNS, restarts containers, changes ingress or edits node settings. The old host has no new redirect. For a successful new configuration, rollback is:

```bash
python3 scripts/web-domain.py rollback --confirm-web-only
```
After success, verify both roles, assets, dock and payment navigation from an independent network as above. Only after separate approval switch PUBLIC_PANEL_URL, preserving the old origin for rollback. The helper does not perform that switch. If an upstream proxy or DNS issue causes the external 503, local success alone does not resolve it.
