#!/usr/bin/env bash
set -Eeuo pipefail
domain=$1
port=${2:-11936}
[[ "$port" == 11936 || "$port" == 11937 ]] || exit 1
[[ "$domain" =~ ^[a-z0-9][a-z0-9.-]*\.[a-z]{2,63}$ && "$domain" != *..* ]] || exit 1
root=/opt/d-restream
install -d -m 0700 "$root/runtime/node"
lineage=/etc/letsencrypt/live/$domain
install -m 0600 "$lineage/privkey.pem" "$root/runtime/node/privkey.pem"
install -m 0644 "$lineage/fullchain.pem" "$root/runtime/node/fullchain.pem"
cat > "$root/runtime/node/mediamtx.yml" <<EOF
logLevel: warn
# Bounded packet buffer for short downstream stalls, without re-encoding.
writeQueueSize: 1024
authMethod: http
authHTTPAddress: http://127.0.0.1:19090/auth
authHTTPExclude: []
api: true
apiAddress: 127.0.0.1:19997
rtsp: true
rtspAddress: 127.0.0.1:18554
rtspTransports: [tcp]
rtmp: true
rtmpEncryption: strict
rtmpsAddress: :$port
rtmpServerCert: /config/fullchain.pem
rtmpServerKey: /config/privkey.pem
hls: false
webrtc: false
srt: false
moq: false
pathDefaults:
  overridePublisher: false
paths:
  "~^live/[A-Za-z0-9_-]{43}$":
    source: publisher
EOF
cat > "$root/runtime/node/compose.yaml" <<'EOF'
services:
  media:
    image: bluenviron/mediamtx:1.22.0
    command: ["/config/mediamtx.yml"]
    user: "0:0"
    network_mode: host
    restart: unless-stopped
    cap_drop: [ALL]
    security_opt: ["no-new-privileges:true"]
    volumes: ["./:/config:ro"]
    logging:
      options: {max-size: "10m", max-file: "2"}
EOF
docker compose -p d-restream-node -f "$root/runtime/node/compose.yaml" config --quiet
docker compose -p d-restream-node -f "$root/runtime/node/compose.yaml" up -d --force-recreate
