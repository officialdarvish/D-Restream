# Service Gaming — v0.1.1

Public brand: Service Gaming. New canonical web origin: `https://servicegaming.ir` (DNS/TLS and production migration not performed). Existing installations must keep their current public URL configured until the migration gates pass. Repository, container and volume names stay unchanged. The management command is now `sg`; existing update commands remain available for upgrades. See [migration and rollback](docs/SERVICE-GAMING-MIGRATION.md).

Private, self-hosted RTMP multistreaming for authorized broadcasting destinations.
پنل اختصاصی ری‌استریم؛ یک ورودی OBS و چند خروجی RTMP/RTMPS مستقل.

## Management CLI

Run as root (or with `sudo`). New installs register the management command automatically:

| Command | Action |
| --- | --- |
| `sg` or `sg menu` | Open the master/node menu |
| `sg status` | Show the status of the installed role |
| `sg update` | Apply an update using the configured master/node flow |
| `sg enroll` | Generate a single-use node enrollment code on the master |
| `sg domains` | Manage dedicated web aliases and inspect registered domains |

On a host that has not upgraded yet, run its existing updater once
(`d restream update` or `d-restream restream update`). Do not rerun fresh setup.
If `sg` is already taken by Linux's group-switch command or another program,
the installer prints the collision-safe `sg-service-gaming` command when an unrelated
command owns the intended CLI path. On Linux, use the absolute path printed by the
installer (`sudo /usr/local/bin/sg update` or `sudo /usr/local/bin/sg-service-gaming update`)
if your shell or sudo resolves a different `sg`. The system group utility is not modified.
The legacy management commands continue to work where installed. Updating may restart
Service Gaming; avoid running it during a broadcast.



### SG Center domain management

Use `sudo sg domains` (or **Domain management** in `sg menu`). On a master,
the list reads the existing canonical/legacy web domains and enrolled node
domains from the panel database in read-only mode. These existing addresses
are **protected**; use the existing domain migration review or node domain
change flow to change them. On a node only list, DNS and TLS diagnostics are
offered; remote node identities and streams are never changed by this tool.

Dedicated **web aliases** redirect to the current canonical HTTPS site (HTTP
308), or return HTTP 403 while blocked. They are isolated from panel storage,
ingest, authentication, payment and Telegram settings.

```bash
sudo sg domains list
sudo sg domains dns alias.example.org
sudo sg domains ssl alias.example.org
sudo sg domains ssl node.example.org --port 11936
sudo sg domains add alias.example.org --yes
sudo sg domains edit alias.example.org new.example.org --yes
sudo sg domains block new.example.org --yes
sudo sg domains unblock new.example.org --yes
sudo sg domains renew new.example.org --yes
sudo sg domains sync
sudo sg domains sync --yes
sudo sg domains remove new.example.org --yes
```

Before addition, create the DNS A record with your DNS provider. The alias
must resolve to the same IPv4 address set as the canonical domain and the
canonical HTTPS login must be healthy on loopback. IPv6 and conflicting
Nginx server names need manual review. There is no DNS-provider API or
automatic DNS mutation. Certificates use a dedicated `sg-domain-<hostname>`
Certbot lineage and the existing ACME webroot. The manager validates owned
configuration, tests and reloads Nginx, verifies local TLS, and restores
owned vhost files on failure. Issued certificates are retained on remove
or rollback; removal does not delete DNS or control unrelated default vhosts.
With a failed rollback, inspect Nginx immediately.

`sync` checks alias configuration, DNS and HTTPS without writing.
`sync --yes` repairs missing owned enabled links and updates alias redirect
targets to the current canonical domain; it does not change canonical state,
enroll nodes or overwrite modified/unmanaged configs. Operations are serialized
with the existing web migration lock. A rename first validates the new alias
before removing the old one; both DNS records must be prepared accordingly.
Check the new domain externally after every change.

For a legacy master hostname, use the separate scoped commands:

```bash
sudo sg domains details legacy.example.org
sudo sg domains remove-legacy legacy.example.org                     # read-only
sudo sg domains remove-legacy legacy.example.org --yes --confirm-clients-migrated
sudo sg domains change-primary new.example.org                       # read-only
sudo sg domains change-primary new.example.org --json > proposal.json
```

Legacy retirement only removes an exact standalone Nginx vhost created by the
original master installer. It refuses protected primary names, detected
panel/OBS/relay dependencies, overlapping vhosts, and custom/shared config.
Check and migrate old OBS dock, Mini App and Telegram URLs before confirmation:
these external links cannot be discovered by this command. A private config
backup is retained in `/var/backups/sg-domain-management/`; failures restore
the original Nginx configuration. DNS, certificate files, stream identities
and the application database are not modified.

Primary change generates a revision-bound, read-only proposal for the
existing owner migration workflow. Use the independent
[readiness checks](docs/DOMAIN-MIGRATION-REVIEW.md) and apply or roll back from
`/admin/settings/domain`. The console never bypasses owner/readiness checks,
restarts a worker, or changes the OBS ingest origin.

Host-only regression: `python3 -B scripts/test-domains.py`,
`python3 -B scripts/test-cli.py`, `python3 -B scripts/test-web-domain.py`.
These tests use temporary configuration and mocked host commands; they do not
issue real certificates or touch a VPS.


## Quick install (Ubuntu 22.04 / 24.04 / 26.04)

Run as root in Bash. Since the repository is private, create a fine-grained GitHub
token scoped to this repository with Contents: Read-only. The command prompts
without echoing the token; it is not saved by the installer. Do not paste a token
into a command or chat.

```bash
( set +x; set -e -o pipefail; read -rsp 'GitHub token: ' DR_TOKEN; echo; [[ "$DR_TOKEN" =~ ^[A-Za-z0-9_]+$ ]]; export DR_TOKEN; f=$(mktemp); trap 'rm -f "$f"; unset DR_TOKEN' EXIT; printf 'header = "Authorization: Bearer %s"\n' "$DR_TOKEN" | curl -fsSL --config - -H 'Accept: application/vnd.github.raw+json' 'https://api.github.com/repos/officialdarvish/D-Restream/contents/install.sh?ref=main' -o "$f"; bash "$f" )
```

Installs Docker if needed, downloads the private source into /opt/d-restream,
creates credentials on first install and starts the Compose services.
Run the same command for updates; it preserves .env, runtime and the
d-restream named Compose data volume. Back up these files and volume first.
For a previous manual installation, update in its original directory instead;
do not start both stacks on the same ports.

## Manual install on Ubuntu 22.04 / 24.04 / 26.04

Requires Docker Engine, Docker Compose v2, Git and Python 3 on the host.

```bash
git clone https://github.com/officialdarvish/D-Restream.git
cd D-Restream
python3 setup.py
docker compose up -d --build
docker compose ps
```

Clone via an authorized GitHub account or deploy key. Setup creates random credentials
in local .env and runtime/mediamtx.yml. Keep both private; back up .env with the
database because it contains the encryption key. Re-running setup refuses to overwrite.

## Connect securely

From your own computer, keep this SSH tunnel open:

```bash
ssh -N -L 8080:127.0.0.1:8080 -L 1935:127.0.0.1:1935 YOUR_USER@YOUR_VPS
```

* Panel: http://127.0.0.1:8080 — username admin, password PANEL_PASSWORD in .env.
* OBS → Settings → Stream → Custom: server `rtmp://127.0.0.1:1935/live`;
  stream key `input?user=publisher&pass=YOUR_PUBLISH_PASSWORD` (see .env).
* OBS encoding: H.264 video + AAC audio; select bitrate/resolution accepted by all destinations.
* Add a destination using its official RTMP/RTMPS server and stream key.
  Enable it, then start broadcasting in OBS. Disable it independently when required.
* Only use channels you are authorized to broadcast to. No automated viewers or chat posting.
* The comments bank provides local suggestions every eight minutes while the input is live.

Ports are bound to loopback by default. Keep the SSH tunnel or deploy an audited TLS reverse
proxy for the web panel and secure ingest separately before exposing publicly.
Plain RTMP is not encrypted. Never expose MediaMTX's internal API.


## One-command update for an existing Git clone (private repo)

On the VPS, as root, create a NEW fine-grained PAT restricted to this repository
with Contents: Read-only. Never paste the token into a command, URL or chat.
Configure a repository-local credential helper once:

```bash
cd /opt/d-restream
umask 077
install -d -m 0700 /root/.config/d-restream
touch /root/.config/d-restream/git-credentials
chmod 0600 /root/.config/d-restream/git-credentials
git config --local --unset-all credential.helper || true
git config --local --add credential.helper ''
git config --local --add credential.helper 'store --file /root/.config/d-restream/git-credentials'
git config --local credential.useHttpPath true
read -rsp 'GitHub read-only token: ' DR_TOKEN; echo
printf 'protocol=https\nhost=github.com\npath=officialdarvish/D-Restream.git\nusername=officialdarvish\npassword=%s\n\n' "$DR_TOKEN" | git credential approve
unset DR_TOKEN
GIT_TERMINAL_PROMPT=0 git ls-remote --exit-code origin refs/heads/main
```

The helper stores the token in plaintext in a root-only file, outside the Git
working tree. Root compromise can expose it. Revoke or replace it on expiry.
An SSH read-only deploy key is an alternative. Do not use the previous
`-c credential.helper=` argument for updates, as it disables the helper.

Then update with:

```bash
cd /opt/d-restream && GIT_TERMINAL_PROMPT=0 git pull --ff-only origin main && bash scripts/update.sh
```

The helper rebuilds and restarts only the d-restream Compose project. It does not
reset local compose changes, overwrite .env or remove volumes. Git will stop
rather than overwrite conflicting local changes; resolve such changes manually.
Back up config/data and run outside active broadcasts. Initial direct RTMPS
setup remains a separate one-time step as documented below.

## Direct OBS input and platform presets

For an existing VPS installation with a valid Let's Encrypt certificate for
stream.botgiftshop.ir, local panel port 18080 and local RTMP port 11935:

```bash
cd /opt/d-restream
bash scripts/enable-rtmps.sh stream.botgiftshop.ir 11936
```

This creates a persistent local Compose override, binds authenticated encrypted
RTMPS on host TCP 11936 and installs a certificate renewal hook that restarts
MediaMTX (interrupting active broadcasts). It does not modify Nginx or D Bot.
Run during a maintenance window. Keep DNS direct and allow TCP 11936 at the
provider firewall. Docker-published ports may bypass UFW; use provider-level
allowlisting if feasible. No firewall rules are changed automatically.

Open the HTTPS panel and copy Server URL and Stream Key into OBS → Settings →
Stream → Custom. Do not share the key. Use H.264/AAC, CBR and 2-second keyframes,
subject to destination limits. YouTube and Twitch provide editable ingest defaults.
Kick and other services use their dashboard server and key. TeleLive RTMP
support is not publicly verified: use only an official endpoint if available.
No OAuth or platform delivery confirmation is implemented.

On a manual clone keep local compose.yaml changes and pull using
git pull --ff-only. The local override is ignored by Git. Back up .env, runtime
and data volume. Do not use the old quick installer to overwrite this installation.

## Live preview and metrics

The authenticated dashboard plays local HLS (H.264/AAC stream copy), using
self-hosted HLS.js or native browser playback. No external viewer is created.
Use a 2-second OBS keyframe interval. Preview delay depends on GOP and player
buffering; it is not frame-synchronous. Preview segments are temporary.
FPS is sampled from FFmpeg frame-counter deltas; input kbps is derived from
MediaMTX received-byte counters. Destination kbps is measured from FFmpeg
muxed byte deltas when available, not platform-confirmed delivery. Missing
or stale readings display a dash. Dashboard polls every two seconds.

## Operations

For quick installations, run from /opt/d-restream; update with `sg update` (see the first-upgrade note above). The git pull example applies only to manual clones.

```bash
docker compose logs --tail=100 panel
docker compose down
git pull --ff-only
docker compose up -d --build
```

SQLite data persists in the panel-data volume. Do not use down -v unless intentionally deleting it.
For backup, stop panel and copy the data volume plus .env securely.
FFmpeg copies streams without re-encoding. Approximate outbound bandwidth = input bitrate ×
enabled outputs; allow overhead. Limit: 20 configured destinations in this MVP.

## Scope / status

Initial numbered release; not a production-certified deployment. Includes one OBS ingest,
encrypted destination URLs, persistent destinations, independent switches, retry supervision,
input status and output progress, and local comment suggestions. Live preview and sampled FPS/bitrate are included. Recording,
scheduled broadcasts, remote TLS provisioning, and comprehensive integration tests are pending.
Platform compatibility (Aparat, YouTube, Twitch, Kick) must be verified with authorized test channels.

## v0.4.0 account and telemetry beta

Open the existing HTTPS domain. Administrator username remains admin and the
existing PANEL_PASSWORD is preserved. Public registration stores a Gregorian
birth date, Iranian ID (encrypted), email, names, and Argon2id password hash.
No email verification or official identity verification is implemented.
Review privacy obligations and data retention before inviting external users.
Cookies require HTTPS. The old administrator stream is still available under
Admin stream; new accounts have profile and node preference only. They cannot
access the administrator stream, keys, preview or destinations. Do not treat
node preference as a bandwidth reservation or working multi-node scheduler.

In Servers, create one token per authorized VPS (including the current host
if desired). Enter the provider's actual per-direction bandwidth cap. On each
host with a trusted clone of this repo run:
```bash
bash scripts/install-node-agent.sh
```
Enter the central HTTPS URL, the actual host interface and the token shown once
by the admin. The agent reports total interface ingress/egress (including other
services), host CPU and RAM. It does not expose a listening port or run relays.
Use systemctl status d-restream-node and journalctl -u d-restream-node for
diagnostics. Remove a node to revoke its token. Five-second polling and a
20-second expiry prevent stale nodes from appearing available.

The updater runs account isolation and node API smoke tests in a disposable panel container using a temporary SQLite database before replacing the running services. A failing test stops the deployment. These tests are not a full streaming or security audit.

## v0.5.0 UI and calendar update

FA/EN authentication uses a responsive glass layout and lightweight CSS animation
with reduced-motion support. The shared design tokens are in static/portal.css.
Registration uses Jalali year/month/day for FA, Gregorian for EN. The server
validates and stores Gregorian ISO dates; existing SQLite rows need no migration.
Profile dates and node timestamps follow locale. Server cards show measured
bandwidth and utilization every five seconds; selection remains a preference
rather than a reservation or independent media allocation.

## v0.6.0 — account migration and branding

Run the usual `sg update` on your existing host. On first interactive
update, enter a NEW unique owner password twice in the hidden prompt. Owner
username is Darvish (case-insensitive). Until provisioning is completed, the
previous PANEL_PASSWORD is hashed into the owner account as a recovery path.
No shared default password is committed. Subsequent updates do not ask again.
If the prompt was skipped, run:

```bash
cd /opt/d-restream
docker compose -p d-restream exec panel python -c 'from app import connect; from portal import configure_owner; configure_owner(connect)'
```

All existing user rows keep their IDs, emails, birth dates, password hashes and
server preferences. Their assigned usernames are user_<old numeric ID>, which
the owner can communicate privately. Public registration cannot claim Darvish,
admin or the legacy user_<ID> namespace. Email is only for contact/support.
The national ID field is removed from the current database, forms and profile;
the migration enables SQLite secure_delete and truncates WAL after commit.
Old backups, snapshots and earlier exported files may still contain old data;
review retention and remove them securely when no longer needed. Migration
invalidates pre-v0.6 web sessions. Administrator streaming and node settings
are retained. Independent user broadcasting remains disabled.

## Cluster beta v0.7.0
Master retains existing administrator ingest. New relay nodes are separate. Public user allocations are sticky for 30 minutes idle; only authorized ready nodes are candidates. Each allocation conservatively reserves 26.4 Mbps and supports up to three allowlisted destinations. Actual provider bandwidth and bitrates are not guaranteed. Stop OBS before release. Legacy telemetry-only nodes are not eligible. No automatic migration of a live broadcast.


### Private Quick Install (new VPS)

On Ubuntu 22.04/24.04/26.04, run as root. The installer asks Master or Node, domain
and any necessary secret once. A DNS A record and accessible TCP 80 are required
before certificate issuance. For master allow HTTPS 443; node RTMPS uses TCP
11936. Do not proxy the node through an HTTP-only CDN. The master control
connection is HTTPS. The private repo never needs to become public.

```bash
read -rsp 'GitHub read-only token: ' DR_TOKEN; echo; tmp=$(mktemp); if printf 'header = "Authorization: Bearer %s"\n' "$DR_TOKEN" | curl -fsS --config - -H 'Accept: application/vnd.github.raw+json' 'https://api.github.com/repos/officialdarvish/D-Restream/contents/install.sh?ref=main' -o "$tmp"; then DR_TOKEN="$DR_TOKEN" bash "$tmp"; fi; rm -f "$tmp"; unset DR_TOKEN
```

Existing /opt/d-restream installs must update, not rerun setup. The current VPS
is adopted as master. Before inviting users, run the tests and verify the master
and a real node. On master, generate a one-use code:

```bash
sg update
sg enroll
```

Install the new VPS as Node. Enter its domain, master URL (the current site's
URL is the default) and the code, valid 15 minutes. Node identity is a unique
random token; only its hash is stored by master. TLS protects transport; no
private repo token is sent to master. The installer estimates capacity at up to
100 Mbps, not a provider-guaranteed capacity. Polling is every 5 seconds plus
request time; a stale node stops new publishing authorization and relays after
20 seconds. Existing OBS connections are not automatically migrated.

Node commands: `sg menu`, `sg update`, `sg status`. Menu has update, domain
change, status, resource load, active users, and revoke/remove. Domain change
interrupts streams. Removal revokes master credentials first, stops and removes
the node project and worker; shared Docker/Nginx/packages and old certificate
lineages are retained intentionally. Git credentials are stored outside the
repository in a root-only plaintext helper; rotate when expired. No public
unauthenticated install URL exists for this private repository.

Cluster streaming is a beta, currently supports up to 3 allowlisted YouTube,
Kick and Twitch targets per user. Administrator's legacy destination manager
is unchanged. Aparat, TeleLive, custom targets, per-user preview/FPS, hard
bandwidth enforcement and automatic failover require additional validation.
Do not expose to untrusted public users without integration/security testing.

The Servers page can issue the same single-use enrollment code as the master CLI. Node media control and RTSP reader access require derived local credentials in addition to loopback-only binding. Actual Internet bandwidth and full relay integration remain to be tested.

## v0.8.0 billing and master relay
Prices are integer tomans (250 means 250,000). Customers need an active subscription; existing unassigned subscriptions require purchase. Same-plan renewal extends expiry; cross-plan switching is blocked until expiry. Owner manually verifies payment and approves a top-up once. Domestic traffic catalog is visible but purchases are disabled pending metering. Master update attempts an isolated user relay on TCP 11937; allow this port in provider firewall and verify readiness. Existing nodes need sg update to support Gold/Platinum. Admin legacy ingest stays unchanged. Capacity estimates and actual end-to-end relay tests remain necessary.

## Telegram v0.8.1
Owner opens Bot settings, enters a BotFather token, HTTPS site URL, card number, cardholder and support handle, saves and links the owner Telegram account. Use a dedicated bot not used by D Bot. Token is encrypted in SQLite. Enable polling; no public webhook required. Card orders are only enabled after owner linkage. Verify bank receipt independently before approval. In-chat card payments default off; Telegram requires Stars for in-app digital services; use the web payment workflow and check Telegram terms before enabling. Traffic packages are still not sold until domestic metering is verified. Token rotation to a different bot requires resolving open orders and relinking accounts. Outbox is at-least-once; Telegram messages may repeat after a network interruption, but approval is transactional.

## Regional traffic v0.8.2
Foreign nodes (default) have no traffic quota, but require active subscription and capacity. Owner can set an idle node to Iran in Servers. New nodes ask location during enrollment. Update each worker before enabling Iran mode. Packages add decimal GB (1 GB = 1,000,000,000 bytes), consumed by measured inbound stream bytes on Iran nodes only, once per source session. Metering is sampled, not equivalent to provider network traffic; short sessions and final intervals may be missed. Do not treat it as precision billing until actual OBS integration tests. Iran purchases are gated on a ready metering-capable node. Static files are cached; authenticated pages and API remain no-store. Node dashboard refreshes every 10 seconds and pauses in hidden tabs.

Performance diagnostics: compare curl `time_starttransfer` with `Server-Timing: app;dur=...` (milliseconds) on the login page, and inspect Docker CPU/RAM. The header measures Flask processing only, not Nginx/TLS/network. No performance number is guaranteed without a live test. Private responses remain no-store.

## v0.8.4 visual update and Persian font
Superseded by v0.8.8: Noto variable WOFF2 fonts are bundled and the previous upload setting is retired. Auth tabs swap pre-rendered forms without page reload; direct URLs and server-side validation continue working.

## v0.8.5 direct checkout migration
New wallet top-ups, balance spending and wallet approval endpoints are retired. Plan and traffic orders use the existing direct card-transfer flow; approval activates the product once. Old wallet data is retained, read-only by application workflows, for manual reconciliation/refund of existing balances or unresolved payments. Never reset old balances as part of this update. Historical transactions remain visible. Customers use Account or their website order detail to resume a specific order in Telegram, not a standalone receipt menu. In-chat payments remain disabled by default; Telegram requires Stars for in-app digital services. Persian interface uses Latin digits while calendar remains Jalali. No change to worker or stream protocols.

## v0.8.6 Studio
Admins can grant 1–365 days to one customer, all active subscriptions or all customers. Existing plans are retained; expired plans restart from current time; users without a previous plan require an explicit fallback. Grants are audited and do not count as sales.

## v0.8.8 — final typography
Persian: Noto Sans Arabic; English: Noto Sans. Local variable WOFF2 (Arabic and Latin subsets) with SIL OFL 1.1 licenses and original Git blob SHAs in `static/fonts/manifest.json`. No Google Fonts runtime dependency, no font upload required. `static/typography.css` is the shared source of typography tokens, loaded last on auth and authenticated templates. Main title 28/700, page title 24/600, card heading 18/600, body 14/400, buttons/menu 14/500, captions 12/400, dashboard statistics 32/700; H4–H6 16/14/12 at 600. Legacy user-uploaded TTF is no longer served or used; its persistent file is not automatically deleted. RTL/LTR and Latin numerals remain unchanged. Third-party embedded chat and Telegram client fonts are controlled by their respective clients.

## v0.8.12 — shared relay sender (stage 1)
The legacy administrator ingest and allocated cluster ingests now use the same
FFmpeg sender implementation, explicit RTMPS CA verification, bounded read/write
timeouts and stalled-output restart. Only fixed diagnostic categories are logged;
stream keys and raw FFmpeg stderr are not logged. The admin status API exposes
a sanitized error category and retry state. Sending is not confirmation from the
platform. Existing OBS URLs, destination tables, platform permissions, quotas and
preview are unchanged. The two ingest ports and separate supervisors remain for
compatibility; the per-account ingest migration planned for v0.9.0 is not included.
Update each relay node using its existing updater to install relay_engine.py.
Run the Docker test gate and verify Kick with an authorized broadcast before rollout.


## v0.8.13 — RTMPS compatibility trial
The panel runtime moves from Debian 12 (Bookworm) to Debian 13 (Trixie), using
the distribution-maintained FFmpeg 7.1 series and CA bundle on ARM64 and AMD64.
Docker build checks the installed FFmpeg version output, RTMPS availability and
CA bundle. TLS verification remains enabled; there is no insecure fallback.
FFmpeg EOF/pull errors are classified as closed connections, not necessarily
certificate failures. Specific diagnostic categories survive generic follow-up
I/O errors. Existing keys, database, OBS settings, HLS and relay routes are
unchanged. Host-based cluster workers retain their installed FFmpeg version.
This is a compatibility trial, not proof of a Kick fix: verify with a valid
authorized stream key and H.264/AAC CBR, preferably 6000 kbps video and a
two-second keyframe interval. Back up first and update outside active broadcasts.


## v0.8.14 — Kick compatibility engine
Kick destinations automatically normalize official ingest URLs to RTMPS port
443 and /app, including previously saved root URLs at send time. For Kick only,
the shared sender encodes H.264 Main/yuv420p, at most 720p without upscaling,
30 fps, two-second GOP, 4500 kbps CBR (x264 VBV/HRD), AAC stereo 160 kbps/48 kHz
when audio is present. Other destinations and HLS retain stream copy. The
conservative profile is intended for small ARM64 hosts; encoding increases CPU
load per Kick output. No automatic quality fallback or guaranteed real-time
performance. Monitor CPU and frame progress; validate with a real Kick channel.
TLS verification, host restrictions for public accounts and subscription/traffic
limits remain unchanged. The worker must be updated on each relay host; its
FFmpeg must include libx264. The existing separate legacy and cluster ingest
ports remain unchanged. Source: https://help.kick.com/en/articles/7066931-how-to-stream-on-kick-com
and https://help.kick.com/en/articles/7135578-how-to-connect-your-kick-stream-to-restream-service


## v0.8.15 — account traffic analytics
The dashboard shows lifetime recorded ingress, aggregate egress, combined
recorded volume and a grouped daily chart of ten days ending on the selected
date. It refreshes every ten minutes; the date filter fetches immediately.
Day boundaries use Asia/Tehran; the input date is Gregorian, chart labels
follow the panel language. The admin/owner dashboard reports the shared legacy
admin stream, not the sum of all customers. Customers see only their own data.
Ingress uses existing MediaMTX cumulative samples (historical account totals
are preserved); egress uses cumulative FFmpeg muxed bytes for each output,
including the actual re-encoded Kick output and excluding HLS preview. This is
media volume, not exact network wire usage or platform-confirmed delivery.
Daily history and egress start with this update; earlier missing dates are
shown as unavailable, not fabricated. Missing counters, process shutdown or
unreachable nodes may cause undercount; retries are deduplicated and the
worker retry buffer is bounded and in-memory. Deltas are dated when received.
The existing Iran ingress quota/billing behavior is unchanged.
Update the master first and each remote relay worker to enable egress reporting.


## v0.8.16 — destination edit regression test
Update the administrator destination edit regression test to use official-format
Kick ingest fixtures, explicitly assert that invalid endpoints do not stop the
existing relay or change its target, and verify normalization and final usage
accounting when a valid replacement stops only the selected relay. Production
relay, billing and traffic-statistics behavior is unchanged.


## v0.8.17 — five customer platforms and adaptive Kick sender
Customer destination creation and editing now offer exactly Aparat, Kick,
YouTube, TeleLive and Twitch. Aparat accepts the official event ingest
rtmp://rtmp.cdn.asset.aparat.com:443/event. TeleLive accepts
rtmp://live.telelivee.ir/live and RTMPS on port 1936 at the same host/path.
Use the address and key issued by the platform; arbitrary targets, other
ports and private IP resolutions remain prohibited for customer workers.
Existing plan limits and billing behavior are unchanged.

Kick auto-normalizes the dashboard URL, encodes H.264 Main and AAC (when
audio is present), preserves input aspect ratio and caps frame rate at 30
without raising a lower source cadence. A two-second forced keyframe
interval applies even to 25 fps input. The default profile is at most
720p/4500 kbps CBR, with a recovery profile at most 480p/2500 kbps and a
faster encoder on sustained slow encoding, stalled output or connection
closure. Reconnection affects only that destination; the profile resets
when the stream ends or the destination is changed. This does not bypass
TLS verification, valid credentials or platform account requirements.
Other destinations retain stream copy.

Customer output status is refreshed every five seconds from authenticated
worker telemetry, scoped to the current account and assigned node. The
admin dashboard also shows the Kick profile. A sending status means FFmpeg
reports recent output progress; it is not confirmation from Kick's public
channel API. Set title and category in Kick's creator dashboard.
Update the master and all remote workers; older workers do not report
destination status. Verify the five platforms using authorized broadcasts.

References:
https://help.kick.com/en/articles/7066931-how-to-stream-on-kick-com
https://help.telelivee.ir/article/rtmps-secure-streaming
https://support.aparat.com/kb/articles/pdf/nginx


## v0.8.18 — Kick stream copy
Kick now uses the same FFmpeg stream-copy path as the other destinations
for administrators and cluster customers. Dedicated transcoding, video/audio
filters, bitrate and frame-rate caps in the output encoder, and automatic
quality fallback are removed. Original encoded video and audio are remuxed
to FLV for RTMPS without re-encoding; container timestamps and protocol
overhead may differ. OBS must produce a Kick-compatible stream.
The existing customer ingest bandwidth policy is unchanged.
Official Kick URL normalization, encrypted credentials, TLS certificate
verification, watchdog, retries, traffic accounting, all five customer
platforms and output health remain in place. Older workers may still
transcode until updated; legacy health reports are explicitly labeled.
Update master and remote workers, then verify actual broadcast reception.


## v0.8.19 — sidebar account card
A compact bilingual account card above sign-out displays the authenticated
username, actual email when present, role, current subscription, remaining
days and output entitlement. Owners and administrators see their actual
management role and the shared admin destination limit, not a fictional
paid subscription or expiry. The sidebar navigation, access controls,
language selector and CSRF-protected sign-out remain unchanged. The card
uses local SVG/CSS, logical RTL/LTR layout, keyboard focus styling and
scrollable navigation on shorter displays; no remote avatar or new
dependency is required. Account values are refreshed on page render.


## v0.8.20 — Precision interface
The approved dark navy/violet/cyan concept is implemented as a shared
authenticated-page design layer: page headers, navigation, spacing,
cards, controls, forms, tables, dialogs, status chips and responsive
layouts. The home dashboard adds a graphical welcome surface, a live
input/output summary, admin-only HLS preview, and per-destination cards.
Existing traffic history, date filter and 10-minute refresh are retained;
the chart uses two measured line series with gaps for unavailable dates.
Live status uses the existing role-scoped APIs, not sample statistics.
Customer dashboards do not expose the shared administrator preview or
stream credentials. No fake activity feed or unsupported quota metrics
are shown. Clock uses Tehran time and the panel language. The previous
account card, navigation order and authorization rules are preserved.
This is a common design layer and dashboard restructuring, not a rewrite
of every individual workflow. Browser and Docker verification is required.


## v0.8.21 — Graphical Polish
The shared authenticated layout no longer renders the workspace top bar,
clock or account shortcut. The page title stays accessible without taking
visual space; section headings, the sidebar and the mobile menu remain.
The obsolete clock script is removed. All authenticated pages receive
a coordinated navy/violet glass treatment, richer gradients, restrained
edge highlights, graphical icons, clearer status chips, consistent
surfaces, form controls and table styling. Existing account data,
traffic measurements, 10-minute chart refresh, streaming and authorization
behavior remain unchanged. No new dependency or fabricated metric.
Role/navigation tests check that the removed header does not return.


## v0.8.23 — Velocity UI
The subscription page uses a page-scoped visual layer.
Four original metallic vector tier emblems (128 × 128, about 1.5 KB each
uncompressed) are served locally. Pricing, 30-day terms, plan restrictions,
CSRF and order flow are unchanged.
Public CSS/JS/SVG are gzip-compressed once at container build; the server
negotiates encoding, varies cache responses and preserves private no-store.
The main dashboard loads HLS only when preview is available and the page
is visible; admin destinations do not download the unused player. Traffic
chart CSS is loaded only on home; the new visual CSS only on the subscription page.
Expensive backdrop blur is removed from common panel surfaces. No new
third-party dependency. Browser speed improvements are not measured yet;
verify in DevTools on the deployed server.


## v0.8.24 — subscription upgrades
Active members can upgrade to a higher output tier for the full current
catalog price difference (not prorated). The quote is stored on the order;
prices are determined server-side. On owner approval, remaining time is
preserved and exactly two bonus days are granted once. If approval occurs
after expiry and the original subscription is unchanged, the two bonus days
start at approval. A changed source subscription requires manual review.
Renewals retain their 30-day term. Lower tiers can be purchased after expiry;
no automatic downgrade or refund. Only one open plan order per customer is
allowed; existing historical orders remain available. Orders and journal
entries retain their existing plan classification for financial reports.


## v0.8.25 — node capacity fix
Admission now checks CPU/RAM pressure separately from the available network
budget. The existing 80% safety limit and conservative reservations are
unchanged. The API reports network headroom rather than subtracting CPU/RAM
percentages from bandwidth, and distinguishes actual saturation from
insufficient bandwidth for the requested plan. Removed the master/foreign/
unlimited subtitle; the metered Iran label remains for billing clarity.


## v0.8.26 — Ubuntu 26.04 LTS host support
The private Master/Node installer accepts Ubuntu Server 22.04 (jammy),
24.04 (noble) and 26.04 (resolute). Docker uses the official repository for
the actual Ubuntu release, not packages from a different release.
See https://docs.docker.com/engine/install/ubuntu/ and
https://documentation.ubuntu.com/release-notes/26.04/summary-for-lts-users/.
Host workers use the distro Python and FFmpeg packages, including the
Python 3.14 environment on Resolute. A runtime preflight checks Python,
Flask imports, source compilation, CA trust and required FFmpeg
RTMP/RTMPS/TLS/RTSP capabilities before creating or restarting the relay.
The relay detects old/new FFmpeg RTSP timeout and optional stats_period
flags once per process; secure stream-copy remains unchanged.
The node updater repairs missing distro dependencies without forcing a
Python replacement or pip installs into the system environment. The
main panel intentionally retains its existing Debian/Python 3.12 Docker
image and pinned MediaMTX image. Existing keys, database, domain, ports,
stream-copy behavior and enrollment protocol are unchanged.
Run the repeatable package/runtime check from a trusted development clone:

```bash
bash scripts/test-ubuntu-compat.sh 26.04
# Or check all three supported LTS package environments:
bash scripts/test-ubuntu-compat.sh
```

This isolated Docker smoke test is not a full VPS installation, systemd,
certificate issuance or OBS broadcast test. Those require a real Ubuntu
host and a dedicated test domain. No OS release upgrade is performed by
D Restream; back up existing installations before changing the host OS.


## v0.8.27 — ingress quota and localized notifications
Each customer plan includes decimal GB of OBS ingress, shared across all
nodes: Bronze 200, Silver 250, Gold 300, Platinum 350. Outbound copies
do not count against this allowance. Existing active subscriptions receive
their full allowance on first use after upgrading; historical bytes are
not retroactively charged. Renewal adds one full allowance and 30 days;
an upgrade adds the tier's quota difference and the existing two-day gift.
A new subscription after expiry starts a fresh allowance. Administrative
extensions of active subscriptions do not add quota. Existing Iran traffic
packages are preserved as a separate additional condition on Iran nodes.
Quota is measured by the existing authenticated cumulative MediaMTX
ingress samples; duplicate reports do not debit twice. At exhaustion the
master stops authorizing the stream on the next poll and prevents new
allocation. Sampling is not byte-exact: very short sessions, final bytes
between samples and temporary network failures can leave discrepancies.
The fixed worker 8.8 Mbps input rejection is removed. Capacity admission
still reserves bandwidth and keeps the 80% load threshold; providers, VPS
network and hardware remain physical constraints. Update every worker to
remove the old bitrate restriction. HTTP application errors now have
localized safe messages and status-preserving JSON; browser forms for
stream allocation/destinations and payment actions show in-page toasts.
Other HTTP navigation failures show a localized notification page.
Existing inline error notices also surface as toasts. External reverse
proxy errors are outside Flask's control.


## v0.8.28 — live node pressure and resilient startup
Node readiness waits for a successful, valid JSON response from the local
worker; connection refusal or empty JSON during systemd startup is not
reported as a Python traceback. The CLI uses the same safe status reader.
No enrollment reset is required for a node that has already joined.

New and idle relay nodes calibrate CPU, RAM, RX and TX baselines on valid
idle polls. For active broadcasts, each resource's pressure is its increase
above baseline divided by the remaining capacity at baseline, clamped to
0–100%. The node's pressure is the maximum of these four values. No fixed
8 Mbps reservation or allocation-only load is added. Real resource
saturation at 100% is still full, even when idle. Existing active nodes
without a baseline use measured raw load until they become idle. Host
CPU/RAM remain visible only to management. The baseline uses host-wide
measurements, not per-process attribution; other workloads during a
broadcast can also affect the pressure. Network capacity is the configured
node capacity, not an automatically measured internet speed.

A ready node is full at pressure >=80% and becomes available below 80%,
subject to normal online, maintenance, subscription, metering and assignment
requirements. The same metric drives API, allocation, and worker permission
for new publishers. Running streams are not revoked solely because of load.
Existing leases and quota rules remain intact. Polling means there is a
short reaction delay; simultaneous starts can temporarily exceed the limit.
Update master first, then all nodes. No reinstall or new token is required.


## v0.8.29 — master update regression fix
Synchronize the authentication and cache tests with the existing portal.css
revision 0828. Update the foreign-node traffic tests to require metering,
while preserving the absence of a separate Iran-package requirement.
The subscription ingress quota remains enforced on all nodes. No changes to
runtime admission, stream relay, stylesheet content, or database schema.
The updater still requires all tests to pass before deploying the panel.


## v0.8.30 — rank insignia and destination forms
Subscription art now uses original military-inspired shoulder insignia:
Bronze one chevron, Silver two, Gold three, Platinum four stars.
Local SVG assets are cache-busted; plan prices, quotas and upgrades are unchanged.
The administrator and customer add/edit forms share three aligned fields:
platform, server URL and stream key. Names are assigned by the selected
platform on creation and connection changes; submitted legacy name fields
are ignored. Existing stored names and encrypted targets are preserved on
no-op edits; lists distinguish repeated platforms by destination ID.
Connection validation, permissions, CSRF, capacity and relay isolation
remain unchanged. Existing secrets are never rendered into edit forms.


## v0.8.31 — precision notifications and Aparat ingest validation
Notifications share an isolated logical-direction grid with equal 36px icon
and close controls, a full-width message row, and mobile overflow handling.
Both AJAX and fallback error pages use the same visual hierarchy; the
administrator destination form also receives localized validation messages.
Aparat accepts the documented RTMP /event address on port 443, with optional
trailing slash, omitted port (normalized to 443), surrounding pasted spaces,
and the legacy exact rtmp.asset.aparat.com hostname. Safe single-segment
stream names accept additional URI punctuation, including token separators;
controls, path separators, fragments and unsafe percent escapes are rejected.
Only these exact hosts and RTMP port 443 are authorized; worker global-IP
validation remains enabled. Distinct server/key errors do not expose secrets.
See https://support.aparat.com/kb/articles/pdf/nginx for the documented URL.
The legacy hostname and expanded key syntax are compatibility allowances,
not verified live credentials. Update master and every worker.


## v0.8.32 — master test packaging hotfix
Include worker.py and node_agent.py in the panel image so the existing
Aparat worker-policy regression test imports the actual worker code.
Neither module starts its service on import; the panel entrypoint is
unchanged. All existing tests remain mandatory before deployment.
No database, relay, validation, or UI behavior changes in this hotfix.


## v0.8.33 — premium subscription rank artwork
The four approved military rank illustrations replace the SVGs on the
subscription cards. The original artwork is resized to centered 160px
transparent WebP assets (14,590 bytes total), preserving aspect ratio.
The artwork row has equal height and the URLs are cache-busted. Existing
SVGs remain available for compatibility. Prices, quotas, checkout and
relay services are unchanged. Only the master panel needs this update.


## v0.8.34 — premium store, receipt prompts and scoped traffic
Premium live HTML/CSS cards use the four approved local WebP badges,
color-themed metallic borders, real plan quotas and destination limits, and
centered current membership. No invented premium support or CPU priority.
The default Iran volume offers are no longer sold; administrators create
new packages with GB, toman price and selected enrolled nodes in /admin/traffic.
Disabling a package stops new sales, without changing paid grants. Each paid
package shares one balance across its snapshotted eligible nodes, not a
separate credit per node. Existing Iran credits and pending legacy orders
are preserved. The active plan's base allowance is consumed first (Iran nodes
retain the existing domestic-credit condition); matching extra traffic covers
the remainder. Active subscription is still required. Removing a node removes
its scope, not the remaining grant; if no eligible node remains contact support.
Web orders for linked users queue an order-specific Telegram payment message
with an explicit receipt button; only the linked account can attach the
receipt. Existing owner review and retry queue are retained. The Telegram
traffic menu links to the web catalog. Full end-to-end live Telegram and
Docker deployment tests must be confirmed on the master.


## v0.8.35 — portable static MIME types and release QA
Explicitly register WebP and WOFF2 MIME types, independent of OS MIME databases.
Keep the existing subscription artwork checks and add GET, HEAD, byte-range,
missing-file and security-header regression tests. No payment, quota or relay
behavior changes. The full suite remains a mandatory deployment gate.
Every change should be staged on a QA branch and pass the entire Docker
regression suite before promotion to main. Syntax checks and a clean image
build complement the suite; actual third-party stream and payment smoke tests
remain separate and must not be reported as passed without live verification.


## v0.8.36 — storefront alignment and Persian copy
The subscription introduction follows document direction; only the current
subscription rectangle is centered. Four cards use shared status, artwork,
quota, feature and action geometry; layout adapts to actual available width.
The shared ingress quota component shows used, remaining and total GB with
live percentage and accessible progress. Existing assets, prices, order
fields and quota policy are unchanged. Reviewed Persian UI copy across
customer and administrator views, including common dynamic labels.
Browser regression checks exercise every plan state in Persian and English
at desktop and mobile widths, in addition to the complete Docker suite.

### Relay network tuning and troubleshooting
On Linux hosts, the worker installer/update attempts BBR if the active default is CUBIC and the kernel supports BBR; it preserves other congestion-control algorithms. This affects new TCP connections host-wide, not just streaming. Unsupported kernels or denied sysctl writes do not block installation. The setting is runtime-only; a subsequent update reapplies it. To opt out, create `/etc/d-restream/disable-bbr` before updating and restore your former algorithm (e.g. `sysctl -w net.ipv4.tcp_congestion_control=cubic`). No changes to global IPv6, firewall, MTU, TLS verification, traffic quotas, or OBS bitrate are made.
Kick uses a bounded startup probe and adaptive reconnect delay after repeated short failures. All RTMP(S) streams still use stream copy and live FLV headers. These are compatibility improvements, not a guarantee of upstream acceptance. Telegram incident reports now include sanitized per-process TCP statistics (family, congestion-control algorithm, send queue, unsent bytes, cwnd, retransmissions, delivery rate and RTT) when available. They do not include IP addresses or stream keys.


### Retired audience integration
The chat/viewer monitoring feature and its private OBS links have been removed. The next master startup deletes its eight legacy database tables and associated operational events, including stored platform API credentials and cached chat. This migration is irreversible without a pre-update database backup; older backups and already-delivered log documents are not modified. Provider-side developer apps and webhook subscriptions are external to D Restream and may be removed manually if no longer used. Streaming destinations, OBS ingest, RTMP/RTMPS keys, billing and Telegram operations are unchanged.

### Platform chat (Kick and Twitch)
Paste a public `https://kick.com/popout/username/chat` or `https://www.twitch.tv/popout/username/chat` URL in Platform chat. Twitch uses a TLS IRC WebSocket with anonymous read-only guest access (not guaranteed by the official authenticated IRC documentation). The new private dock uses a fragment token and same-origin JSON POST, so normal HTTP access logs do not include the bearer token. No account credentials or official API keys are collected. The master resolves the public channel and negotiates its current public chat connection (Centrifugo or Pusher) through TLS using a short-lived guest token when needed; clients never contact Kick directly. This is an unofficial, read-only integration, not a generic web proxy. Upstream HTTP and protocol failures show the sanitized connection stage and code; no attempt is made to bypass Kick access restrictions. New messages are buffered in memory (100 per active channel), one socket per platform and slug, max 24 rooms, idle timeout 60 seconds, and max 3 links total per account. No historical archive, posting, viewer counts or Webhooks. Rotating or deleting a link revokes access. Live provider access must be verified on the master; upstream changes or blocking may prevent operation.

### Platform artwork
Official brand artwork is bundled locally for Kick, Twitch, Aparat, YouTube, TeleLive, Facebook and Telegram. See `static/platforms/manifest.json` for source URLs, original asset details and content hashes. The Kick and Twitch artwork was retrieved from copies of their published brand kits archived on Wikimedia Commons; Facebook is the direct Meta brand-resource image with blank canvas margin cropped, not a redrawn mark. No artwork is downloaded during install, update or browser rendering. Custom RTMP/RTMPS retains a neutral broadcast icon; platform logos identify the destination and do not imply endorsement.
