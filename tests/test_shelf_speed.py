"""Shelf scrolling speed (2026-11-21, pico8 shelf 95th 38 ms on the RG SP): moving carts are
drawn from their resting size (selected, or a dimmed neighbour) with a plain resize, with at
most one smooth resize per frame and never on top of a cart build."""
import os
import sys
import time
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class ShelfSpeedTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        roms = base / "roms" / "gba"
        roms.mkdir(parents=True)
        for i in range(6):
            (roms / f"Game {i}.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1)
        self.app = App(cfg, headless=True)
        from cartshelf import art
        self.art_mod = art
        self.cache = self.app.renderer.art
        self.games = next(s for s in self.app.shelves if s.id == "gba").games
        self.saved_draft = art.DRAFT[0]

    def tearDown(self):
        import pygame
        self.art_mod.DRAFT[0] = self.saved_draft
        pygame.quit()
        self.tmp.cleanup()

    def test_rest_sizes_are_the_selected_and_neighbour_heights(self):
        from cartshelf.ui import NEIGHBOUR, box_height
        top = box_height("gba")
        self.assertAlmostEqual(self.cache.rest_size("gba", False), top)
        self.assertAlmostEqual(self.cache.rest_size("gba", True), top * NEIGHBOUR)

    def test_moving_frames_smooth_resize_at_most_once_and_sizes_are_right(self):
        art, cache = self.art_mod, self.cache
        cache.clear()
        art.DRAFT[0] = True                       # everything moving
        total = 0
        for frame in range(40):
            cache.begin_frame()
            for i, g in enumerate(self.games):
                for h, dim in ((150 + frame + i * 7, False), (110 + frame, True)):
                    q = max(8, int(round(h / 4)) * 4)
                    self.assertEqual(cache.get(g, h, dim=dim).get_height(), q)
            self.assertLessEqual(art.STATS["resize"], 1, f"frame {frame}")
            if cache.built_last:
                self.assertEqual(art.STATS["resize"], 0, "smooth resize on top of a build")
            total += art.STATS["resize"]
        self.assertLessEqual(total, 2 * len(self.games))   # each cart: its two resting sizes

    def test_idle_prefetch_readies_resting_sizes(self):
        """While idle, the carts around the selection get their resting sizes, so a single
        press has no smooth resize left (the SP's slow frames were presses after a pause)."""
        cache = self.cache
        cache.clear()
        games = self.games[:4]
        for _ in range(400):
            cache.begin_frame()
            if not cache.prefetch(games, selectable=2):
                break
            time.sleep(0.005)                      # (printed carts come from the label threads too)
        for n, g in enumerate(games):
            dims = (True, False) if n < 2 else (True,)
            for dim in dims:
                self.assertIn((g.key, cache._rest_q(g, dim), dim), cache.scaled, (g.title, dim))
        cache.begin_frame()
        self.assertFalse(cache.prefetch(games, selectable=2))   # nothing left to do

    def test_blank_cart_picture_is_scaled_once_per_size(self):
        art = self.art_mod
        art._template_scaled.clear()
        self.cache.clear()
        art.DRAFT[0] = False
        for g in self.games:
            self.cache.begin_frame()
            self.cache.get(g, 200)
        if art.template("gba") is not None:
            self.assertEqual(len([k for k in art._template_scaled if k[0] == "gba"]), 1)


if __name__ == "__main__":
    unittest.main()
