"""The bottom bars' plastic grain in one multiply (2026-11-22, owner chose B; SP: the speck-by-speck grain was 77 %
of an 8 s start-up). It must look like the old grain: the same specks, every channel within a few levels."""
import os
import random
import sys
import time
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import bars  # noqa: E402
from cartshelf.scene import _shade, _vgrad  # noqa: E402


def old_body(spec, W=720):
    """The grain as it was drawn before (bars._body_layer up to 2026-11-22)."""
    rng = random.Random(11)
    body = spec["body"]
    H = bars.LAYER_H
    s = pygame.Surface((W, H), pygame.SRCALPHA)
    s.blit(_vgrad(W, H, _shade(body, 1.12), _shade(body, 0.82)), (0, 0))
    for _ in range(W * H // 6):
        x, y = rng.randrange(W), rng.randrange(H)
        s.set_at((x, y), _shade(s.get_at((x, y)), rng.uniform(0.94, 1.06)))
    bars._hline(s, _shade(body, 0.45), 0)
    bars._hline(s, _shade(body, 1.5), 1)
    bars._hline(s, _shade(body, 1.22), 2)
    bars._hline(s, _shade(body, 0.7), bars.LAYER_H - 1)
    return s


class GrainTests(unittest.TestCase):
    def setUp(self):
        pygame.init()

    def test_looks_like_the_old_grain_for_every_console(self):
        for sid, spec in bars.CONSOLE_BARS.items():
            a = pygame.image.tobytes(old_body(spec), "RGBA")
            b = pygame.image.tobytes(bars._body_layer(spec), "RGBA")
            diffs = [abs(x - y) for x, y in zip(a, b)]
            self.assertLessEqual(max(diffs), 12, sid)                       # never more than a few levels
            self.assertLess(sum(diffs) / len(diffs), 1.5, sid)              # and on average about one

    def test_the_grain_is_made_once_a_size_and_bodies_are_quick(self):
        spec = bars.CONSOLE_BARS["snes"]
        bars._grain_maps.clear()
        bars._body_layer(spec)
        self.assertTrue(any(k[:2] == (720, bars.LAYER_H) for k in bars._grain_maps))
        t = time.perf_counter()
        for _ in range(20):
            bars._body_layer(spec)
        each = (time.perf_counter() - t) / 20
        t = time.perf_counter()
        for _ in range(3):
            old_body(spec)
        before = (time.perf_counter() - t) / 3
        self.assertLess(each, before / 5)                                   # at least 5x quicker (~90x here)

    def test_same_every_time(self):
        spec = bars.CONSOLE_BARS["gba"]
        bars._grain_maps.clear()
        a = pygame.image.tobytes(bars._body_layer(spec), "RGBA")
        bars._grain_maps.clear()
        self.assertEqual(a, pygame.image.tobytes(bars._body_layer(spec), "RGBA"))


if __name__ == "__main__":
    unittest.main()
