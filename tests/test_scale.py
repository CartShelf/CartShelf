"""cartshelf/scale.py (project B, 2026-11-22): px / pxf are the identity at S == 1 (the SP never changes), and the
PC's developer switch gives a 1280x720 canvas at 1.5."""
import os
import tempfile
import unittest
from unittest import mock

from cartshelf import scale
from cartshelf.config import load_config


class ScaleTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(scale.set_scale, 1.0)

    def test_identity_at_one(self):
        scale.set_scale(1)
        for n in (0, 1, 7, 720, -3, 12.5, 0.25):
            self.assertIs(scale.px(n), n)            # the very same object: same value, same type
            self.assertIs(scale.pxf(n), n)

    def test_one_and_a_half(self):
        scale.set_scale(1.5)
        self.assertEqual(scale.px(20), 30)
        self.assertEqual(scale.px(7), 10)            # rounded (10.5 -> 10, Python's round)
        self.assertEqual(scale.px(9), 14)            # 13.5 -> 14
        self.assertIsInstance(scale.px(12.5), int)
        self.assertEqual(scale.pxf(12.5), 18.75)

    def test_bad_scale_is_one(self):
        for bad in (0, -2, None):
            scale.set_scale(bad)
            self.assertEqual(scale.S, 1.0)

    def test_canvas_sizes(self):
        self.assertEqual(scale.canvas_size(852, 480, 1.5), (1280, 720))   # exactly 16:9
        self.assertEqual(scale.canvas_size(720, 480, 1.5), (1080, 720))
        self.assertEqual(scale.canvas_size(852, 480, 1), (852, 480))


class PenTests(unittest.TestCase):
    def setUp(self):
        import pygame
        self.pg = pygame

    def draw_all(self, s, d):
        d.rect((200, 10, 10), (2, 3, 20, 9), 2, border_radius=3)
        d.rect((10, 200, 10), (5, 5, 4, 4))
        d.ellipse((10, 10, 200), (10, 2, 12, 8), 1)
        d.circle((90, 90, 90), (30, 10), 6, 2)
        d.line((250, 250, 0), (0, 15), (39, 18), 2)
        d.lines((0, 250, 250), True, [(1, 1), (8, 3), (4, 9)], 1)
        d.aaline((250, 0, 250), (0, 0), (39, 19))
        d.polygon((120, 60, 30), [(20, 12), (30, 19), (12, 19)])
        d.arc((60, 120, 30), (24, 2, 14, 14), 0.2, 2.5, 2)

    def test_identical_to_pygame_draw_at_one(self):
        pg = self.pg
        a = pg.Surface((40, 20), pg.SRCALPHA)
        b = pg.Surface((40, 20), pg.SRCALPHA)

        class Direct:
            def __getattr__(self, name):
                fn = getattr(pg.draw, name)
                return lambda *args, **kw: fn(a, *args, **kw)
        self.draw_all(a, Direct())
        self.draw_all(b, scale.Pen(b, 1))
        b.set_at((39, 0), (1, 2, 3))
        scale.Pen(a, 1).pixel(39, 0, (1, 2, 3))
        self.assertEqual(pg.image.tobytes(a, "RGBA"), pg.image.tobytes(b, "RGBA"))

    def test_neighbours_still_touch_at_one_and_a_half(self):
        pg = self.pg
        s = pg.Surface((30, 3))
        s.fill((0, 0, 0))
        pen = scale.Pen(s, 1.5)
        for i in range(10):                              # ten 1-unit cells side by side: no gaps, no overlaps
            pen.rect((255, 255, 255) if i % 2 else (128, 128, 128), (i, 0, 1, 1))
        row = [s.get_at((x, 0))[:3] for x in range(15)]
        self.assertNotIn((0, 0, 0), row)
        self.assertEqual(row.count((255, 255, 255)) + row.count((128, 128, 128)), 15)
        pen.pixel(12, 1, (9, 9, 9))
        self.assertEqual(s.get_at((18, 2))[:3], (9, 9, 9))

    def test_sizes(self):
        scale.set_scale(1)
        self.assertEqual(scale.size(36, 16), (36, 16))
        scale.set_scale(1.5)
        self.assertEqual(scale.size(36, 16), (54, 24))
        scale.set_scale(1)


class TrimTests(unittest.TestCase):
    """scale.trim (PC speed fix 3): the handheld's count rule unchanged; a byte budget only above 1x."""

    def setUp(self):
        import pygame
        self.pg = pygame
        self.addCleanup(scale.set_scale, 1.0)

    def cache(self, n, size=(512, 512)):
        from collections import OrderedDict
        return OrderedDict((i, self.pg.Surface(size, self.pg.SRCALPHA)) for i in range(n))   # 1 MB each

    def test_at_one_only_the_count_counts(self):
        scale.set_scale(1)
        c = self.cache(12)
        scale.trim(c, 10, budget_mb=1)
        self.assertEqual(list(c), list(range(2, 12)))        # the two oldest went, as popitem(last=False) did

    def test_above_one_the_bytes_count_too(self):
        scale.set_scale(1.5)
        c = self.cache(12)
        scale.trim(c, 10, budget_mb=5)
        self.assertEqual(list(c), list(range(7, 12)))        # 5 x 1 MB kept, the newest

    def test_kept_keys_are_never_dropped(self):
        scale.set_scale(1.5)
        c = self.cache(6)
        c["_desk"] = self.pg.Surface((512, 512), self.pg.SRCALPHA)
        c.move_to_end("_desk", last=False)
        scale.trim(c, 100, budget_mb=2, keep={"_desk"})
        self.assertIn("_desk", c)
        self.assertEqual(len(c), 2)


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.addCleanup(scale.set_scale, 1.0)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = tmp.name

    def load(self, profile, env=None):
        with mock.patch.dict(os.environ, {"CARTSHELF_DRAW_SCALE": env} if env else {}, clear=False):
            if not env:
                os.environ.pop("CARTSHELF_DRAW_SCALE", None)
            return load_config(None, self.data, dry_run=True, profile=profile)

    def test_handheld_and_dev_run_draw_at_one(self):
        for profile in ("rg34xx-sp", "desktop-dev"):
            cfg = self.load(profile)
            self.assertEqual((cfg.width, cfg.height, cfg.draw_scale, scale.S), (720, 480, 1.0, 1.0), profile)

    def test_the_pc_build_draws_at_1280x720(self):
        """Project B step 9 (owner: "YES, switch the PC to 1280x720", 2026-11-22)."""
        cfg = self.load("pc")
        self.assertEqual((cfg.width, cfg.height, cfg.draw_scale, scale.S), (1280, 720, 1.5, 1.5))

    def test_developer_switch_on_the_pc(self):
        cfg = self.load("pc", "1")                    # today's 852x480 look, for comparing
        self.assertEqual((cfg.width, cfg.height, cfg.draw_scale, scale.S), (852, 480, 1.0, 1.0))
        cfg = self.load("pc")                         # the next load without it: the profile's 1.5 again
        self.assertEqual((cfg.width, scale.S), (1280, 1.5))

    def test_android_width_from_the_screen(self):
        """Profile width 0 = from the display (Android, owner 2026-11-23); the Android session's screen cases."""
        cases = {(1920, 1080): ("wide", 1280, 720), (2520, 1080): ("wide", 1680, 720),
                 (948, 1048): ("compact", 1080, 1192), (960, 720): ("compact", 1080, 808),
                 (1080, 2520): ("compact", 1080, 2520)}
        for screen, (layout, w, h) in cases.items():
            cfg = load_config(None, self.data, dry_run=True, profile="android", screen_size=screen)
            self.assertEqual((cfg.layout, cfg.width, cfg.height, scale.S), (layout, w, h, 1.5), screen)
        cfg = load_config(None, self.data, dry_run=True, profile="android")     # no screen yet: 16:9
        self.assertEqual((cfg.layout, cfg.width, cfg.height), ("wide", 1280, 720))

    def test_units_match_the_android_rule(self):
        from cartshelf import profiles
        self.assertEqual(profiles.units_for(2520, 1080), ("wide", (1120, 480)))
        self.assertEqual(profiles.units_for(1080, 2520), ("compact", (720, 1680)))
        self.assertEqual(profiles.units_for(720, 720), ("compact", (720, 720)))
        self.assertEqual(profiles.units_for(1240, 1080), ("compact", (720, 627)))

    def test_screen_size_changes_nothing_for_the_other_profiles(self):
        for profile, size in (("rg34xx-sp", (720, 480)), ("desktop-dev", (720, 480)), ("pc", (1280, 720))):
            cfg = load_config(None, self.data, dry_run=True, profile=profile, screen_size=(2520, 1080))
            self.assertEqual(((cfg.width, cfg.height), cfg.layout), (size, "wide"), profile)

    def test_secrets_dir(self):
        cfg = load_config(None, self.data, dry_run=True, profile="pc")
        self.assertEqual(cfg.secrets_dir, cfg.data_dir)                    # everywhere by default
        with mock.patch.dict(os.environ, {"CARTSHELF_SECRETS_DIR": os.path.join(self.data, "private")}):
            cfg = load_config(None, self.data, dry_run=True, profile="android", screen_size=(1920, 1080))
        self.assertEqual(str(cfg.secrets_dir), os.path.join(self.data, "private"))
        self.assertNotEqual(cfg.secrets_dir, cfg.data_dir)

    def test_never_on_the_handheld(self):
        cfg = self.load("rg34xx-sp", "1.5")
        self.assertEqual((cfg.width, cfg.height, scale.S), (720, 480, 1.0))

    def test_nonsense_is_ignored(self):
        cfg = self.load("pc", "big")
        self.assertEqual((cfg.width, scale.S), (1280, 1.5))   # the profile's own scale

if __name__ == "__main__":
    unittest.main()
