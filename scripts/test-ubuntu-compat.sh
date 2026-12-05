#!/usr/bin/env bash
# Package-level compatibility smoke tests; no project credentials or volumes mounted.
set -Eeuo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
if [[ $# -eq 0 ]]; then set -- 22.04 24.04 26.04; fi
for release in "$@"; do
    case "$release" in 22.04|24.04|26.04) ;; *) echo "Unsupported release: $release" >&2; exit 1;; esac
    echo "Testing Ubuntu $release native runtime"
    tar -c scripts/check-host.sh scripts/node-config.py setup.py worker.py cluster.py node_agent.py relay_engine.py diagnostics.py tests/test_cluster.py tests/test_relay_engine.py |
      docker run --rm -i "ubuntu:$release" bash -ec '
        export DEBIAN_FRONTEND=noninteractive
        mkdir -p /src
        tar -x -C /src
        apt-get update -qq
        apt-get install -y --no-install-recommends python3 python3-flask ffmpeg ca-certificates
        cd /src
        bash scripts/check-host.sh runtime
        python3 -B -m unittest discover -s tests -p test_cluster.py -v
        python3 -B -m unittest discover -s tests -p test_relay_engine.py -v
        ffmpeg -nostdin -v error -f lavfi -i color=size=160x90:rate=25 -f lavfi -i anullsrc=r=48000:cl=stereo -t 1 -c:v libx264 -pix_fmt yuv420p -c:a aac /tmp/input.mp4
        ffmpeg -nostdin -v error -i /tmp/input.mp4 -map 0:v:0 -map 0:a:0 -c copy -f flv /tmp/output.flv
        codecs=$(ffprobe -v error -show_entries stream=codec_name -of csv=p=0 /tmp/output.flv)
        printf "%s\n" "$codecs"
        grep -Fxq h264 <<< "$codecs"
        grep -Fxq aac <<< "$codecs"
      '
done
