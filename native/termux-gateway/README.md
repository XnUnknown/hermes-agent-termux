# Native Termux Telegram gateway (experimental)

A small Rust Telegram long-poller for Android ARM64, with no proot. No phone-side build tools are needed. It starts the installed Hermes agent as a one-shot worker only when the configured Telegram user sends private text. The agent core and its provider still require a working Hermes runtime; this binary does not replace them.

The upstream Python gateway remains available and unchanged. This variant is Telegram-only: no media, groups, cron scheduler, or full gateway command compatibility. The current chat can resume across turns while the gateway stays up. `/new` clears it. Update offsets are persisted before executing turns so a killed turn is not replayed automatically.

## Build on Windows

Use Git Bash, a Rust toolchain with the `aarch64-linux-android` standard library, and a Windows Android NDK (tested recipe targets API 24). Keep the NDK, Cargo downloads, and build output on Windows. From the repository root:

```bash
cargo test --locked --manifest-path native/termux-gateway/Cargo.toml
bash native/termux-gateway/build-android.sh '/path/to/android-ndk'
```

The artifact is `native/termux-gateway/target/aarch64-linux-android/release/hermes-termux-gateway`. Copy only that artifact and `install.sh` to Termux's private home directory, not shared Android storage. In Termux:

```sh
sh ./install.sh --backend=auto --artifact=./hermes-termux-gateway
```

`auto` selects the native binary on standard ARM64 Termux. `--backend=python` leaves files unchanged and uses the ordinary `hermes gateway run` workflow. The installer refuses to replace a different existing native executable. The Python agent runtime is a separate installation dependency.

## Run

Use a **dedicated Telegram bot token**, not a token already used by an active gateway. Use a dedicated Hermes home and place provider credentials there separately; never commit them. To avoid writing the Telegram token into shell history:

```bash
export HERMES_HOME="$HOME/.hermes-termux"
export HERMES_TERMUX_TELEGRAM_USER_ID='<your numeric Telegram user ID>'
read -rs -p 'Dedicated bot token: ' HERMES_TERMUX_TELEGRAM_TOKEN; printf '\n'
export HERMES_TERMUX_TELEGRAM_TOKEN
hermes-termux-gateway --check
hermes-termux-gateway
```

`--check` checks local settings, not the Telegram API or your provider. The optional `HERMES_TERMUX_AGENT` selects the Hermes executable. Access is restricted to the configured account's private text messages. The bot token is not passed to the Hermes subprocess. The gateway does not enable itself at boot.

Before comparing this variant to the Python gateway, verify both on the same device and provider. Measure idle memory and CPU, worker cold-start time, and time to the first real reply separately.
