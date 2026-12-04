# D Restream — v0.1.0

Private, self-hosted RTMP multistreaming for authorized broadcasting destinations.
پنل اختصاصی ری‌استریم؛ یک ورودی OBS و چند خروجی RTMP/RTMPS مستقل.

## Install on Ubuntu 22.04 / 24.04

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

## Operations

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

Initial development version; not a production-certified release. Includes one OBS ingest,
encrypted destination URLs, persistent destinations, independent switches, retry supervision,
input status and output progress, and local comment suggestions. Preview, recording,
scheduled broadcasts, remote TLS provisioning, and comprehensive integration tests are pending.
Platform compatibility (Aparat, YouTube, Twitch, Kick) must be verified with authorized test channels.
