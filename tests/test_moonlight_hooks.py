"""Moonlight wired in (moonlight.py / moonlight_menus.py by their own session; hook note
moonlight-ui-hooks-2026-11-22.md): the start-up hook, the Accounts row (handheld only), the page's card and poll, and
the pairing cancelled before a game. All no-ops until the user has paired."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import menus, moonlight_menus  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class MoonlightHookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.roms = Path(self.tmp.name) / "roms"
        (self.roms / "gba").mkdir(parents=True)
        (self.roms / "gba" / "A.gba").write_bytes(b"x")

    def tearDown(self):
        menus.KIOSK[0] = None
        pygame.quit()
        self.tmp.cleanup()

    def make(self, profile="rg34xx-sp"):
        return App(load_config(str(self.roms), str(Path(self.tmp.name) / f"d-{profile}"), dry_run=True, windowed=True,
                               profile=profile), headless=True)

    def test_startup_hook_runs_before_the_first_scan(self):
        order = []
        with mock.patch.object(moonlight_menus, "startup", side_effect=lambda app: order.append("startup")), \
                mock.patch.object(App, "rescan", lambda self, initial=False: order.append("scan")):
            self.make()
        self.assertEqual(order[:2], ["startup", "scan"])

    def test_accounts_row_on_the_handheld_only_and_its_page_draws_its_card(self):
        app = self.make()
        row = next(i for i in menus.accounts(app).items if i.label == "Moonlight streaming")
        page = row.action()
        self.assertTrue(getattr(page, "ml_page", False))
        self.assertLessEqual(len(menus.accounts(app).items), 7)
        app.menu = page.load()
        with mock.patch.object(moonlight_menus, "draw_extra", wraps=moonlight_menus.draw_extra) as card, \
                mock.patch.object(moonlight_menus, "poll") as poll:
            app.render()
            app.update(1 / 60, 0)
        card.assert_called()
        poll.assert_called_with(app, app.menu)
        pygame.quit()
        pc = self.make("pc")
        self.assertNotIn("Moonlight streaming", [i.label for i in menus.accounts(pc).items])

    def test_a_game_cancels_a_waiting_pairing(self):
        app = self.make()
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        with mock.patch.object(moonlight_menus, "cancel") as cancel:
            app.launch(app.game)
        cancel.assert_called_once_with(app)


if __name__ == "__main__":
    unittest.main()
