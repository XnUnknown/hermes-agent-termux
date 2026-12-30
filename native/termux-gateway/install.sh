#!/data/data/com.termux/files/usr/bin/sh
# Install only the already-built gateway binary; never invoke a compiler on-device.
set -eu
backend=auto
artifact=
while [ "$#" -gt 0 ]; do
    case "$1" in
        --backend=*) backend=${1#*=} ;;
        --artifact=*) artifact=${1#*=} ;;
        --help) printf 'Usage: sh install.sh [--backend=auto|native|python] [--artifact=PATH]\n'; exit 0 ;;
        *) printf 'Unsupported install option: %s\n' "$1" >&2; exit 2 ;;
    esac
    shift
done
termux=false
case "${PREFIX:-}" in
    */com.termux/files/usr) termux=true ;;
esac
if [ "$backend" = auto ]; then
    if "$termux"; then backend=native; else backend=python; fi
fi
case "$backend" in
    python)
        printf 'Python gateway selected. No files changed. Use the installed Hermes runtime: hermes gateway run\n'
        exit 0 ;;
    native) ;;
    *) printf 'Invalid backend: %s\n' "$backend" >&2; exit 2 ;;
esac
if ! "$termux" || [ "$(uname -m)" != aarch64 ]; then
    printf 'The native artifact requires standard Termux on Android ARM64.\n' >&2
    exit 2
fi
if [ -z "$artifact" ] || [ ! -f "$artifact" ]; then
    printf 'Provide the Windows-built Android artifact with --artifact=PATH.\n' >&2
    exit 2
fi
umask 077
dst=$PREFIX/bin/hermes-termux-gateway
tmp=$(mktemp "$PREFIX/bin/.hermes-termux-gateway.XXXXXX")
trap 'rm -f "$tmp"' EXIT
cp -- "$artifact" "$tmp"
chmod 700 "$tmp"
"$tmp" --version
if [ -e "$dst" ] || [ -L "$dst" ]; then
    if [ -L "$dst" ] || ! cmp -s "$tmp" "$dst"; then
        printf 'Will not replace a different existing gateway: %s\n' "$dst" >&2
        exit 1
    fi
else
    mv -n -- "$tmp" "$dst"
    if [ -e "$tmp" ]; then
        printf 'Gateway installation target appeared during installation.\n' >&2
        exit 1
    fi
fi
printf 'Native gateway installed: %s\n' "$dst"
if ! command -v hermes >/dev/null 2>&1; then
    printf 'The Hermes agent runtime is not installed yet; the gateway alone cannot answer messages.\n'
fi
