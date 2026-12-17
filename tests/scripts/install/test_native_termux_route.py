"""The normal Bash entry point must route Termux to the native installer."""
import os
from pathlib import Path
import shutil
import subprocess
import unittest
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[3]


@unittest.skipUnless(shutil.which("bash"), "Bash is required")
class TestNativeTermuxRoute(unittest.TestCase):
    def test_termux_dispatches_before_desktop_install_stages(self):
        with TemporaryDirectory() as work:
            dest = Path(work)
            installer = dest / "install.sh"
            shutil.copyfile(ROOT / "scripts/install.sh", installer)
            helper = dest / "termux/install-native.sh"
            helper.parent.mkdir()
            helper.write_text('printf "native:%s\\n" "$*"\n', encoding="utf-8")
            env = dict(os.environ, TERMUX_VERSION="test", HERMES_HOME=str(dest / "profile"))
            bash = shutil.which("bash")
            if os.name == "nt":
                git = Path(shutil.which("git") or "git.exe").resolve()
                candidate = git.parent.parent / "bin" / "bash.exe"
                if candidate.is_file():
                    bash = str(candidate)
            r = subprocess.run([bash, installer.as_posix(), "--non-interactive", "--install-gateway-service"],
                               env=env, capture_output=True, text=True, timeout=20)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("native:--non-interactive --install-gateway-service", r.stdout)
            self.assertFalse((dest / "profile").exists())


if __name__ == "__main__":
    unittest.main()
