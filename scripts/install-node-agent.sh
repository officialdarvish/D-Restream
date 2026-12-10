#!/usr/bin/env bash
set +x
set -Eeuo pipefail
umask 077
[[ $EUID -eq 0 ]] || { echo "Run as root"; exit 1; }
cd "$(dirname "$(readlink -f "$0")")/.."
default_endpoint=$(python3 -c 'from branding import public_panel_url; print(public_panel_url())')
read -rp "Central HTTPS URL [$default_endpoint] (verify HTTPS first): " endpoint
endpoint=$(python3 -c 'from branding import validate_origin; import sys; print(validate_origin(sys.argv[1]))' "${endpoint:-$default_endpoint}")
read -rp 'Host network interface (e.g. eth0, ens3): ' iface
[[ "$iface" =~ ^[a-zA-Z0-9_.-]+$ && -d "/sys/class/net/$iface/statistics" && "$iface" != lo ]] || { echo "Invalid interface"; exit 1; }
read -rsp 'Node enrollment token: ' token; echo
[[ "$token" =~ ^[0-9]+\.[A-Za-z0-9_-]+$ ]] || { echo "Invalid token"; exit 1; }
[[ ! -e /etc/d-restream-node/node.json ]] || { echo "Existing node configuration; refusing to overwrite."; exit 1; }
install -d -m 0755 /usr/local/lib/d-restream
install -m 0644 node_agent.py /usr/local/lib/d-restream/node_agent.py
install -d -m 0700 /etc/d-restream-node
printf '%s\n%s\n%s\n' "$endpoint" "$iface" "$token" | python3 -c 'import json,sys; from pathlib import Path; a,b,c=sys.stdin.read().splitlines(); Path("/etc/d-restream-node/node.json").write_text(json.dumps(dict(endpoint=a,interface=b,token=c)))'
unset token
chmod 0600 /etc/d-restream-node/node.json
cat > /etc/systemd/system/d-restream-node.service <<'EOF'
[Unit]
Description=D Restream host telemetry
After=network-online.target
Wants=network-online.target
[Service]
Type=simple
DynamicUser=yes
LoadCredential=node.json:/etc/d-restream-node/node.json
ExecStart=/usr/bin/python3 /usr/local/lib/d-restream/node_agent.py
Restart=always
RestartSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable d-restream-node.service
systemctl restart d-restream-node.service
systemctl --no-pager status d-restream-node.service
