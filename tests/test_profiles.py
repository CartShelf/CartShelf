"""Device profiles (2026-11-22): the RG SP and the PC dev run get exactly the defaults they had
before profiles existed; the PC build is picked by name only."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import config, profiles


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        for key in ("CARTSHELF_PROFILE", "CARTSHELF_ROMS", "CARTSHELF_DATA"):
            os.environ.pop(key, None)

    def load(self, device, **kw):
        with mock.patch.object(config, "on_device", lambda: device):
            return config.load_config(**kw)

    def test_rg_sp_defaults_unchanged(self):
        cfg = self.load(True, data=self.tmp.name)
        self.assertEqual(cfg.profile, "rg34xx-sp")
        self.assertEqual(cfg.roms_dir, Path("/userdata/roms"))
        self.assertFalse(cfg.dry_run)
        self.assertTrue(cfg.fullscreen)
        self.assertEqual((cfg.width, cfg.height), (720, 480))
        self.assertEqual(cfg.launch_command, ["emulatorlauncher", "-system", "{system}", "-rom", "{rom}"])

    def test_rg_sp_data_dir(self):
        with mock.patch.object(config, "on_device", lambda: True), \
                mock.patch.object(Path, "is_file", lambda self: False):
            cfg = config.load_config()
        self.assertEqual(cfg.data_dir, Path("/userdata/system/cartshelf"))
        self.assertEqual(config.DEVICE_DATA, Path("/userdata/system/cartshelf"))
        self.assertEqual(config.DEVICE_ROMS, Path("/userdata/roms"))

    def test_desktop_dev_defaults_unchanged(self):
        cfg = self.load(False, data=self.tmp.name)
        self.assertEqual(cfg.profile, "desktop-dev")
        self.assertEqual(cfg.roms_dir, config.PROJECT_ROOT / "dev_roms")
        self.assertTrue(cfg.dry_run)
        self.assertFalse(cfg.fullscreen)

    def test_pc_only_by_name(self):
        cfg = self.load(False, data=self.tmp.name, profile="pc")
        self.assertEqual(cfg.profile, "pc")
        self.assertFalse(cfg.dry_run)
        os.environ["CARTSHELF_PROFILE"] = "pc"
        self.assertEqual(profiles.pick(False).name, "pc")
        self.assertEqual(profiles.pick(True).name, "pc")   # a name always wins

    def test_unknown_profile_stops(self):
        with self.assertRaises(SystemExit):
            profiles.pick(False, "toaster")

    def test_config_json_still_wins(self):
        Path(self.tmp.name, "config.json").write_text('{"width": 800, "dry_run": true}', encoding="utf-8")
        cfg = self.load(True, data=self.tmp.name)
        self.assertEqual(cfg.width, 800)
        self.assertTrue(cfg.dry_run)
        self.assertEqual(cfg.profile, "rg34xx-sp")


if __name__ == "__main__":
    unittest.main()
