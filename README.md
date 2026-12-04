# D Restream — v0.2.0

Private, self-hosted RTMP multistreaming for authorized broadcasting destinations.
پنل اختصاصی ری‌استریم؛ یک ورودی OBS و چند خروجی RTMP/RTMPS مستقل.

## Quick install (Ubuntu 22.04 / 24.04)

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

## Manual install on Ubuntu 22.04 / 24.04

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

For quick installations, run from /opt/d-restream; update using the Quick install command above. The git pull example applies only to manual clones.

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

Development version; not a production-certified release. Includes one OBS ingest,
encrypted destination URLs, persistent destinations, independent switches, retry supervision,
input status and output progress, and local comment suggestions. Live preview and sampled FPS/bitrate are included. Recording,
scheduled broadcasts, remote TLS provisioning, and comprehensive integration tests are pending.
Platform compatibility (Aparat, YouTube, Twitch, Kick) must be verified with authorized test channels.
