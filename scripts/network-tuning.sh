#!/usr/bin/env bash
# Optional host TCP congestion control. No global IPv6, MTU or firewall changes.
set -u
if [[ -e /etc/d-restream/disable-bbr ]]; then
    echo "D Restream TCP tuning disabled by administrator."
    exit 0
fi
current=$(sysctl -n net.ipv4.tcp_congestion_control 2>/dev/null) || exit 0
case "$current" in
    bbr) echo "D Restream TCP: BBR already active."; exit 0;;
    cubic) ;;
    *) echo "D Restream TCP: preserving existing congestion control ($current)."; exit 0;;
esac
modprobe tcp_bbr >/dev/null 2>&1 || true
available=$(sysctl -n net.ipv4.tcp_available_congestion_control 2>/dev/null) || exit 0
if [[ " $available " != *" bbr "* ]]; then
    echo "D Restream TCP: BBR unavailable; retaining CUBIC."
    exit 0
fi
if sysctl -w net.ipv4.tcp_congestion_control=bbr >/dev/null 2>&1; then
    echo "D Restream TCP: BBR enabled for new host TCP connections (runtime)."
else
    echo "D Restream TCP: BBR could not be enabled; retaining existing settings."
fi
