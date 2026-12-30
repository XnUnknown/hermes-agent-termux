#!/usr/bin/env bash
# Build the Android ARM64 gateway on a Windows PC; the phone needs no compiler.
set -euo pipefail
if [[ $# != 1 ]]; then
  printf 'Usage: bash %s <Android NDK root>\n' "$0" >&2
  exit 2
fi
ndk=$(cd -- "$1" && pwd)
root=$(cd -- "$(dirname -- "$0")" && pwd)
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) host=windows-x86_64 ;;
  *) printf 'This build helper is for Windows Git Bash.\n' >&2; exit 2 ;;
esac
bin=$(cygpath -am "$ndk/toolchains/llvm/prebuilt/$host/bin")
if [[ ! -f "$bin/aarch64-linux-android24-clang.cmd" || ! -f "$bin/llvm-ar.exe" ]]; then
  printf 'Android NDK compiler not found under %s\n' "$bin" >&2
  exit 2
fi
export CARGO_TARGET_AARCH64_LINUX_ANDROID_LINKER="$bin/aarch64-linux-android24-clang.cmd"
export CC_aarch64_linux_android="$bin/clang.exe"
export AR_aarch64_linux_android="$bin/llvm-ar.exe"
export CFLAGS_aarch64_linux_android='--target=aarch64-linux-android24'
cd -- "$root"
cargo build --locked --release --target aarch64-linux-android
