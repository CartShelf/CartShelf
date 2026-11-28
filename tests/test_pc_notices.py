"""PC build start-up notices (2026-11-22): a ROM folder set in config.json that isn't there any more."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import config, pc


class StartNoticeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name) / "data"
        self.data.mkdir()
        for key in ("CARTSHELF_ROMS", "CARTSHELF_DATA", "CARTSHELF_PROFILE"):
            p = mock.patch.dict(os.environ)
            p.start()
            self.addCleanup(p.stop)
            os.environ.pop(key, None)

    def cfg(self, roms=None):
        if roms is not None:
            (self.data / "config.json").write_text(json.dumps({"roms_dir": str(roms)}), encoding="utf-8")
        with mock.patch.object(config, "on_device", lambda: False):
            return config.load_config(data=str(self.data), profile="pc")

    def test_missing_folder_is_named(self):
        gone = self.data.parent / "Unplugged Drive" / "ROMs"
        self.assertEqual(pc.start_notices(self.cfg(gone)), [f"ROM folder not found: {gone}"])

    def test_present_folder_says_nothing(self):
        here = self.data.parent / "ROMs"
        here.mkdir()
        self.assertEqual(pc.start_notices(self.cfg(here)), [])

    def test_no_folder_set_says_nothing(self):
        # a Steam-only PC with no ROMs and no ES-DE: nothing to complain about
        self.assertEqual(pc.start_notices(self.cfg()), [])


if __name__ == "__main__":
    unittest.main()
