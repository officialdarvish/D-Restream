#!/usr/bin/env bash
set -Eeuo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
cli_dir=/usr/local/lib/d-restream-cli
bin_dir=/usr/local/bin
dest="$cli_dir/cli.sh"
install -d -m 0755 "$cli_dir" "$bin_dir"
tmp=$(mktemp "$cli_dir/.cli.XXXXXX")
trap 'rm -f -- "$tmp"' EXIT
install -m 0755 scripts/cli.sh "$tmp"
mv -fT -- "$tmp" "$dest"

link_command() {
    local target="$bin_dir/$1"
    if [[ -L "$target" && "$(readlink "$target")" == "$dest" ]]; then return 0; fi
    if [[ -e "$target" || -L "$target" ]]; then return 1; fi
    ln -sT -- "$dest" "$target"
}

# /usr/bin/sg is a system utility. Leave it intact; print our absolute path.
if link_command sg; then
    echo "Service Gaming CLI: $bin_dir/sg {menu|update|status|enroll|domains}"
elif link_command sg-service-gaming; then
    echo "Existing $bin_dir/sg preserved. Service Gaming CLI: $bin_dir/sg-service-gaming {menu|update|status|enroll|domains}"
else
    echo "Existing sg commands preserved; use $dest {menu|update|status|enroll|domains}." >&2
fi

# Keep the old upgrade entry point without replacing unrelated commands.
legacy="$bin_dir/d"
if [[ ! -L "$legacy" && -f "$legacy" ]] &&
    grep -Fq 'D RESTREAM QUICK UPDATE' "$legacy" &&
    grep -Fq '/opt/d-restream' "$legacy"; then
    cp -p -- "$legacy" "$cli_dir/legacy-d"
    tmp_link=$(mktemp -d "$bin_dir/.sg-link.XXXXXX")
    trap 'rm -f -- "$tmp" "$tmp_link/d"; rmdir -- "$tmp_link"' EXIT
    ln -s -- "$dest" "$tmp_link/d"
    mv -fT -- "$tmp_link/d" "$legacy"
fi
if ! link_command d && ! link_command d-restream; then
    echo "Existing d and d-restream commands preserved." >&2
fi
