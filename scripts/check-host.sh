#!/usr/bin/env bash
# Read-only runtime preflight. Use the same distro Python as the systemd worker.
set -Eeuo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
mode=${1:-relay}
fail() { printf 'D Restream compatibility check: %s\n' "$*" >&2; exit 1; }
[[ "$mode" == base || "$mode" == relay || "$mode" == runtime ]] || fail "Expected base, relay or runtime"
# runtime is also usable in isolated Ubuntu package smoke tests.
if [[ "$mode" != runtime ]]; then
    command -v docker >/dev/null || fail "Missing Docker"
    docker compose version
fi
/usr/bin/python3 -B - <<'PY'
import ssl,sys
if sys.version_info < (3,10):
    raise SystemExit("Python 3.10 or later required")
ssl.create_default_context()
print("Host Python:",sys.version.split()[0], "|",ssl.OPENSSL_VERSION)
PY
test -s /etc/ssl/certs/ca-certificates.crt || fail "Missing CA bundle"
if [[ "$mode" == base ]]; then exit 0; fi
command -v ffmpeg >/dev/null || fail "Missing ffmpeg"
version=$(ffmpeg -version)
printf '%s\n' "$version" | sed -n '1p'
protocols=$(ffmpeg -hide_banner -protocols 2>&1)
for protocol in rtmp rtmps tls tcp; do
    grep -Eq "^[[:space:]]+$protocol[[:space:]]*$" <<< "$protocols" || fail "FFmpeg missing $protocol"
done
tls=$(ffmpeg -hide_banner -h protocol=tls 2>&1)
rtsp=$(ffmpeg -hide_banner -h demuxer=rtsp 2>&1)
grep -Eq '^[[:space:]]+-tls_verify[[:space:]]' <<< "$tls" || fail "FFmpeg lacks TLS verification"
grep -Eq '^[[:space:]]+-ca_file[[:space:]]' <<< "$tls" || fail "FFmpeg lacks CA file support"
grep -Eq '^[[:space:]]+-rtsp_transport[[:space:]]' <<< "$rtsp" || fail "FFmpeg lacks RTSP transport selection"
/usr/bin/python3 -B - <<'PY'
from pathlib import Path
import flask, worker, cluster, node_agent, relay_engine
for path in ("worker.py","cluster.py","node_agent.py","relay_engine.py","scripts/node-config.py","setup.py"):
    compile(Path(path).read_bytes(),path,"exec")
options=relay_engine.ffmpeg_runtime_options()
args=relay_engine.relay_command("rtsp://127.0.0.1:18554/live/test",
    "rtmps://abc.global-contribute.live-video.net:443/app/test-key",platform="kick",**options)
assert args[args.index("-c")+1]=="copy"
assert args[args.index("-tls_verify")+1]=="1"
assert args[args.index("-ca_file")+1]=="/etc/ssl/certs/ca-certificates.crt"
print("Host FFmpeg options:",options)
print("Host relay imports and secure stream-copy command: OK")
PY
echo "D Restream host relay preflight: OK"
