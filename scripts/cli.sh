#!/usr/bin/env bash
set +x
set -Eeuo pipefail
usage() {
    echo 'Usage: sg {menu|update|status|enroll|domains [command]}'
}
case "${0##*/}" in
    d|d-restream)
        [[ "${1:-}" == restream ]] || { usage >&2; exit 1; }
        shift
        ;;
esac
action="${1:-menu}"
if [[ "$action" != domains ]] && (( $# > 1 )); then usage >&2; exit 1; fi
case "$action" in
    -h|--help|help) usage; exit 0;;
    menu|update|status|enroll|domains) ;;
    *) usage >&2; exit 1;;
esac
[[ $EUID -eq 0 ]] || { echo "Run as root: sudo sg $action"; exit 1; }
cd /opt/d-restream
role=master
if [[ -e /etc/d-restream/role ]]; then role=$(cat /etc/d-restream/role); fi
case "$role" in master|node) ;; *) echo "Invalid Service Gaming role; refusing to run." >&2; exit 1;; esac
update() {
    GIT_TERMINAL_PROMPT=0 git pull --ff-only origin main
    if [[ "$role" == node ]]; then
        domain=$(python3 -c 'import json;print(json.load(open("/etc/d-restream-node/node.json"))["domain"])')
        if ! command -v ffmpeg >/dev/null || ! /usr/bin/python3 -B -c 'import flask' >/dev/null 2>&1; then
            apt-get update -qq
            apt-get install -y --no-install-recommends ffmpeg python3-flask ca-certificates
        fi
        bash scripts/check-host.sh relay
        bash scripts/node-media.sh "$domain"
        bash scripts/worker-service.sh
        install -m 0700 scripts/node-renew.sh /etc/letsencrypt/renewal-hooks/deploy/d-restream-node
        bash scripts/install-cli.sh
    else
        bash scripts/update.sh
    fi
}
enroll() {
    [[ "$role" == master ]] || { echo "Generate enrollment codes on the master."; return 1; }
    docker compose -p d-restream exec -T panel python -c 'from app import connect; from cluster import issue_code; print(issue_code(connect))'
    echo "Single-use code, expires in 15 minutes. Enter only into your trusted node installer."
}
status() {
    if [[ "$role" == node ]]; then
        systemctl --no-pager is-active d-restream-worker.service || true
        docker compose -p d-restream-node -f runtime/node/compose.yaml ps
        bash scripts/node-status.sh status || true
    else docker compose -p d-restream ps; fi
}
change_domain() {
    [[ "$role" == node ]] || { echo "Master domain changes require a separate migration."; return 1; }
    old=$(python3 -c 'import json;print(json.load(open("/etc/d-restream-node/node.json"))["domain"])')
    read -rp 'New domain (DNS ready): ' domain
    [[ "$domain" != "$old" ]] || return 0
    bash scripts/domain-ssl.sh "$domain" node
    systemctl stop d-restream-worker.service
    if ! PYTHONPATH=/opt/d-restream python3 scripts/node-config.py domain "$domain"; then
        systemctl start d-restream-worker.service; return 1
    fi
    bash scripts/node-media.sh "$domain"
    systemctl start d-restream-worker.service
    printf '%s\n' "$domain" > /etc/d-restream/domain
    oldconf="/etc/nginx/sites-available/d-restream-node-$old.conf"
    if [[ -f "$oldconf" ]] && grep -Fxq '# Managed by D Restream' "$oldconf"; then
        rm -f "/etc/nginx/sites-enabled/$(basename "$oldconf")" "$oldconf"
        nginx -t && systemctl reload nginx
    fi
    echo "Updated: rtmps://$domain:11936/live. OBS users must use the new URL."
}
remove_node() {
    [[ "$role" == node ]] || return 1
    read -rp 'Type REMOVE to revoke and remove this node (stops all its streams): ' answer
    [[ "$answer" == REMOVE ]] || return 0
    domain=$(python3 -c 'import json;print(json.load(open("/etc/d-restream-node/node.json"))["domain"])')
    # Revoke first. If master is unavailable, stop and retain config for retry.
    if ! PYTHONPATH=/opt/d-restream python3 scripts/node-config.py remove; then
        systemctl stop d-restream-worker.service || true
        docker compose -p d-restream-node -f runtime/node/compose.yaml down || true
        echo "Master revocation failed. Node stopped; retry removal when master is reachable."
        return 1
    fi
    systemctl disable --now d-restream-worker.service
    docker compose -p d-restream-node -f runtime/node/compose.yaml down
    rm -f /etc/systemd/system/d-restream-worker.service /etc/letsencrypt/renewal-hooks/deploy/d-restream-node
    systemctl daemon-reload
    conf="/etc/nginx/sites-available/d-restream-node-$domain.conf"
    if [[ -f "$conf" ]] && grep -Fxq '# Managed by D Restream' "$conf"; then
        rm -f "/etc/nginx/sites-enabled/$(basename "$conf")" "$conf"
        nginx -t && systemctl reload nginx
    fi
    git credential reject <<'EOF'
protocol=https
host=github.com
path=officialdarvish/D-Restream.git
username=officialdarvish

EOF
    cd /
    rm -rf /opt/d-restream /etc/d-restream-node /etc/d-restream /usr/local/lib/d-restream-worker
    for cmd in /usr/local/bin/sg /usr/local/bin/sg-service-gaming /usr/local/bin/d /usr/local/bin/d-restream; do
        if [[ -L "$cmd" && "$(readlink "$cmd")" == /usr/local/lib/d-restream-cli/cli.sh ]]; then rm -f "$cmd"; fi
    done
    rm -rf /usr/local/lib/d-restream-cli
    echo "Node revoked and local project removed. Shared packages and certificate lineage retained."
    exit 0
}
domains() {
    /usr/bin/python3 -B scripts/domains.py "$role" "$@"
}
case "$action" in
domains) shift; domains "$@";;
update) update;;
enroll) enroll;;
status) status;;
menu)
    while true; do
        printf '\nSERVICE GAMING CENTER · %s\n1) Update\n' "$role"
        if [[ "$role" == node ]]; then
            printf '2) Change domain\n3) Node status\n4) Network / CPU / RAM load\n5) Connected users\n6) Remove node\n7) Domain management\n0) Exit\n'
            read -rp 'Select: ' choice
            case "$choice" in
                1) update;; 2) change_domain;; 3) status;;
                4) bash scripts/node-status.sh load || true;;
                5) bash scripts/node-status.sh users || true;;
                6) remove_node;; 7) domains || true;; 0) exit 0;; *) echo "Invalid selection";;
            esac
        else
            printf '2) Generate node enrollment code\n3) Master status\n4) Domain management\n0) Exit\n'
            read -rp 'Select: ' choice
            case "$choice" in 1) update;; 2) enroll;; 3) status;; 4) domains || true;; 0) exit 0;; *) echo "Invalid selection";; esac
        fi
    done;;
*) usage >&2; exit 1;;
esac
