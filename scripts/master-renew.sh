#!/usr/bin/env bash
set -Eeuo pipefail
domain=$(python3 -c 'import json;print(json.load(open("/etc/d-restream-node/node.json"))["domain"])')
[[ "${RENEWED_LINEAGE:-}" == "/etc/letsencrypt/live/$domain" ]] || exit 0
bash /opt/d-restream/scripts/node-media.sh "$domain" 11937
