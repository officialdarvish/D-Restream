#!/usr/bin/env bash
set -Eeuo pipefail
cd /opt/d-restream
install -d -m 0755 /usr/local/lib/d-restream-worker
install -m 0644 worker.py node_agent.py cluster.py relay_engine.py /usr/local/lib/d-restream-worker/
cat > /etc/systemd/system/d-restream-worker.service <<'EOF'
[Unit]
Description=D Restream authorized relay worker
After=network-online.target docker.service
Wants=network-online.target
[Service]
Type=simple
DynamicUser=yes
LoadCredential=node.json:/etc/d-restream-node/node.json
ExecStart=/usr/bin/python3 /usr/local/lib/d-restream-worker/worker.py
Restart=always
RestartSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
KillMode=control-group
[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now d-restream-worker.service
systemctl restart d-restream-worker.service
