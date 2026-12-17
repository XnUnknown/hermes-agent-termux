# Native Termux quick start

This is the community fork from `XnUnknown/hermes-agent-termux`, not an official Nous Research binary distribution. Android ARM64 (`aarch64`) in standard Termux is the first supported native target. No root, proot or compiler is needed. Use Termux's private home, not shared Android storage.

```sh
curl -fsSL https://raw.githubusercontent.com/XnUnknown/hermes-agent-termux/main/scripts/install.sh | bash
hermes setup
hermes gateway run
```

`hermes gateway run` keeps the existing Python gateway in the foreground. Use `hermes gateway setup` to configure Telegram or another supported adapter. Enter tokens locally, and restrict bots to the users who should have access.

## Background service

The native package installs `termux-services` as a dependency. Run `hermes gateway install` **instead of** keeping a second foreground gateway running. `hermes gateway start`, `status`, `stop`, `restart`, and `uninstall` manage that profile's runit service. This does not install SSH or a VPN or open public ports.

To start on phone boot, GitHub and F-Droid builds need the [Termux:Boot](https://github.com/termux/termux-boot) add-on from the same signing source as the main Termux app. Open the add-on once. Recent [Google Play builds](https://github.com/termux-play-store/termux-apps/releases) handle boot scripts in the main app; do not mix add-ons from other sources. The service install writes a hook that requests a partial wake lock before starting runit. Use `hermes gateway install --no-start-on-login` to avoid this hook. Android can still stop background processes; verify a real reboot after first unlock. A wake lock keeps the CPU available but does not turn on the display.

## Existing installs and migration

The one-line installer will not overwrite an existing Hermes launcher or APT package. For a migration, back up your Hermes home, stop the old gateway and any hand-managed service, and review the fork package and the upstream rollback package before deliberately replacing either. This repository's first release is intended for a clean Termux installation; keep your known-working phone as a fallback.

## Package provenance and validation

`termux-v0.23.6-1` repackages the upstream signed `0.23.6~canary.20261204T064749Z-1` ARM64 runtime. It applies the fork's runit command routing and includes the pinned, pure-Python `python-telegram-bot` wheel. The gateway, Python ABI, and runtime tools are upstream. The remainder of `main` is a newer upstream source snapshot plus the fork changes; the Termux `.deb` is not built from the entire `main` tree. The package dependency lock and file hashes are not replaced by the desktop installer.

- [Package release](https://github.com/XnUnknown/hermes-agent-termux/releases/tag/termux-v0.23.6-1)
- [Offline repack tool](../scripts/termux/repack_fork_deb.py)
- [Signed upstream Termux repository documentation](https://hermes-agent.nousresearch.com/docs/getting-started/termux)
- [Native gateway smoke probe](../scripts/termux/smoke_gateway.sh)

The installer pins the exact release `.deb` SHA-256 in `scripts/termux/install-native.sh`. Rebuild the package on Linux (or in an isolated container on the PC), not in Termux. Verify the upstream signing key, APT `InRelease` signature, signed package index, and upstream package digest before preparing a follow-up release. GitHub release assets contain prebuilt components; the source repository does not include phone state, credentials or machine-specific startup scripts.

A first install, service restart, adapter/model round trip, and reboot are separate checks. Boot startup is not implied by a successful `hermes --version` or the isolated HTTP smoke probe.
