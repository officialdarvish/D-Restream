#!/usr/bin/env bash
# Enable authenticated direct RTMPS on a dedicated host port; no Nginx edits.
set -Eeuo pipefail
umask 077
[[ $EUID -eq 0 ]] || { echo "Run as root"; exit 1; }
cd "$(dirname "$(readlink -f "$0")")/.."
root=$PWD
# Preserve the actual ingest host; the public panel origin is not an ingest setting.
domain=${1:-}
if [[ -z "$domain" && -f compose.override.yaml ]]; then
  domain=$(sed -nE 's/^[[:space:]]*PUBLIC_INGEST_URL: "rtmps:\/\/([^:/]+):[0-9]+\/live"$/\1/p' compose.override.yaml | head -n1)
fi
if [[ -z "$domain" ]]; then domain=$(cat /etc/d-restream/domain 2>/dev/null || true); fi
[[ -n "$domain" ]] || { echo "Specify the existing or explicitly approved RTMPS host."; exit 1; }
existing_port=
if [[ -f compose.override.yaml ]]; then
  existing_port=$(sed -nE 's/^[[:space:]]*PUBLIC_INGEST_URL: "rtmps:\/\/[^:/]+:([0-9]+)\/live"$/\1/p' compose.override.yaml | head -n1)
fi
port=${2:-${existing_port:-11936}}
[[ "$domain" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*\.[a-zA-Z]{2,}$ && "$domain" != *..* ]] || { echo "Invalid domain"; exit 1; }
[[ "$port" =~ ^[1-9][0-9]{3,4}$ ]] && (( port >= 1024 && port <= 65535 && port != 11935 && port != 18080 )) || { echo "Invalid or reserved port"; exit 1; }
[[ -f .env && -f runtime/mediamtx.yml ]] || { echo "Run setup first"; exit 1; }
lineage="/etc/letsencrypt/live/$domain"
[[ -s "$lineage/fullchain.pem" && -s "$lineage/privkey.pem" ]] || { echo "Certificate not found: $lineage"; exit 1; }
openssl x509 -in "$lineage/fullchain.pem" -noout -checkend 0 >/dev/null
openssl x509 -in "$lineage/fullchain.pem" -noout -checkhost "$domain" | grep -q 'does match certificate'
override=compose.override.yaml
if [[ -e "$override" ]] && ! grep -Fxq '# Managed by D Restream enable-rtmps.sh' "$override"; then
  echo "Existing unmanaged Compose override; merge manually instead." >&2; exit 1
fi
if ss -H -ltn "sport = :$port" | grep -q .; then
  if ! docker ps --filter label=com.docker.compose.project=d-restream --filter label=com.docker.compose.service=media --format '{{.Ports}}' | grep -Fq ":$port->1936/tcp"; then
    echo "Port $port already occupied; choose a different port."; exit 1
  fi
fi
install -d -m 0700 runtime/tls
install -m 0600 "$lineage/fullchain.pem" runtime/tls/fullchain.pem
install -m 0600 "$lineage/privkey.pem" runtime/tls/privkey.pem
cat > "$override" <<EOF
# Managed by D Restream enable-rtmps.sh
services:
  media:
    environment:
      MTX_RTMPENCRYPTION: optional
      MTX_RTMPSADDRESS: ":1936"
      MTX_RTMPSERVERCERT: /tls/fullchain.pem
      MTX_RTMPSERVERKEY: /tls/privkey.pem
    ports:
      - "0.0.0.0:$port:1936/tcp"
    volumes:
      - ./runtime/tls:/tls:ro
  panel:
    environment:
      PUBLIC_INGEST_URL: "rtmps://$domain:$port/live"
EOF
docker compose -p d-restream config --quiet
docker compose -p d-restream up -d --build --wait --wait-timeout 60
hook=/etc/letsencrypt/renewal-hooks/deploy/d-restream-rtmps
install -d -m 0755 "$(dirname "$hook")"
cat > "$hook" <<EOF
#!/bin/sh
set -eu
[ "\${RENEWED_LINEAGE:-}" = "$lineage" ] || exit 0
cd "$root"
install -m 0600 "$lineage/fullchain.pem" runtime/tls/fullchain.pem
install -m 0600 "$lineage/privkey.pem" runtime/tls/privkey.pem
docker compose -p d-restream restart media
EOF
chmod 0700 "$hook"
echo "Direct OBS URL: rtmps://$domain:$port/live"
echo "Copy the Stream Key from the authenticated web panel."
echo "Allow TCP $port in the provider firewall if needed; DNS must point directly to the VPS."
echo "D Bot and Nginx were not changed."
