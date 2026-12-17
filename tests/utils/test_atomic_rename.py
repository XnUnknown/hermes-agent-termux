"""Exclusive publication on the actual host, including Android without os.link."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from utils.atomic_rename import publish_file_exclusive


class TestPublishFileExclusive(unittest.TestCase):
    def test_publishes_a_complete_file(self):
        with TemporaryDirectory() as root:
            stage = Path(root) / "stage"
            dest = Path(root) / "dest"
            stage.write_bytes(b"complete")
            self.assertTrue(publish_file_exclusive(str(stage), str(dest)))
            self.assertEqual(dest.read_bytes(), b"complete")

    def test_existing_destination_is_not_replaced(self):
        with TemporaryDirectory() as root:
            stage = Path(root) / "stage"
            dest = Path(root) / "dest"
            stage.write_bytes(b"candidate")
            dest.write_bytes(b"published")
            self.assertFalse(publish_file_exclusive(str(stage), str(dest)))
            self.assertEqual(dest.read_bytes(), b"published")
            self.assertEqual(stage.read_bytes(), b"candidate")


if __name__ == "__main__":
    unittest.main()
