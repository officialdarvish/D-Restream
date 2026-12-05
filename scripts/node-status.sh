#!/usr/bin/env bash
# Query the local worker; an unavailable/starting worker is not JSON.
set -Eeuo pipefail
mode=${1:-status}
case "$mode" in ready|status|load|users) ;; *) exit 2;; esac
if ! payload=$(curl --silent --fail --connect-timeout 2 --max-time 4 http://127.0.0.1:19090/status); then
    [[ "$mode" == ready ]] || echo "Worker status is temporarily unavailable; check systemctl status d-restream-worker." >&2
    exit 1
fi
printf '%s' "$payload" | /usr/bin/python3 -c '
import json,sys
mode=sys.argv[1]
try:
    d=json.load(sys.stdin)
    if not isinstance(d,dict):raise ValueError()
except (ValueError,TypeError):
    if mode!="ready":print("Worker returned an invalid status response.",file=sys.stderr)
    sys.exit(1)
if mode=="ready":
    sys.exit(0 if d.get("ready") is True and d.get("master_connected") is True else 1)
if mode=="users":d=d.get("users",[])
elif mode=="load":
    d={k:v for k,v in d.items() if k!="users"}
print(json.dumps(d,indent=2,ensure_ascii=False))
' "$mode"
