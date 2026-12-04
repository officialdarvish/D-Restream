#!/usr/bin/env bash
# Rebuild the checked-out revision without resetting local settings or other stacks.
set -Eeuo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
[[ -f .env && -f runtime/mediamtx.yml ]] || { echo "Missing existing installation configuration; aborting." >&2; exit 1; }
command -v docker >/dev/null
docker compose version >/dev/null
docker compose -p d-restream config --quiet
echo "Building D Restream revision $(git rev-parse --short HEAD)"
docker compose -p d-restream build
docker compose -p d-restream run --rm --no-deps -T -e PYTHONDONTWRITEBYTECODE=1 panel python -m unittest discover -s /app/tests -v
docker compose -p d-restream up -d --wait --wait-timeout 90
docker compose -p d-restream ps
if [[ -t 0 && -t 1 ]]; then
  docker compose -p d-restream exec panel python -c 'from app import connect; from portal import configure_owner; configure_owner(connect)'
else
  echo "If this is your first v0.6 update, configure Darvish interactively using the README command."
fi
install -d -m 0700 /etc/d-restream
if [[ ! -e /etc/d-restream/role ]]; then printf "master\n" > /etc/d-restream/role; fi
bash scripts/install-cli.sh
if ! bash scripts/master-relay.sh; then echo "WARNING: Master relay not ready. Existing panel remains available; check certificate, ports and worker logs." >&2; fi
echo "Update applied. Verify web panel and OBS before broadcasting."
