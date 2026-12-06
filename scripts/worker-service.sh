#!/usr/bin/env bash
set -Eeuo pipefail
cd /opt/d-restream
install -d -m 0755 /usr/local/lib/d-restream-worker
install -m 0644 worker.py node_agent.py cluster.py relay_engine.py diagnostics.py /usr/local/lib/d-restream-worker/
# Smoke-test the exact installed host bundle without panel-only site packages.
# Fail before restarting the running worker if imports are broken.
/usr/bin/python3 -B -S -c 'import sys; sys.path.insert(0,"/usr/local/lib/d-restream-worker"); import worker; print("Worker runtime imports OK")'
cat > /etc/systemd/system/d-restream-worker.service <<'EOF'
[Unit]
Description=D Restream authorized relay worker
After=network-online.target docker.service
Wants=network-online.target
[Service]
Type=simple
DynamicUser=yes
StateDirectory=d-restream-worker
StateDirectoryMode=0700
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
bash scripts/network-tuning.sh || echo "WARNING: optional TCP tuning unavailable; continuing with existing network settings." >&2
systemctl daemon-reload
systemctl enable --now d-restream-worker.service
systemctl restart d-restream-worker.service
