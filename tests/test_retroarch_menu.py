"""START > Game Settings > RetroArch menu (owner 2026-12-18; moved from System 2026-12-19): RetroArch's own settings, no game."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import menus, retroarch_menu  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class CommandTests(unittest.TestCase):
    def test_menu_with_knullis_config_saving_on_quit(self):
        with tempfile.TemporaryDirectory() as d:
            cfg, add = Path(d) / "retroarchcustom.cfg", Path(d) / "append.cfg"
            cfg.write_text("video_driver = \"gl\"\n")
            self.assertEqual(retroarch_menu.command("/usr/bin/retroarch", cfg, add),
                             ["/usr/bin/retroarch", "--config", str(cfg), "--appendconfig", str(add), "--menu"])
            self.assertEqual(add.read_text(), 'config_save_on_exit = "true"\n')
            self.assertEqual(retroarch_menu.command("retroarch", cfg, None), ["retroarch", "--config", str(cfg), "--menu"])

    def test_menu_without_a_config_file(self):
        self.assertEqual(retroarch_menu.command("retroarch", Path("/nonexistent/retroarchcustom.cfg")), ["retroarch", "--menu"])

    def test_never_a_core_or_a_game(self):
        cmd = retroarch_menu.command()
        self.assertNotIn("-L", cmd)
        self.assertEqual(cmd[-1], "--menu")


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Path(self.tmp.name) / "retroarchcustom.cfg"

    def tearDown(self):
        self.tmp.cleanup()

    def test_knullis_false_comes_back_and_the_users_change_stays(self):
        self.cfg.write_text('a = "1"\nconfig_save_on_exit = "false"\nmenu_scale_factor = "1.000000"\n')
        before = retroarch_menu.saved_line(self.cfg)
        self.assertEqual(before, 'config_save_on_exit = "false"')
        # RetroArch saved on quit: its own order, the user's change, and save-on-exit on
        self.cfg.write_text('menu_scale_factor = "1.200000"\nconfig_save_on_exit = "true"\na = "1"\n')
        retroarch_menu.restore(before, self.cfg)
        self.assertEqual(self.cfg.read_text(), 'menu_scale_factor = "1.200000"\nconfig_save_on_exit = "false"\na = "1"\n')
        self.assertFalse(self.cfg.with_name(self.cfg.name + ".cartshelf-tmp").exists())

    def test_no_line_before_no_line_after(self):
        self.cfg.write_text('a = "1"\n')
        before = retroarch_menu.saved_line(self.cfg)
        self.assertIsNone(before)
        self.cfg.write_text('a = "2"\nconfig_save_on_exit = "true"\n')
        retroarch_menu.restore(before, self.cfg)
        self.assertEqual(self.cfg.read_text(), 'a = "2"\n')

    def test_nothing_saved_nothing_written(self):
        self.cfg.write_text('config_save_on_exit = "false"\n')
        stamp = self.cfg.stat().st_mtime_ns
        retroarch_menu.restore(retroarch_menu.saved_line(self.cfg), self.cfg)
        self.assertEqual(self.cfg.stat().st_mtime_ns, stamp)

    def test_no_file_is_fine(self):
        retroarch_menu.restore('config_save_on_exit = "false"', self.cfg)
        self.assertFalse(self.cfg.exists())


class RowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        (Path(self.tmp.name) / "roms" / "nes").mkdir(parents=True)
        (Path(self.tmp.name) / "roms" / "nes" / "Game.nes").write_bytes(b"x")

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def app(self, profile):
        cfg = load_config(str(Path(self.tmp.name) / "roms"), str(Path(self.tmp.name) / f"data-{profile}"), dry_run=True,
                          windowed=True, profile=profile)
        return App(cfg, headless=True)

    def test_last_row_of_the_handhelds_game_settings(self):
        app = self.app("rg34xx-sp")
        page = menus.game_settings(app)
        self.assertEqual(len(page.items), 9)
        self.assertEqual([i.label for i in page.items][-2:], ["Per-system settings", retroarch_menu.LABEL])
        row = page.items[-1]
        self.assertFalse(row.close)          # the menu stays: back on Game Settings after RetroArch (SP 4, 2026-12-18)
        self.assertIn("Quitting RetroArch saves", row.help)
        self.assertNotIn("in Game Settings", row.help)

    def test_gone_from_system(self):         # owner 2026-12-19: "I don't like that you opened RetroArch from system info"
        app = self.app("rg34xx-sp")
        self.assertEqual([i.label for i in menus.system_menu(app).items], ["Advanced", "Checks", "Backup & restore"])

    def test_not_on_the_pc(self):
        for profile in ("pc",):            # (desktop-dev is the handheld preview: it shows the row, as it did on System)
            app = self.app(profile)
            self.assertNotIn(retroarch_menu.LABEL, [i.label for i in menus.system_menu(app).items])
            self.assertNotIn(retroarch_menu.LABEL, [i.label for i in menus.game_settings(app).items])
            pygame.quit()

    def test_dry_run_runs_nothing(self):
        app = self.app("rg34xx-sp")
        with mock.patch("cartshelf.launcher.run") as run:
            app.open_retroarch()
        run.assert_not_called()
        self.assertNotIn("--appendconfig", str(app.toast))
        self.assertIn("--menu", str(app.toast))


if __name__ == "__main__":
    unittest.main()
