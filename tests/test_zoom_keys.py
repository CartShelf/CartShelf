"""PC: Ctrl + "+" / "-" change the Games / Systems size one step, without going round (owner, 2026-11-26); C keeps its round."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import menus, rom_setup  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class Keys(unittest.TestCase):
    profile = "pc"

    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        (base / "roms" / "snes").mkdir(parents=True)
        (base / "roms" / "snes" / "Alpha.sfc").write_bytes(b"x")
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pygame.mouse, "set_visible")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.a = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, profile=self.profile), headless=True)
        self.a.mode, self.a.menu = "home", None
        self.a.enter_shelf([s.id for s in self.a.shelves].index("snes"))

    def test_bigger_and_smaller_without_going_round(self):
        a = self.a
        a.cfg.games_zoom = "normal"
        for d, want in ((1, "large"), (1, "largest"), (1, "largest"), (-1, "large"), (-1, "normal"), (-1, "small"), (-1, "smallest"), (-1, "smallest")):
            a.step_zoom(d)
            self.assertEqual(a.cfg.games_zoom, want)
        self.assertIn("smallest", a.toast[0].lower())

    def test_the_systems_page_has_its_own(self):
        a = self.a
        a.mode = "home"
        a.cfg.systems_zoom = "normal"
        a.step_zoom(-1)
        self.assertEqual((a.cfg.systems_zoom, a.cfg.games_zoom), ("small", a.cfg.games_zoom))

    def test_only_on_a_shelf_or_the_systems_page_on_the_pc(self):
        a = self.a
        self.assertTrue(a.zoom_keys_here())
        a.menu = menus.main_menu(a).load()
        self.assertFalse(a.zoom_keys_here())
        a.menu = None
        a.entry = object()
        self.assertFalse(a.zoom_keys_here())
        a.entry = None
        a.build = "lite"
        self.assertFalse(a.zoom_keys_here())

    def test_the_keys(self):
        self.assertEqual(set(App.ZOOM_IN), {pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS})
        self.assertEqual(set(App.ZOOM_OUT), {pygame.K_MINUS, pygame.K_KP_MINUS})
        src = open(App.__module__.replace(".", "/") + ".py", encoding="utf-8").read() if os.path.exists("cartshelf/app.py") else ""
        if src:
            i, j = src.index("self.ZOOM_IN + self.ZOOM_OUT"), src.index("K_KP0) and event.mod & pygame.KMOD_CTRL")
            self.assertLess(i, j)                                    # before Ctrl + 0, and before the keys reach the buttons
            self.assertLess(i, src.index("elif self.pointer is not None and event.type in self.pointer.EVENTS"))


if __name__ == "__main__":
    unittest.main()
