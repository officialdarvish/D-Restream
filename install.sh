#!/usr/bin/env bash
# Private-repository interactive Master / Node installer.
set +x
set -Eeuo pipefail
umask 077
export -n DR_TOKEN
[[ $EUID -eq 0 ]] || { echo "Run as root"; exit 1; }
[[ -t 0 ]] || { echo "Interactive terminal required"; exit 1; }
. /etc/os-release
[[ $ID == ubuntu ]] || { echo "Ubuntu Server 22.04, 24.04 or 26.04 LTS required"; exit 1; }
case "$VERSION_ID" in
    22.04) docker_suite=jammy;;
    24.04) docker_suite=noble;;
    26.04) docker_suite=resolute;;
    *) echo "Ubuntu Server 22.04, 24.04 or 26.04 LTS required"; exit 1;;
esac
[[ "${VERSION_CODENAME:-}" == "$docker_suite" ]] || { echo "Unexpected Ubuntu release codename"; exit 1; }
root=/opt/d-restream
if [[ -e "$root" ]]; then
    echo "Existing installation found. Use sg update (or your existing update command if sg is not installed yet); do not reinstall."
    exit 1
fi
printf '\nSERVICE GAMING SETUP\n1) Master (management website)\n2) Node (relay server)\n'
read -rp 'Select role [1/2]: ' choice
case "$choice" in 1) role=master;; 2) role=node;; *) exit 1;; esac
read -rp 'Domain (DNS A record must point here): ' domain
[[ "$domain" =~ ^[a-z0-9][a-z0-9.-]*\.[a-z]{2,63}$ && "$domain" != *..* ]] || { echo "Invalid domain"; exit 1; }
if [[ "$role" == master ]]; then ports=(18080 11935); else ports=(11936 18554 19997 19090); fi
for port in "${ports[@]}"; do
    if ss -H -ltn "sport = :$port" | grep -q .; then echo "Port $port already occupied; aborting."; exit 1; fi
done
if [[ -z "${DR_TOKEN:-}" ]]; then read -rsp 'GitHub read-only token: ' DR_TOKEN; echo; fi
[[ "$DR_TOKEN" =~ ^[A-Za-z0-9_]+$ ]] || exit 1
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y ca-certificates curl git python3 nginx certbot openssl iproute2 ffmpeg python3-flask
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
    # Do not replace an existing Ubuntu-packaged Docker daemon.
    if dpkg-query -W -f='${db:Status-Status}' docker.io 2>/dev/null | grep -Fxq installed; then
        apt-get install -y docker-compose-v2
    else
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/drestream-docker.asc
    chmod a+r /etc/apt/keyrings/drestream-docker.asc
    printf 'deb [arch=%s signed-by=/etc/apt/keyrings/drestream-docker.asc] https://download.docker.com/linux/ubuntu %s stable\n' "$(dpkg --print-architecture)" "$docker_suite" > /etc/apt/sources.list.d/drestream-docker.list
    apt-get update -qq
    apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    fi
fi
docker compose version
systemctl enable --now docker
systemctl enable --now nginx
install -d -m 0700 /root/.config/d-restream
touch /root/.config/d-restream/git-credentials
chmod 0600 /root/.config/d-restream/git-credentials
helper='store --file /root/.config/d-restream/git-credentials'
printf 'protocol=https\nhost=github.com\npath=officialdarvish/D-Restream.git\nusername=officialdarvish\npassword=%s\n\n' "$DR_TOKEN" | git -c credential.helper= -c "credential.helper=$helper" -c credential.useHttpPath=true credential approve
unset DR_TOKEN
GIT_TERMINAL_PROMPT=0 git -c credential.helper= -c "credential.helper=$helper" -c credential.useHttpPath=true clone https://github.com/officialdarvish/D-Restream.git "$root"
cd "$root"
chmod 0700 "$root"
bash scripts/check-host.sh relay
git config --local --add credential.helper ''
git config --local --add credential.helper "$helper"
git config --local credential.useHttpPath true
install -d -m 0700 /etc/d-restream
printf '%s\n' "$role" > /etc/d-restream/role
printf '%s\n' "$domain" > /etc/d-restream/domain
if [[ "$role" == master ]]; then
    PUBLIC_PANEL_URL="https://$domain" /usr/bin/python3 setup.py
    sed -i 's/127.0.0.1:8080:8080/127.0.0.1:18080:8080/;s/127.0.0.1:1935:1935/127.0.0.1:11935:1935/' compose.yaml
    docker compose -p d-restream config --quiet
    docker compose -p d-restream build
    docker compose -p d-restream run --rm --no-deps -T panel python -m unittest discover -s /app/tests -v
    docker compose -p d-restream up -d --wait --wait-timeout 90
    docker compose -p d-restream exec panel python -c 'from app import connect; from portal import configure_owner; configure_owner(connect,rename=True)'
    bash scripts/domain-ssl.sh "$domain" master
    if ! bash scripts/master-relay.sh; then echo "WARNING: Master relay setup failed; check logs." >&2; fi
    bash scripts/install-cli.sh
    echo "Master installed: https://$domain/"
    echo "To enroll a node, run the enroll action with the management command shown above."
else
    bash scripts/domain-ssl.sh "$domain" node
    PYTHONPATH="$root" /usr/bin/python3 scripts/node-config.py enroll "$domain"
    bash scripts/node-media.sh "$domain"
    bash scripts/worker-service.sh
    install -m 0700 scripts/node-renew.sh /etc/letsencrypt/renewal-hooks/deploy/d-restream-node
    bash scripts/install-cli.sh
    for attempt in $(seq 1 12); do
        if bash scripts/node-status.sh ready; then
            echo "Node installed and connected to master: rtmps://$domain:11936/live"
            echo "Allow TCP 11936 in the provider firewall. Check the master dashboard."
            exit 0
        fi
        sleep 5
    done
    echo "Node installed but readiness not confirmed. Run the status action with the management command shown above." >&2
    systemctl --no-pager is-active d-restream-worker.service || true
    echo "Inspect worker: journalctl -u d-restream-worker.service -n 50 --no-pager" >&2
    exit 1
fi
