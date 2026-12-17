#!/usr/bin/env python3
"""Produce the fork's first ARM64 .deb from its pinned upstream native bundle.

Run on Linux or WSL with dpkg-deb, not on the phone. No Android compilation
or runtime dependency resolution is performed. Rebase the pinned inputs and
re-verify the upstream signed APT index before preparing a new release.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
from pathlib import Path
import re
import shutil
import stat
import subprocess
import tempfile
import zipfile


ROOT = Path(__file__).resolve().parents[2]
BASE_SHA = "b1c2341c89587aca39c32e1518d79e8c7520bc6dfa09f7800202b672754fbc2b"
BASE_VERSION = "0.23.6~canary.20261204T064749Z-1"
WHEEL_SHA = "42373918097f1b837cc4e717d588c19ea79651497ec712bb5b0c76e5e63c50e1"
PREFIX = Path("data/data/com.termux/files/usr")
GATEWAY_DISPATCH = '''def _gateway_command_inner(args):
    handler = _GATEWAY_SUBCOMMANDS.get(getattr(args, "gateway_command", None))
    if handler is not None:
        handler(args)'''


def sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def checked_wheel(wheel: Path, dest: Path) -> None:
    with zipfile.ZipFile(wheel) as archive:
        members = archive.infolist()
        if not members or any(
            len(parts := Path(m.filename).parts) < 2
            or parts[0] not in {"telegram", "python_telegram_bot-22.8.dist-info"}
            or ".." in parts or "\\" in m.filename
            or stat.S_ISLNK(m.external_attr >> 16)
            or (dest / m.filename).exists()
            for m in members
        ):
            raise ValueError("Unexpected entries or collisions in the Telegram SDK wheel")
        archive.extractall(dest)


def update_control(path: Path) -> None:
    control = path.read_text(encoding="utf-8")
    if (f"Version: {BASE_VERSION}\n" not in control or "Package: hermes-agent\n" not in control
            or "Architecture: aarch64\n" not in control):
        raise ValueError("Unexpected upstream Debian package identity")
    control = control.replace(f"Version: {BASE_VERSION}\n", f"Version: {BASE_VERSION}+termux.1\n", 1)
    if (match := re.search(r"^Depends: (.+)$", control, re.M)):
        if not re.search(r"\btermux-services\b", match[1]):
            control = control[:match.end()] + ", termux-services" + control[match.end():]
    else:
        control = control.replace("Architecture: aarch64\n", "Architecture: aarch64\nDepends: termux-services\n", 1)
    path.write_text(control, encoding="utf-8")


def build(base: Path, wheel: Path, out: Path) -> None:
    if sha256(base) != BASE_SHA or sha256(wheel) != WHEEL_SHA:
        raise ValueError("Release inputs do not match the pinned upstream digests")
    if out.exists():
        raise FileExistsError(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="hermes-termux-package-") as work:
        tree = Path(work) / "package"
        subprocess.run(["dpkg-deb", "-R", str(base), str(tree)], check=True)
        pkg = tree / PREFIX / "lib/hermes-agent"
        cli = pkg / "app/hermes_cli"
        guard = cli / "gateway.py"
        source = guard.read_text(encoding="utf-8")
        if source.count(GATEWAY_DISPATCH) != 1:
            raise ValueError("Upstream gateway dispatch changed; port and review the integration")
        fork_source = (ROOT / "hermes_cli/gateway.py").read_text(encoding="utf-8")
        function = next(node for node in ast.parse(fork_source).body
                        if isinstance(node, ast.FunctionDef) and node.name == "_gateway_command_inner")
        hook = ast.get_source_segment(fork_source, function)
        if not hook or "from hermes_cli.gateway_termux import dispatch" not in hook or "handler(args)" not in hook:
            raise ValueError("Fork gateway dispatch is missing")
        guard.write_text(source.replace(GATEWAY_DISPATCH, hook, 1), encoding="utf-8")
        shutil.copyfile(ROOT / "hermes_cli/gateway_termux.py", cli / "gateway_termux.py")
        checked_wheel(wheel, pkg / "venv/lib/python3.14/site-packages")
        update_control(tree / "DEBIAN/control")
        listfile = tree / "DEBIAN/md5sums"
        if listfile.is_file():
            lines = []
            for file in sorted((tree / PREFIX).rglob("*")):
                if file.is_file() and not file.is_symlink():
                    with file.open("rb") as stream:
                        digest = hashlib.file_digest(stream, "md5").hexdigest()
                    lines.append(f"{digest}  {file.relative_to(tree)}\n")
            listfile.write_text("".join(lines), encoding="utf-8")
        with tempfile.NamedTemporaryFile(prefix=".deb-", dir=out.parent, delete=False) as file:
            temporary = Path(file.name)
        try:
            subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "-z3", "--build",
                            str(tree), str(temporary)], check=True)
            temporary.replace(out)
        finally:
            temporary.unlink(missing_ok=True)
    print(f"{sha256(out)}  {out.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", type=Path)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.base.resolve(), args.wheel.resolve(), args.output.resolve())
