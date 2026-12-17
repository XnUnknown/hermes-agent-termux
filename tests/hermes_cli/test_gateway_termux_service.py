"""Profile isolation and service ownership for the native Termux gateway."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from hermes_cli.gateway_termux import Service, dispatch


class TestTermuxService(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.prefix = self.root / "usr"
        self.home = self.root / "my 'agent"
        self.launcher = self.prefix / "bin" / "hermes"
        self.launcher.parent.mkdir(parents=True)
        self.launcher.touch()
        self.service = Service(self.prefix, self.home)

    def test_definitions_are_profile_scoped_and_quote_paths(self):
        self.service.install()
        script = self.service.path / "run"
        self.assertIn("export HERMES_HOME=", script.read_text(encoding="utf-8"))
        self.assertIn("--external-supervisor", script.read_text(encoding="utf-8"))
        self.assertTrue(self.service.owned())
        self.assertNotEqual(self.service.path, Service(self.prefix, self.root / "other").path)
        self.assertTrue((self.service.path / "down").is_file())

    def test_install_never_adopts_unrelated_service(self):
        self.service.path.mkdir(parents=True)
        run = self.service.path / "run"
        run.write_text("unrelated", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            self.service.install()
        self.assertEqual(run.read_text(encoding="utf-8"), "unrelated")

    def test_start_and_install_are_not_routed_on_desktop(self):
        with patch("hermes_cli.gateway_termux.is_termux", return_value=False):
            for cmd in ("start", "install", "stop", "status", "run"):
                self.assertFalse(dispatch(SimpleNamespace(), cmd))

    def test_foreground_remains_upstream(self):
        with patch("hermes_cli.gateway_termux.is_termux", return_value=True):
            self.assertFalse(dispatch(SimpleNamespace(), "run"))


if __name__ == "__main__":
    unittest.main()
