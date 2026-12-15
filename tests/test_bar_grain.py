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


class KeptGrainTests(unittest.TestCase):
    """The grain map kept on the card (SP timing 2026-12-03: 159 ms in every new process, so in every return after a game)."""

    def setUp(self):
        import tempfile
        pygame.init()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "cache"
        bars.DISK[0] = self.folder
        self.addCleanup(bars.DISK.__setitem__, 0, None)
        bars._grain_maps.clear()
        self.addCleanup(bars._grain_maps.clear)
        self.H = bars.LAYER_H

    def bodies(self):
        return [pygame.image.tobytes(bars._body_layer(spec), "RGBA") for spec in (bars.CONSOLE_BARS["gba"], bars.CONSOLE_BARS["snes"])]

    def test_made_once_then_read_back_the_same_without_the_maths(self):
        made = self.bodies()
        files = list(self.folder.glob("bars-grain-720x*.bin"))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].stat().st_size, len(bars._GRAIN_MAGIC) + 8 + 2 * 720 * self.H * 3)
        bars._grain_maps.clear()                                            # a new process
        from unittest import mock
        with mock.patch.object(bars.random, "Random", side_effect=AssertionError("made again")):
            self.assertEqual(self.bodies(), made)                           # the same pixels, read back

    def test_a_damaged_missing_or_other_size_file_makes_it_again(self):
        made = self.bodies()
        path = next(self.folder.glob("bars-grain-*.bin"))
        for bad in (path.read_bytes()[:-1], b"CSGRN1" + b"\0" * 40, b""):
            path.write_bytes(bad)
            bars._grain_maps.clear()
            self.assertEqual(self.bodies(), made)
            self.assertEqual(path.stat().st_size, len(bars._GRAIN_MAGIC) + 8 + 2 * 720 * self.H * 3)   # written whole again
        path.unlink()
        bars._grain_maps.clear()
        self.assertEqual(self.bodies(), made)
        self.assertTrue(path.exists())

    def test_a_change_to_bars_py_makes_it_again_and_the_old_one_goes(self):
        self.bodies()
        old = next(self.folder.glob("bars-grain-*.bin"))
        from unittest import mock
        real = Path.read_bytes
        with mock.patch.object(Path, "read_bytes", lambda p: real(p) + (b"# changed" if p.name == "bars.py" else b"")):
            bars._grain_maps.clear()
            self.bodies()
        now = [p.name for p in self.folder.glob("bars-grain-*.bin")]
        self.assertEqual(len(now), 1)                                       # made again under a new key; the old one gone
        self.assertNotEqual(now, [old.name])

    def test_no_folder_memory_only_and_a_write_failure_is_quiet(self):
        bars.DISK[0] = None
        made = self.bodies()
        self.assertFalse(self.folder.exists())
        bars.DISK[0] = self.folder
        self.folder.parent.joinpath("cache").write_text("a file where the folder should be")
        bars._grain_maps.clear()
        with self.assertLogs("cartshelf.bars", "WARNING"):
            self.assertEqual(self.bodies(), made)

    def test_the_app_keeps_it_only_outside_headless_runs(self):
        import tempfile
        from cartshelf.app import App
        from cartshelf.config import load_config
        with tempfile.TemporaryDirectory() as d:
            roms = Path(d) / "roms"
            (roms / "gb").mkdir(parents=True)
            (roms / "gb" / "A.gb").write_bytes(b"x")
            App(load_config(str(roms), str(Path(d) / "data"), dry_run=True, windowed=True), headless=True).renderer.art.stop(10.0)
            self.assertIsNone(bars.DISK[0])
            pygame.quit()


if __name__ == "__main__":
    unittest.main()
