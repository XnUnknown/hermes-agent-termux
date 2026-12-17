#!/usr/bin/env bash
# Verify and install the fork's prebuilt native Termux package; never compile on the device.
set -euo pipefail
umask 077

fail() { printf 'Hermes Termux: %s\n' "$*" >&2; exit 1; }
service=false
while [ "$#" -gt 0 ]; do
    case "$1" in
        --install-gateway-service) service=true ;;
        --no-gateway-service) service=false ;;
        --non-interactive) ;;
        *) fail "unsupported native installer option: $1" ;;
    esac
    shift
done

prefix=/data/data/com.termux/files/usr
[ "${PREFIX:-}" = "$prefix" ] || fail 'run inside the standard Termux app, not proot or shared storage.'
for tool in dpkg dpkg-query apt-get curl sha256sum; do
    command -v "$tool" >/dev/null || fail "missing $tool; update the Termux base packages first."
done
[ "$(dpkg --print-architecture)" = aarch64 ] || fail 'this native package currently supports ARM64 (aarch64) only.'
[ "$(/system/bin/getprop ro.build.version.sdk)" -ge 24 ] || fail 'Android API 24 or higher is required.'

version='0.23.6~canary.20261204T064749Z-1+termux.1'
asset='hermes-agent-termux_0.23.6-1_aarch64.deb'
sha='d828a6c17d1e683dd653fb5c8147ac39b27332dbd9a3ccca3e0ae88496488914'
url="https://github.com/XnUnknown/hermes-agent-termux/releases/download/termux-v0.23.6-1/$asset"
installed=$(dpkg-query -W -f='${Status} ${Version}' hermes-agent 2>/dev/null || true)
if [ "$installed" != "install ok installed $version" ]; then
    if [ -n "$installed" ] || [ -e "$prefix/bin/hermes" ] || [ -L "$prefix/bin/hermes" ]; then
        fail 'another Hermes install is present; this installer will not replace it. Back up and review the migration notes first.'
    fi
    stage=$(mktemp -d "$HOME/.hermes-native-install.XXXXXX")
    trap 'rm -f -- "$stage/$asset"; rmdir -- "$stage"' EXIT
    curl --proto '=https' --proto-redir '=https' --tlsv1.2 --fail --silent --show-error --location \
        --connect-timeout 15 --retry 2 --output "$stage/$asset" "$url"
    printf '%s  %s\n' "$sha" "$stage/$asset" | sha256sum -c -
    apt-get update
    apt-get install --no-remove --no-install-recommends -y "$stage/$asset"
fi
[ "$(dpkg-query -W -f='${Status} ${Version}' hermes-agent)" = "install ok installed $version" ] || fail 'package readback did not match.'
"$prefix/bin/hermes" --version
if [ "$service" = true ]; then
    "$prefix/bin/hermes" gateway install
fi
printf '\nNext: hermes setup, then hermes gateway run (foreground) or hermes gateway install (background).\n'
