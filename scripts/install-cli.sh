#!/usr/bin/env bash
set -Eeuo pipefail
cd /opt/d-restream
install -d -m 0755 /usr/local/lib/d-restream-cli
install -m 0755 scripts/cli.sh /usr/local/lib/d-restream-cli/cli.sh
target=/usr/local/bin/d
if [[ -e "$target" || -L "$target" ]]; then
    if [[ -L "$target" && "$(readlink "$target")" == /usr/local/lib/d-restream-cli/cli.sh ]]; then exit 0; fi
    if [[ -f "$target" ]] && grep -Fq 'D RESTREAM QUICK UPDATE' "$target" && grep -Fq '/opt/d-restream' "$target"; then
        cp -p "$target" /usr/local/lib/d-restream-cli/legacy-d
        rm "$target"
    else
        echo "Existing command d is not owned by D Restream; preserving it."
        ln -sfn /usr/local/lib/d-restream-cli/cli.sh /usr/local/bin/d-restream
        echo "Use d-restream restream menu instead."
        exit 0
    fi
fi
ln -s /usr/local/lib/d-restream-cli/cli.sh "$target"
