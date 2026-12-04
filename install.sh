#!/usr/bin/env bash
# Install or update D Restream from its private repository.
set +x
set -Eeuo pipefail
# Do not pass the GitHub token to child processes.
export -n DR_TOKEN
umask 077
[[ $EUID -eq 0 ]] || { echo "Run as root (sudo -i)." >&2; exit 1; }
[[ -r /etc/os-release ]] || exit 1
. /etc/os-release
[[ $ID == ubuntu && ( $VERSION_ID == 22.04 || $VERSION_ID == 24.04 ) ]] || { echo "Supported OS: Ubuntu 22.04 / 24.04" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y ca-certificates curl python3 tar
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu %s stable\n' "$(dpkg --print-architecture)" "$VERSION_CODENAME" > /etc/apt/sources.list.d/drestream-docker.list
  apt-get update -qq
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker
docker compose version
if [[ -z "${DR_TOKEN:-}" ]]; then
  read -rsp "GitHub fine-grained read-only token: " DR_TOKEN
  echo
fi
[[ "$DR_TOKEN" =~ ^[A-Za-z0-9_]+$ ]] || { echo "Invalid token format" >&2; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"; unset DR_TOKEN' EXIT
printf 'header = "Authorization: Bearer %s"\n' "$DR_TOKEN" | curl -fsSL --config - -H 'Accept: application/vnd.github+json' 'https://api.github.com/repos/officialdarvish/D-Restream/tarball/main' -o "$work/source.tar.gz"
unset DR_TOKEN
mkdir "$work/source"
tar --no-same-owner --no-same-permissions --strip-components=1 -xzf "$work/source.tar.gz" -C "$work/source"
root=/opt/d-restream
install -d -m 0700 "$root"
# Do not change any credentials on updates; refuse incomplete installations.
if [[ -e "$root/.env" || -e "$root/runtime/mediamtx.yml" ]]; then
  [[ -f "$root/.env" && -f "$root/runtime/mediamtx.yml" ]] || { echo "Incomplete config; restore .env and runtime/mediamtx.yml before updating." >&2; exit 1; }
fi
for name in app.py portal.py node_agent.py setup.py compose.yaml Dockerfile requirements.txt README.md CHANGELOG.md .dockerignore .gitignore install.sh; do
  install -m 0600 "$work/source/$name" "$root/$name"
done
cp -R "$work/source/templates" "$work/source/static" "$work/source/scripts" "$work/source/tests" "$root/"
cd "$root"
if [[ ! -e .env ]]; then
  python3 setup.py
fi
docker compose -p d-restream config --quiet
docker compose -p d-restream up -d --build
docker compose -p d-restream ps
printf '\nD Restream installed at %s\n' "$root"
printf 'Panel: http://127.0.0.1:8080 (SSH tunnel required)\n'
printf 'OBS: rtmp://127.0.0.1:1935/live (SSH tunnel required)\n'
printf 'Credentials: sudo cat /opt/d-restream/.env (keep private)\n'
