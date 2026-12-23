"""#26 (a) and (b), owner 2026-11-23: no line along the opening's top, every console; the click flash of Wii / Wii U / PS3 only going in."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import bars, scale, shelf_fx  # noqa: E402
from cartshelf.anim import Fx  # noqa: E402

ALL = list(bars.CONSOLE_BARS) + list(bars.BAY_STYLES)


def old_rim(surf, spec, colour):
    bars._draw_entry(surf, spec, colour, 2)


class RimTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.display.set_mode((16, 16))
        self.addCleanup(scale.set_scale, scale.S)
        self.addCleanup(bars._console_bars.clear)
        bars._console_bars.clear()

    def layers(self, sid, width, W):
        bars._console_bars.clear()
        new = bars._console_layers(sid, width, W)
        bars._console_bars.clear()
        with mock.patch.object(bars, "_draw_rim", old_rim):
            old = bars._console_layers(sid, width, W)
            for name in ("back", "front", "plugged"):           # (made when asked for: with the old rim)
                old[name]
            return new, old

    def test_only_the_top_edge_changed(self):
        for s, W in ((1.0, 720), (1.5, 1280), (2.25, 2520)):
            scale.set_scale(s)
            edge = scale.px(2)
            for sid in ALL:
                new, old = self.layers(sid, None, W)
                self.assertEqual({k: v for k, v in new.items() if k in ("notch", "text", "text_mid")},
                                 {k: v for k, v in old.items() if k in ("notch", "text", "text_mid")})
                self.assertEqual(pygame.image.tobytes(new["back"], "RGBA"), pygame.image.tobytes(old["back"], "RGBA"), sid)
                for name in ("front", "plugged"):
                    a, b = new[name], old[name]
                    below = pygame.Rect(0, edge, a.get_width(), a.get_height() - edge)
                    self.assertEqual(pygame.image.tobytes(a.subsurface(below), "RGBA"),
                                     pygame.image.tobytes(b.subsurface(below), "RGBA"), (s, sid, name))

    def test_the_openings_top_is_open(self):
        for sid in ALL:
            new, old = self.layers(sid, None, 720)
            rect = bars._entry_rect(bars._bay_spec(sid) if sid in bars.BAY_STYLES else bars.CONSOLE_BARS[sid], 720)
            self.assertNotEqual(new["plugged"].get_at((rect.left + 20, 0)), old["plugged"].get_at((rect.left + 20, 0)), sid)
            for y in (0, 1):
                self.assertEqual(new["front"].get_at((rect.centerx, y)).a, 0, sid)             # a cart shows through
                self.assertEqual(old["front"].get_at((rect.centerx, y)).a, 255, sid)           # (it was a line)
            self.assertEqual(new["front"].get_at((rect.left, rect.h // 3)).a, 255, sid)        # its side is still there

    def test_fitted_openings_too(self):
        for sid in ("nes", "gba", "n64"):
            new, _ = self.layers(sid, 180, 720)
            self.assertEqual(new["front"].get_at((360, 0)).a, 0)


class FlashTests(unittest.TestCase):
    def flash(self, kind, sid, p):
        st = {"x": 360, "h": 200, "w": 200, "rest_cy": 230, "cy": 230, "zoom": 1.0, "angle": 0.0}
        return shelf_fx._slot_focus(st, Fx(kind, 0.0, 1.0, "k", {}), p, "disc", 720, 480, 60, 240, 8, sid=sid)["flash"]

    def test_wii_wiiu_ps3_only_going_in(self):
        for sid in ("wii", "wiiu", "ps3"):
            self.assertGreater(self.flash("insert", sid, 0.8), 0.5, sid)
            self.assertEqual(max(self.flash("eject", sid, p / 100) for p in range(100)), 0.0, sid)
        for sid in ("psx", "dreamcast", "ps2", None):
            self.assertGreater(self.flash("eject", sid, 0.13), 0.5, sid)


if __name__ == "__main__":
    unittest.main()
