"""START > Quit > Reboot / Power off (2026-11-22, owner-approved): Knulli's own reboot on the handheld;
a PC build never restarts or powers off the computer."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402


class RestartTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        self.app = App(self.cfg, headless=True)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def test_handheld_uses_knulli_shutdown_first(self):
        self.cfg.profile = "rg34xx-sp"
        with mock.patch.object(self.app, "_system") as system:
            self.app.reboot()
        cmd, backup, flag, doing = system.call_args.args
        self.assertEqual(cmd, ["knulli-shutdown", "-r"])     # writes /boot/restart.flag
        self.assertEqual(backup, self.cfg.reboot_command)    # the old command stays as the backup
        self.assertEqual(doing, "Restarting")

    def test_pc_and_desktop_builds_never_restart_the_computer(self):
        for profile in ("pc", "desktop-dev"):
            self.cfg.profile = profile
            with mock.patch.object(self.app, "_system") as system, \
                    mock.patch("subprocess.call", side_effect=AssertionError("ran a command")):
                self.app.reboot()
            system.assert_not_called()
            self.assertEqual(self.app.toast[0], "Restart is for the handheld only")

    def test_power_off_only_on_the_handheld(self):
        self.cfg.profile = "rg34xx-sp"
        with mock.patch.object(self.app, "_system") as system:
            self.app.power_off()
        self.assertEqual(system.call_args.args[3], "Powering off")
        for profile in ("pc", "desktop-dev"):
            self.cfg.profile = profile
            with mock.patch.object(self.app, "_system") as system,                     mock.patch("subprocess.call", side_effect=AssertionError("ran a command")):
                self.app.power_off()
            system.assert_not_called()
            self.assertEqual(self.app.toast[0], "Power off is for the handheld only")

    def test_pc_quit_menu_offers_only_quit(self):
        from cartshelf import menus
        self.assertEqual([i.label for i in menus.quit_menu(self.app).items], ["Quit CartShelf"])


if __name__ == "__main__":
    unittest.main()
