"""Native, profile-scoped runit management for the existing Python gateway."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

from hermes_constants import get_hermes_home, is_termux


_ACTIONS = frozenset({"install", "start", "stop", "restart", "status", "uninstall"})
_PREFIX = Path("/data/data/com.termux/files/usr")
_MARKER = "# Hermes-managed Termux service; do not edit\n"


class Service:
    def __init__(self, prefix: Path, home: Path) -> None:
        self.prefix = prefix
        self.home = home.resolve()
        name = hashlib.sha256(os.fsencode(self.home)).hexdigest()[:20]
        self.path = prefix / "var" / "service" / f"hermes-gateway-{name}"
        self.boot = prefix.parent / "home" / ".termux" / "boot" / f"10-hermes-{name}"
        self.launcher = prefix / "bin" / "hermes"
        self.shell = prefix / "bin" / "sh"

    def _header(self) -> str:
        return f"#!{self.shell}\n{_MARKER}set -eu\numask 077\n"

    def _run_script(self) -> str:
        return (self._header() + f"export PREFIX={shlex.quote(str(self.prefix))}\n"
                + 'export PATH="$PREFIX/bin:/system/bin"\n'
                + f"export HERMES_HOME={shlex.quote(str(self.home))}\n"
                + 'export PYTHONPYCACHEPREFIX="$HERMES_HOME/cache/pycache"\n'
                + f"exec {shlex.quote(str(self.launcher))} gateway run --external-supervisor\n")

    def owned(self) -> bool:
        run = self.path / "run"
        return (not self.path.is_symlink() and not run.is_symlink() and run.is_file()
                and run.read_text(encoding="utf-8") == self._run_script())

    def install(self) -> None:
        if self.owned():
            return
        if self.path.exists() or self.path.is_symlink():
            raise RuntimeError(f"Unrelated runit service exists at {self.path}; not changing it.")
        if not self.launcher.is_file():
            raise RuntimeError(f"Native Hermes launcher not found at {self.launcher}.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=".hermes-", dir=self.path.parent))
        try:
            run = stage / "run"
            run.write_text(self._run_script(), encoding="utf-8", newline="\n")
            run.chmod(0o700)
            (stage / "down").touch()
            logger = self.prefix / "share" / "termux-services" / "svlogger"
            if logger.is_file():
                (stage / "log").mkdir()
                (stage / "log" / "run").symlink_to(logger)
            # A completed definition is visible to runsvdir in one rename.
            stage.rename(self.path)
        finally:
            if stage.exists():
                shutil.rmtree(stage)

    def _boot_script(self) -> str:
        wake = shlex.quote(str(self.prefix / "bin" / "termux-wake-lock"))
        start = shlex.quote(str(self.prefix / "etc" / "profile.d" / "start-services.sh"))
        return (self._header() + f"export PREFIX={shlex.quote(str(self.prefix))}\n"
                + 'export PATH="$PREFIX/bin:/system/bin"\n' + f"{wake}\n. {start}\n")

    def set_boot(self, enable: bool) -> None:
        if self.boot.is_symlink() or (self.boot.exists()
                and self.boot.read_text(encoding="utf-8") != self._boot_script()):
            raise RuntimeError(f"Unrelated boot hook exists at {self.boot}; not changing it.")
        down = self.path / "down"
        if enable:
            self.boot.parent.mkdir(parents=True, exist_ok=True)
            if not self.boot.exists():
                with self.boot.open("x", encoding="utf-8", newline="\n") as file:
                    file.write(self._boot_script())
                self.boot.chmod(0o700)
            down.unlink(missing_ok=True)
        else:
            down.touch()
            self.boot.unlink(missing_ok=True)

    def command(self, action: str) -> None:
        binary = self.prefix / "bin"
        sv = binary / "sv"
        if not sv.is_file():
            raise RuntimeError("Install the Termux service manager with `pkg install termux-services`.")
        args = [str(sv), "-w", "30", action, str(self.path)]
        if action in {"up", "restart", "status"}:
            # Some service-daemon versions exit nonzero if runsvdir is already
            # up. Use the service's actual supervisor handshake, not its pidfile.
            status = [str(sv), "status", str(self.path)]
            if subprocess.run(status, capture_output=True, timeout=5).returncode:
                if action == "status":
                    print("runsv is not supervising this service (not running).")
                    return
                env = dict(os.environ, PREFIX=str(self.prefix), SVDIR=str(self.path.parent),
                           LOGDIR=str(self.prefix / "var" / "log"))
                subprocess.run([str(binary / "service-daemon"), "start"], env=env,
                               capture_output=True, timeout=10)
                deadline = time.monotonic() + 12
                while subprocess.run(status, capture_output=True, timeout=5).returncode:
                    if time.monotonic() >= deadline:
                        raise RuntimeError("runsvdir did not pick up the service; reopen Termux and retry.")
                    time.sleep(0.2)
        if action == "down" and not (self.path / "supervise" / "ok").exists():
            return
        subprocess.run(args, check=True, timeout=35)


def dispatch(args, action: str | None) -> bool:
    """Handle only the native Termux runit verbs; foreground remains upstream."""
    if action not in _ACTIONS or not is_termux():
        return False
    if os.environ.get("PREFIX") != str(_PREFIX):
        return False
    service = Service(_PREFIX, get_hermes_home())
    try:
        if any(getattr(args, option, None) for option in ("system", "run_as_user", "all")):
            raise RuntimeError("Termux uses one user service per profile; omit --system, --run-as-user and --all.")
        if action in {"stop", "restart", "uninstall"} and os.environ.get("HERMES_GATEWAY_EXTERNAL_SUPERVISOR") == "1":
            raise RuntimeError(f"Run `hermes gateway {action}` in a shell outside the supervised gateway.")
        if action != "status":
            from hermes_cli.config import is_managed
            if is_managed():
                raise RuntimeError("Gateway services cannot be changed in a managed environment.")
        if action == "install":
            if not (service.prefix / "bin" / "sv").is_file():
                raise RuntimeError("Install the Termux service manager with `pkg install termux-services`.")
            service.install()
            service.set_boot(getattr(args, "start_on_login", None) is not False)
            if getattr(args, "start_now", None) is not False:
                service.command("up")
            print(f"Hermes Termux service installed: {service.path.name}")
        elif not service.owned():
            if action == "start":
                raise RuntimeError("Run `hermes gateway install` first, or `hermes gateway run` in the foreground.")
            return False
        elif action == "uninstall":
            service.command("down")
            service.set_boot(False)
            shutil.rmtree(service.path)
        elif action == "status":
            print(f"Termux runit service: {service.path.name}", flush=True)
            service.command("status")
            return False  # Upstream reports gateway and platform readiness separately.
        else:
            service.command({"start": "up", "stop": "down", "restart": "restart"}[action])
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f"Termux gateway: {exc}", file=sys.stderr)
        raise SystemExit(1) from None
    return True
