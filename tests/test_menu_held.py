"""MENU held on the handheld (owner, 2026-11-24; sooner 2026-11-28): the symbol after 0.2 s, the controls overlay after 0.4 s, both gone
on any combo until the next press, gone when let go; never on the PC build."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import menu_held as mh  # noqa: E402

MID = (mh.SYMBOL_AFTER + mh.OVERLAY_AFTER) / 2                      # held this long: the symbol, not yet the overlay


class FakeInput:
    def __init__(self):
        self.down = set()

    def is_down(self, a):
        return a in self.down


class FakeLevels:
    latest = None


class FakeApp:
    def __init__(self, build="lite"):
        self.build = build
        self.input = FakeInput()
        self.levels = FakeLevels()
        self.mode, self.menu, self.studio = "shelf", None, None


class HeldTests(unittest.TestCase):
    def setUp(self):
        self.app = FakeApp()
        self.h = mh.Held()

    def hold(self, now=100.0):
        self.app.input.down.add("menu")
        self.h.update(self.app, now)

    def test_nothing_at_first_then_the_symbol_then_the_overlay(self):
        self.hold(100.0)
        self.assertEqual(self.h.stage(100.1), "")
        self.assertEqual(self.h.stage(100.0 + mh.SYMBOL_AFTER + 1e-6), "symbol")
        self.assertEqual(self.h.stage(100.0 + mh.OVERLAY_AFTER + 1e-6), "overlay")
        self.assertEqual(self.h.stage(103.7), "overlay")            # held on: it stays

    def test_let_go_gone_at_once_and_back_on_the_next_press(self):
        self.hold(100.0)
        self.app.input.down.clear()
        self.h.update(self.app, 101.0)
        self.assertEqual(self.h.stage(101.0), "")
        self.hold(105.0)
        self.assertEqual(self.h.stage(105.1), "")
        self.assertEqual(self.h.stage(105.0 + MID), "symbol")

    def test_a_combo_hides_it_until_the_next_press(self):
        self.hold(100.0)
        self.h.combo()                                               # MENU + Right: night light
        self.h.update(self.app, 101.0)
        self.assertEqual(self.h.stage(101.0), "")
        self.assertEqual(self.h.stage(103.7), "")                    # still held: stays away
        self.app.input.down.clear()
        self.h.update(self.app, 104.0)
        self.hold(105.0)
        self.assertEqual(self.h.stage(105.0 + MID), "symbol")

    def test_a_volume_key_with_it_hides_it(self):
        self.hold(100.0)
        self.app.levels.latest = ("brightness", 40, 100.1)           # Knulli's MENU + volume: the brightness card
        self.h.update(self.app, 100.15)
        self.assertEqual(self.h.stage(101.0), "")

    def test_an_old_level_card_doesnt_hide_it(self):
        self.app.levels.latest = ("volume", 40, 90.0)
        self.hold(100.0)
        self.h.update(self.app, 100.0 + MID)
        self.assertEqual(self.h.stage(100.0 + MID), "symbol")

    def test_never_on_the_pc(self):
        self.app.build = "pc"
        self.hold(100.0)
        self.assertEqual(self.h.stage(102.0), "")

    def test_which_page(self):
        app = FakeApp()
        self.assertEqual(mh.page_of(app), "shelf")
        app.mode = "home"
        self.assertEqual(mh.page_of(app), "home")
        app.menu = object()
        self.assertEqual(mh.page_of(app), "menu")
        app.studio = object()
        self.assertEqual(mh.page_of(app), "studio")
        app.entry = object()                                         # typing: the symbol only
        self.assertEqual(mh.page_of(app), "")


class AppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        roms = base / "roms"
        for sid, name in (("gba", "Cart.gba"), ("gb", "Two.gb")):
            (roms / sid).mkdir(parents=True)
            (roms / sid / name).write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(base / "data"), dry_run=True, windowed=True, scale=1)
        cfg.fullscreen = False
        self.app = App(cfg, headless=True)

    def tearDown(self):
        self.tmp.cleanup()

    def test_menu_plus_right_is_a_combo_and_still_the_night_light(self):
        import pygame
        app = self.app
        app.input.down.add("menu")
        app.menu_held.update(app, 100.0)
        before = app.cfg.warmth if hasattr(app.cfg, "warmth") else None
        app.on_action("right")
        self.assertTrue(app.menu_held.spoiled)
        self.assertEqual(app.menu_held.stage(103.0), "")
        if before is not None:
            self.assertNotEqual(app.cfg.warmth, before)               # the night light changed as before
        del pygame

    def test_overlay_drawn_on_every_page_and_size(self):
        import pygame
        for page in mh.PAGES:
            for size in ((720, 480), (852, 480), (1280, 720)):
                s = mh.overlay(page, size)
                self.assertEqual(s.get_size(), size)
                mid = s.get_at((size[0] // 2, size[1] // 2))
                self.assertGreater(mid.a, 100, page)                  # the veil (and the outline) cover the middle
        self.assertGreater(mh.symbol().get_width(), 20)
        del pygame

    def test_sooner_and_bigger_on_the_sp(self):
        """Owner 2026-11-28: "can they pop up sooner and have bigger font on the Sp?" """
        self.assertLessEqual(mh.OVERLAY_AFTER, 0.45)
        self.assertLess(mh.SYMBOL_AFTER, mh.OVERLAY_AFTER)
        self.assertGreaterEqual(mh.TEXT, 14)

    def test_everything_fits_720x480_without_overlapping(self):
        import pygame
        screen = pygame.Rect(0, 0, 720, 480).inflate(-8, -8)          # at least 4 px from every edge
        for page in mh.PAGES:
            mh.overlay(page, (720, 480))
            got = mh.LAYOUT[(page, (720, 480), 100)]
            parts = [("title", got["title"]), ("outline", got["outline"]), ("card", got["card"])]
            parts += [("plate %d" % i, r) for i, r in enumerate(got["plates"])]
            for name, r in parts:
                self.assertTrue(screen.contains(r), (page, name, r))
            for i, (a, ra) in enumerate(parts):
                for b, rb in parts[i + 1:]:
                    self.assertFalse(ra.colliderect(rb), (page, a, ra, b, rb))
            self.assertEqual(len(got["plates"]), sum(len(c) for c in mh.PAGES[page][1:]))
            o, t, card = got["outline"], got["title"], got["card"]
            above, below = o.top - t.bottom - 18, card.top - 10 - o.bottom          # (18 / 10: the title's bar and the space kept by the card)
            self.assertLessEqual(abs(above - below), 1, (page, above, below))     # centred between them (owner, 2026-11-28)
        self.assertFalse(hasattr(mh, "ALONE"))                                     # no volume row on the card (owner, 2026-11-28)
        del pygame

    def test_drawn_in_a_real_frame(self):
        app = self.app
        app.input.down.add("menu")
        app.menu_held.update(app, time.monotonic() - 1.0)
        self.assertEqual(app.menu_held.stage(time.monotonic()), "overlay")
        app.render()
        px = app.canvas.get_at((app.canvas.get_width() // 2, app.canvas.get_height() // 2))
        self.assertLess(sum(px[:3]), 3 * 120)                         # darkened under the veil


if __name__ == "__main__":
    unittest.main()
