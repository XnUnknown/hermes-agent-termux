#!/data/data/com.termux/files/usr/bin/sh
# Exercise the installed Python gateway without loading a real profile or credentials.
set -eu
umask 077
: "${PREFIX:?Run this check in Termux}"
launcher="$PREFIX/bin/hermes"
port="${1:-18377}"
case "$port" in
    ''|*[!0-9]*|??????*) printf 'Expected a TCP port (1–65535)\n' >&2; exit 2 ;;
esac
if [ "$port" -lt 1 ] || [ "$port" -gt 65535 ]; then
    printf 'Expected a TCP port (1–65535)\n' >&2
    exit 2
fi
url="http://127.0.0.1:$port/health"
if curl --noproxy '*' --silent --max-time 1 --output /dev/null "$url"; then
    printf 'Loopback probe port %s is already in use\n' "$port" >&2
    exit 1
fi

profile=$(mktemp -d "$HOME/.hermes-gateway-probe.XXXXXX")
pid=
cleanup() {
    if [ -n "$pid" ]; then
        kill "$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
    fi
    rm -rf -- "$profile"
}
trap cleanup EXIT
trap 'exit 130' HUP INT TERM

run_hermes() {
    # Keep Termux's own exec integration (required by the Play build),
    # but never pass provider credentials or profile settings to the probe.
    env -i HOME="$HOME" PREFIX="$PREFIX" PATH="$PREFIX/bin:/system/bin" \
        LD_PRELOAD="${LD_PRELOAD:-}" TERMUX_VERSION="${TERMUX_VERSION:-}" \
        TERMUX_EXEC__PROC_SELF_EXE="${TERMUX_EXEC__PROC_SELF_EXE:-}" \
        HERMES_HOME="$profile" PYTHONPYCACHEPREFIX="$profile/pycache" "$launcher" "$@"
}
key=$(od -An -N32 -tx1 /dev/urandom | tr -d ' \n')
[ "${#key}" -eq 64 ] || { printf 'Could not generate a probe credential\n' >&2; exit 1; }
printf 'API_SERVER_KEY=%s\n' "$key" > "$profile/.env"
unset key
run_hermes config set platforms.api_server.enabled true
run_hermes config set platforms.api_server.extra.host 127.0.0.1
run_hermes config set platforms.api_server.extra.port "$port"

started=$(date +%s)
# Exec directly so cleanup signals the gateway, not a background shell function.
env -i HOME="$HOME" PREFIX="$PREFIX" PATH="$PREFIX/bin:/system/bin" \
    LD_PRELOAD="${LD_PRELOAD:-}" TERMUX_VERSION="${TERMUX_VERSION:-}" \
    TERMUX_EXEC__PROC_SELF_EXE="${TERMUX_EXEC__PROC_SELF_EXE:-}" \
    HERMES_HOME="$profile" PYTHONPYCACHEPREFIX="$profile/pycache" \
    "$launcher" gateway run -v > "$profile/probe.log" 2>&1 &
pid=$!
while [ "$(($(date +%s) - started))" -lt 150 ] && kill -0 "$pid" 2>/dev/null; do
    if health=$(curl --noproxy '*' -fsS --max-time 1 "$url" 2>/dev/null); then
        case "$health" in
            *'"status"'*'"ok"'*'"hermes-agent"'*)
                printf 'Gateway healthy after %ss: %s\n' "$(($(date +%s) - started))" "$health"
                exit 0
                ;;
        esac
    fi
    sleep 1
done
printf 'Gateway did not answer the loopback health check:\n' >&2
tail -n 35 "$profile/probe.log" >&2
exit 1
