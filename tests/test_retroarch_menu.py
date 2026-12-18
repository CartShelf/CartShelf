"""START > System > RetroArch menu (owner 2026-12-18, mock-up B): RetroArch's own settings, no game."""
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
    def test_menu_with_knullis_config(self):
        with tempfile.TemporaryDirectory() as d:
            cfg = Path(d) / "retroarchcustom.cfg"
            cfg.write_text("video_driver = \"gl\"\n")
            self.assertEqual(retroarch_menu.command("/usr/bin/retroarch", cfg),
                             ["/usr/bin/retroarch", "--config", str(cfg), "--menu"])

    def test_menu_without_a_config_file(self):
        self.assertEqual(retroarch_menu.command("retroarch", Path("/nonexistent/retroarchcustom.cfg")), ["retroarch", "--menu"])

    def test_never_a_core_or_a_game(self):
        cmd = retroarch_menu.command()
        self.assertNotIn("-L", cmd)
        self.assertEqual(cmd[-1], "--menu")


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

    def test_last_row_of_the_handhelds_system_page(self):
        app = self.app("rg34xx-sp")
        page = menus.system_menu(app)
        self.assertEqual([i.label for i in page.items], ["Advanced", "Checks", "Backup & restore", retroarch_menu.LABEL])
        row = page.items[-1]
        self.assertTrue(row.close)
        self.assertIn("Quit RetroArch", row.help)

    def test_not_on_the_pc(self):
        app = self.app("pc")
        self.assertNotIn(retroarch_menu.LABEL, [i.label for i in menus.system_menu(app).items])

    def test_dry_run_runs_nothing(self):
        app = self.app("rg34xx-sp")
        with mock.patch("cartshelf.launcher.run") as run:
            app.open_retroarch()
        run.assert_not_called()
        self.assertIn("--menu", str(app.toast))


if __name__ == "__main__":
    unittest.main()
