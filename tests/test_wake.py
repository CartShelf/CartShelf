"""#12: the console wakes up (wake.py)."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import motion, pointer, wake  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


def pixels(s):
    return pygame.image.tobytes(s, "RGB")


class Base(unittest.TestCase):
    MOVES = ("wake",)
    SIZE = (720, 480)
    BUILD = "pc"                       # what motion.build says: "lite" = no dive

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        for sid, ext in (("gba", "gba"), ("snes", "sfc"), ("psx", "cue")):
            (base / "roms" / sid).mkdir(parents=True)
            for n in ("Alpha", "Bravo", "Cargo"):
                (base / "roms" / sid / f"{n}.{ext}").write_bytes(b"x")
        self.clock = 1000.0
        for target, name, value in ((motion, "MOVES", {"lite": self.MOVES, "pc": self.MOVES, "android": ()}),
                                    (motion, "now", lambda: self.clock), (motion, "build", lambda cfg: self.BUILD), (wake, "SLOW", 9e9)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.app = a = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1), headless=True)
        self.addCleanup(pygame.quit)
        a.cfg.motion = "full"
        if self.SIZE != (720, 480):
            a.canvas = pygame.Surface(self.SIZE)
            a.cfg.width, a.cfg.height = self.SIZE
            a.renderer = type(a.renderer)(a.cfg, a.theme)
        for g in a.all_games():
            a.renderer.art._base(g)
        a.renderer.art.scaled.clear()
        self.home("gba")

    def home(self, sid):
        a = self.app
        a.mode, a.home_i = "home", [s.id for s in a.shelves].index(sid)
        a.home_cam = float(a.home_i)
        a.t += 10
        a.fx.clear()
        self.page = self.settled()

    def frame(self):
        self.app.toast = None
        self.app.renderer.draw(self.app.canvas, self.app)
        return pixels(self.app.canvas)

    def settled(self):
        same, last = 0, None
        for _ in range(200):
            got = self.frame()
            same = same + 1 if got == last else 0
            last = got
            if same == 12:
                break
            time.sleep(0.004)
        return last

    def film(self, n=8):
        m, seen = self.app.waking, []
        for _ in range(n):
            seen.append(self.frame())
            self.assertIs(self.app.waking, m)
            self.clock += m.seconds / n
        self.clock += 0.01
        return seen

    def look(self):
        return self.app.waking.look


class WakeTests(Base):
    def test_a_screen_glows_and_dives(self):
        self.app.on_action("a")
        m = self.app.waking
        self.assertEqual((self.look(), m.seconds, m.dive), ("gba", 0.34, True))
        self.assertTrue(self.app.animating)
        seen = self.film()
        self.assertEqual(seen[0], self.page)                          # it starts as the Systems page
        self.assertEqual(len(set(seen)), 8)
        self.app.t += 0.34
        self.frame()
        self.assertIsNone(self.app.waking)
        self.assertEqual(self.app.shelf.id, "gba")

    def test_the_carts_fall_once_the_glow_is_over(self):
        for sid, late in (("gba", 0.24), ("snes", 0.16)):
            self.home(sid)
            self.app.on_action("a")
            fx = next(f for f in self.app.fx.items if f.kind == "enter")
            self.assertAlmostEqual(fx.start - self.app.t, late)

    def test_a_light_or_neither_is_shorter(self):
        for sid in ("snes", "psx", "all"):
            self.home(sid)
            self.app.on_action("a")
            m = self.app.waking
            self.assertEqual((m.seconds, m.dive), (0.16, False))
            self.frame()
            self.clock += 0.1
            self.assertNotEqual(self.frame(), self.page)
            self.clock += 0.1
            self.frame()
            self.assertIsNone(self.app.waking)

    def test_calm_glows_only(self):
        self.app.cfg.motion = "calm"
        self.app.on_action("a")
        self.assertEqual((self.app.waking.seconds, self.app.waking.dive), (0.16, False))
        seen = self.film()
        self.assertEqual(seen[0], self.page)
        self.assertNotEqual(seen[5], seen[0])

    def test_off(self):
        self.app.cfg.animations = False
        self.app.on_action("a")
        self.assertIsNone(self.app.waking)
        self.assertEqual(self.app.mode, "shelf")

    def test_a_press_is_the_shelfs_at_once(self):
        self.app.on_action("a")
        self.frame()
        self.app.on_action("right")
        self.assertIsNone(self.app.waking)
        self.assertEqual(self.app.index, 1)
        fx = next(f for f in self.app.fx.items if f.kind == "enter")
        self.assertEqual(fx.start, self.app.t)
        self.home("snes")
        self.app.on_action("a")
        self.frame()
        self.app.on_action("b")
        self.assertEqual((self.app.mode, self.app.waking), ("home", None))

    def test_a_page_over_it_ends_it(self):
        self.app.on_action("a")
        self.frame()
        self.app.menu = mock.Mock()
        self.assertFalse(wake.running(self.app))
        self.app.menu = None
        self.assertIsNone(self.app.waking)

    def test_other_ways_to_a_shelf_have_none(self):
        self.app.enter_shelf(self.app.home_i)
        self.assertIsNone(self.app.waking)

    def test_own_photos_are_only_brighter(self):
        c = self.app.renderer.consoles
        with tempfile.TemporaryDirectory() as d:
            pygame.image.save(pygame.Surface((300, 200)), str(Path(d) / "gba.png"))
            c.own.insert(0, d)
            c.forget("gba")
            self.app.on_action("a")
            c.own.pop(0)
        self.assertEqual((self.look(), self.app.waking.dive), ("", False))

    def test_too_slow_is_the_shelf_at_once(self):
        self.app.on_action("a")
        self.frame()
        self.clock += 0.15
        with mock.patch.object(wake, "SLOW", -1.0):
            got = self.frame()
        self.assertIsNone(self.app.waking)
        self.assertEqual(got, self.frame())

    def test_a_click_meanwhile_is_the_shelfs(self):
        with mock.patch.object(pointer, "ACTIVE", [True]):
            self.addCleanup(pointer._hits.clear)
            self.addCleanup(pointer._shown.clear)
            self.app.on_action("a")
            for _ in range(4):
                self.frame()
                waking = [(tuple(r), k, a) for r, k, a in pointer._hits]
                self.clock += 0.07
            self.assertIsNotNone(self.app.waking)
            wake.drop(self.app)
            self.app.fx.clear()
            self.frame()
            shelf = [(tuple(r), k, a) for r, k, a in pointer._hits]
        items = [h for h in shelf if h[1] == "item"]
        self.assertTrue(items)
        self.assertEqual([h for h in waking if h[1] == "item"], items)
        self.assertEqual([h[1:] for h in waking], [h[1:] for h in shelf])

    def test_the_glow_is_made_once(self):
        with mock.patch.object(wake, "picture", wraps=wake.picture) as made:
            wake._glows.clear()
            for _ in range(2):
                self.home("gba")
                self.app.on_action("a")
                self.film(3)
                self.frame()
        self.assertEqual(made.call_count, 1)


class WideTests(WakeTests):
    SIZE = (852, 480)


class UprightTests(WakeTests):
    SIZE = (480, 900)


class SpTests(Base):
    BUILD = "lite"

    def test_no_dive(self):
        self.app.on_action("a")
        self.assertEqual((self.app.waking.seconds, self.app.waking.dive), (0.16, False))
        self.assertEqual(self.film()[0], self.page)


class OffTests(Base):
    MOVES = ()

    def test_none(self):
        self.app.on_action("a")
        self.assertIsNone(self.app.waking)
        self.assertEqual(next(f for f in self.app.fx.items if f.kind == "enter").start, self.app.t)


class PictureTests(Base):
    def test_every_drawn_console(self):
        c = self.app.renderer.consoles
        for sid in list(wake.SCREENS) + [s for s in wake.LIGHTS if s not in wake.SCREENS]:
            self.assertEqual(wake.drawn_look(self.app, sid), sid)
            pic = c.get_exact(sid, 120)
            glow, rect = wake.picture(c._base(sid), pic, sid)
            self.assertEqual(glow.get_size(), pic.get_size())
            self.assertEqual(rect is not None, sid in wake.SCREENS, sid)
            self.assertGreater(max(glow.get_at((x, y)).a for x in range(0, glow.get_width(), 2) for y in range(0, 120, 2)), 60, sid)
            for x, y in ((0, 0), (glow.get_width() - 1, 0)):          # nothing of it beside the console
                self.assertLessEqual(glow.get_at((x, y)).a, pic.get_at((x, y)).a, sid)
            if rect is not None:
                f = wake.SCREENS[sid][0]
                w, h = pic.get_size()
                for a, b in zip(rect, (f[0] * w, f[1] * h, f[2] * w, f[3] * h)):
                    self.assertAlmostEqual(a, b, delta=3, msg=sid)
                self.assertGreater(sum(glow.get_at((rect.x + 4, rect.y + 4))[:3]), 600, sid)

    def test_brighter(self):
        pic = self.app.renderer.consoles.get_exact("psx", 120)
        got = wake.brighter(pic)
        self.assertGreater(sum(got.get_at((60, 60))[:3]), sum(pic.get_at((60, 60))[:3]))
        self.assertEqual(got.get_at((0, 0)).a, pic.get_at((0, 0)).a)


if __name__ == "__main__":
    unittest.main()
