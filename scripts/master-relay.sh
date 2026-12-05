#!/usr/bin/env bash
# Independent public relay; never edit the existing admin ingest or Nginx.
set -Eeuo pipefail
umask 077
cd /opt/d-restream
domain=$(cat /etc/d-restream/domain 2>/dev/null || echo stream.botgiftshop.ir)
[[ "$domain" =~ ^[a-z0-9][a-z0-9.-]*\.[a-z]{2,63}$ && "$domain" != *..* ]] || exit 1
lineage=/etc/letsencrypt/live/$domain
[[ -s "$lineage/fullchain.pem" && -s "$lineage/privkey.pem" ]] || { echo "Master relay: TLS certificate unavailable"; exit 1; }
conf=/etc/d-restream-node/node.json
if [[ -s "$conf" ]]; then
 python3 - "$conf" "$domain" <<'PY'
import json,sys
with open(sys.argv[1]) as f: c=json.load(f)
if c.get("domain")!=sys.argv[2] or c.get("endpoint")!="https://"+sys.argv[2]:raise SystemExit("Existing node credentials do not match master domain")
PY
fi
if [[ ! -s "$conf" ]]; then
 for port in 11937 18554 19997 19090; do
  if ss -H -ltn "sport = :$port" | grep -q .; then echo "Master relay port $port occupied"; exit 1; fi
 done
fi
if ! command -v ffmpeg >/dev/null || ! /usr/bin/python3 -B -c 'import flask' >/dev/null 2>&1; then
 apt-get update -qq
 apt-get install -y --no-install-recommends ffmpeg python3-flask
fi
bash scripts/check-host.sh relay
install -d -m 0700 /etc/d-restream-node runtime/node
if [[ ! -s "$conf" ]]; then
 iface=$(ip -j route get 1.1.1.1 | python3 -c 'import sys,json;print(json.load(sys.stdin)[0]["dev"])')
 capacity=$(python3 - "$iface" <<'PY'
import sys
from pathlib import Path
try: speed=int((Path("/sys/class/net")/sys.argv[1]/"speed").read_text())
except (OSError,ValueError): speed=100
print(min(100,speed) if speed>0 else 100)
PY
)
 docker compose -p d-restream exec -T panel python -c 'from app import connect; from cluster import provision_master; import sys,json; print(json.dumps(dict(endpoint="https://"+sys.argv[1],domain=sys.argv[1],interface=sys.argv[2],capacity=int(sys.argv[3]),token=provision_master(connect,sys.argv[1],int(sys.argv[3])))))' "$domain" "$iface" "$capacity" > "$conf.tmp"
 chmod 0600 "$conf.tmp"
 mv "$conf.tmp" "$conf"
fi
# Reuse worker, but keep public relay on 11937, separate from legacy admin 11936.
bash scripts/node-media.sh "$domain" 11937
bash scripts/worker-service.sh
install -d -m 0755 /etc/letsencrypt/renewal-hooks/deploy
install -m 0700 scripts/master-renew.sh /etc/letsencrypt/renewal-hooks/deploy/d-restream-master-relay
echo "Master user relay configured: rtmps://$domain:11937/live"
echo "Provider firewall must allow TCP 11937. Check readiness in the dashboard."
