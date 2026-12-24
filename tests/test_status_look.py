"""SSH / SD-busy status (2026-11-22, owner chose B): a grey >_ chip while SSH is connected and an
amber "Saving to SD card - don't power off" pill while busy, top right on every screen (bottom
right on the Cart Editor, search and badge studio, whose top right is taken)."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class StatusLookTests(unittest.TestCase):
    def setUp(self):
        from cartshelf import art
        art.reset_fonts() if hasattr(art, "reset_fonts") else None
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        roms = base / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "Cart.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(base / "data"), dry_run=True, windowed=True, scale=1)
        cfg.fullscreen = False
        self.app = App(cfg, headless=True)

    def tearDown(self):
        self.tmp.cleanup()

    def amber_at(self, x, y):
        got = self.app.canvas.get_at((x, y))[:3]
        return all(abs(a - b) <= 10 for a, b in zip(got, self.app.renderer.STATUS_AMBER))

    def test_nothing_without_ssh_or_writing(self):
        app = self.app
        app.mode = "home"
        app.remote = SimpleNamespace(latest={"ssh": 0, "busy": False, "why": ""})
        app.renderer.draw(app.canvas, app)
        self.assertFalse(self.amber_at(720 - 16 - 34 - 8 - 20, 16 + 13))

    def test_busy_pill_top_right_and_the_level_card_stays_at_the_top(self):
        """SP 5, 2026-12-18: moved down under the pill, the card covered the START tiles. It stays at the top now: beside the
        >_ chip (a little smaller), over the amber pill while it shows."""
        app, r = self.app, self.app.renderer
        app.mode = "home"
        app.remote = SimpleNamespace(latest={"ssh": 1, "busy": True, "why": "writing"})
        r.draw(app.canvas, app)
        pill = r._status_pill()
        x = 720 - 16 - 34 - 8 - pill.get_width()
        self.assertTrue(self.amber_at(x + 6, 16 + 13))      # the pill's left end
        app.level_popup = ("volume", 50, time.monotonic())
        r.draw(app.canvas, app)
        self.assertEqual(r._status_top, "busy")
        self.assertFalse(self.amber_at(x + 6, 16 + 13))     # the card over it, at the top
        self.assertFalse(any(self.amber_at(x2, 70) for x2 in range(300, 700, 20)))
        app.remote = SimpleNamespace(latest={"ssh": 1, "busy": False, "why": ""})
        r.draw(app.canvas, app)
        self.assertEqual(r._status_top, "ssh")
        chip_left = 720 - 16 - r._status_chip().get_width()
        bg = app.canvas.get_at((chip_left + 17, 16 + 2 + 11))[:3]    # the chip still shows, not covered by the card
        self.assertNotEqual(bg, (18, 19, 26))

    def test_beside_the_panel_on_the_cart_editor(self):
        app, r = self.app, self.app.renderer
        app.mode = "home"
        app.enter_shelf(0)
        app.fx.clear()
        app.on_action("y")
        self.assertIsNotNone(app.studio)
        app.remote = SimpleNamespace(latest={"ssh": 0, "busy": True, "why": "writing"})
        r.draw(app.canvas, app)
        pill = r._status_pill(True)                          # the short pill, at the top of the bench: bottom right it covered the
        from cartshelf import studio                         # Whole shelf row's buttons (owner 2026-12-24)
        self.assertTrue(self.amber_at(studio.PANEL_X - 12 - pill.get_width() + 6, 14 + 13))
        self.assertFalse(any(self.amber_at(x, 480 - 18 - 13) for x in range(studio.PANEL_X, 716, 4)))
        self.assertEqual(r._status_reserve(app), 0)          # the hints have their whole row
        app.remote = None
        r.draw(app.canvas, app)
        without = app.canvas.copy()
        app.job = SimpleNamespace(progress=SimpleNamespace(done=87, total=167))      # the art counter: never over the game's name
        self.addCleanup(setattr, app, "job", None)
        r.draw(app.canvas, app)
        name = (studio.PANEL_X, 0, 720 - studio.PANEL_X, 100)
        import pygame
        pixels = lambda s, area: pygame.image.tostring(s.subsurface(area), "RGB")    # noqa: E731
        self.assertEqual(pixels(app.canvas, name), pixels(without, name))
        bench = (0, 40, studio.PANEL_X, 50)
        self.assertNotEqual(pixels(app.canvas, bench), pixels(without, bench))

    def test_left_of_a_systems_picture(self):
        """SP 4 2026-12-19: on This system / Shelves the long pill covered the system's picture card; now the short pill sits
        left of the card."""
        from cartshelf import add_system
        app, r = self.app, self.app.renderer
        system = next(s for s in app.systems if s.id == "gba")
        app.menu = add_system.this_hideable(app, system)
        app.remote = SimpleNamespace(latest={"ssh": 0, "busy": True, "why": "writing"})
        left = add_system.extra_left(r, app.canvas.get_width(), app.menu)
        self.assertIsNotNone(left)
        c = app.canvas
        c.fill((0, 0, 0))
        r._remote_status(c, app)
        pill = r._status_pill(True)
        self.assertTrue(self.amber_at(left - 8 - pill.get_width() + 6, 16 + 13))     # its left end
        self.assertFalse(self.amber_at(left + 4, 16 + 13))                            # nothing over the card


if __name__ == "__main__":
    unittest.main()
