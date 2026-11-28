"""#26 (c): the slot's door (slot_door.py)."""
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

from cartshelf import anim, bars, motion, shelf_fx, slot_door  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


def pixels(s):
    return pygame.image.tobytes(s, "RGB")


class Base(unittest.TestCase):
    MOVES = ("door",)
    SIZE = (720, 480)
    BUILD = "pc"
    BAR = "all"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        for sid, ext in (("nes", "nes"), ("n64", "z64"), ("snes", "sfc"), ("gba", "gba"), ("gb", "gb"), ("psx", "cue")):
            (base / "roms" / sid).mkdir(parents=True)
            for n in ("Alpha", "Bravo", "Cargo"):
                (base / "roms" / sid / f"{n}.{ext}").write_bytes(b"x")
        for target, name, value in ((motion, "MOVES", {"lite": self.MOVES, "pc": self.MOVES, "android": ()}),
                                    (motion, "build", lambda cfg: self.BUILD)):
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
        a.theme.bar_style, a.theme.bar_mode = "system", self.BAR
        a.renderer.reset_theme()
        for g in a.all_games():
            a.renderer.art._base(g)
        a.renderer.art.scaled.clear()
        slot_door.clear()

    def shelf(self, sid):
        a = self.app
        a.mode = "home"
        a.enter_shelf([s.id for s in a.shelves].index(sid))
        a.t += 10
        a.fx.clear()
        a.state.positions[sid] = 1
        a.cam = 1.0
        return self.settled()

    def frame(self):
        self.app.toast = None
        self.app.renderer.draw(self.app.canvas, self.app)
        return pixels(self.app.canvas)

    def settled(self):
        same, last = 0, None
        for _ in range(250):
            self.app.t += 0.0
            got = self.frame()
            same = same + 1 if got == last else 0
            last = got
            if same == 12:
                break
            time.sleep(0.004)
        return last

    def door(self):
        r = self.app.renderer
        return slot_door.state(self.app, r.theme, r.bar_system(self.app))

    def at(self, way, p):
        """The app at part `p` of the chosen game's insert / eject."""
        a = self.app
        a.fx.clear()
        kind = anim.kind_of(a.game.system.media)
        dur = (anim.INSERT if way == "insert" else anim.EJECT)[kind]
        a.fx.add(way, a.t - p * dur, dur, key=a.game.key)


class DoorTests(Base):
    def test_shut_at_rest(self):
        for sid, kind in (("nes", "raised"), ("snes", "inward"), ("n64", "double"), ("psx", "lid")):
            got = self.shelf(sid)
            self.assertEqual(self.door(), (kind, 0.0))
            self.app.cfg.motion = "calm"
            self.assertIsNone(self.door())
            self.assertNotEqual(self.settled(), got, sid)
            self.app.cfg.motion = "full"
        for sid in ("gba", "gb"):                                 # no door: as always
            got = self.shelf(sid)
            self.assertIsNone(self.door())
            self.app.cfg.motion = "calm"
            self.assertEqual(self.settled(), got, sid)
            self.app.cfg.motion = "full"

    def test_only_with_match_console(self):
        self.shelf("nes")
        for style in ("bay_dark", "charcoal"):
            self.app.theme.bar_style = style
            self.assertIsNone(self.door())

    def test_times(self):
        def o(kind, way, *ps):
            return [round(slot_door.opened(kind, way, p), 2) for p in ps]
        self.assertEqual(o("flap", "insert", 0.1, 0.2, 0.3, 0.44, 0.5, 0.56), [0.0, 0.5, 1.0, 1.0, 0.5, 0.0])
        self.assertEqual(o("flap", "eject", 0.18, 0.38, 0.54, 0.7), [0.0, 1.0, 1.0, 0.0])
        self.assertEqual(o("raised", "insert", 0.1, 0.2, 0.3, 1.0), [0.0, 0.5, 1.0, 1.0])
        self.assertEqual(o("raised", "eject", 0.0, 0.54, 0.7), [1.0, 1.0, 0.0])
        for kind in ("double", "inward"):
            self.assertEqual(o(kind, "insert", 0.22, 0.28, 0.34, 1.0), [0.0, 0.5, 1.0, 1.0])
            self.assertEqual(o(kind, "eject", 0.0, 0.52, 0.64, 1.0), [1.0, 1.0, 0.0, 0.0])
        self.assertEqual(o("lid", "insert", 0.06, 0.32, 0.66, 0.76), [0.0, 1.0, 1.0, 0.0])
        self.assertEqual(o("tray", "eject", 0.02, 0.22, 0.56, 0.76), [0.0, 1.0, 1.0, 0.0])

    def test_open_while_it_goes_through(self):
        """Nothing goes through a shut door: at the moment the cart or disc crosses the bar's edge, it is open."""
        for kind in set(slot_door.KIND.values()):
            disc = kind in ("lid", "tray")
            lo, hi = (0.42, 0.58) if disc else (0.34, 0.42)
            for p in (lo, (lo + hi) / 2, hi):
                self.assertGreater(slot_door.opened(kind, "insert", p), 0.95, kind)
            for p in ((0.24, 0.40, 0.54) if disc else (0.40, 0.46, 0.52)):
                self.assertGreater(slot_door.opened(kind, "eject", p), 0.95, kind)

    def test_frames_differ_as_it_opens(self):
        for sid in ("nes", "snes", "n64", "psx"):
            self.shelf(sid)
            seen = set()
            with mock.patch.object(shelf_fx, "_slot_focus", side_effect=lambda st, *a, **k: {"fade": 0.0, "bar": True, "quiet": True}):
                for p in (0.0, 0.17, 0.25, 0.29, 0.35):
                    self.at("insert", p)
                    self.frame()
                    h, w = self.SIZE[1], self.SIZE[0]
                    seen.add(pixels(self.app.canvas.subsurface((w // 2 - 100, h - 90, 200, 90))))
            self.assertGreaterEqual(len(seen), 3, sid)

    def test_after_the_return_it_is_shut(self):
        for sid in ("nes", "n64", "psx"):
            rest = self.shelf(sid)
            self.at("eject", 0.9999)
            self.assertEqual(self.door()[1], 0.0)
            self.app.fx.clear()
            self.assertEqual(self.settled(), rest)

    def test_the_carts_top_stays_out(self):
        for sid, part in (("nes", 0.50), ("n64", 0.58), ("snes", 0.60), ("gba", 0.22)):
            self.shelf(sid)
            r = self.app.renderer
            self.assertAlmostEqual(slot_door.top(self.app, r.theme, sid, 300.0), part)
            self.assertLess(slot_door.top(self.app, r.theme, sid, 34.0), part)       # it still reaches the opening's bottom
        for sid in ("gb", "psx", "switch", "nds", "n3ds", "gbc", "psp"):
            self.assertEqual(slot_door.top(self.app, r.theme, sid, 300.0), 0.0)
        st = {"h": 200, "w": 300, "x": 360, "rest_cy": 200}
        fx = mock.Mock(kind="insert")
        with_top, without = dict(st), dict(st)
        shelf_fx._cart_focus(with_top, fx, 0.6, 720, 480, 58, 214, 4, lambda tall: 0.5)
        shelf_fx._cart_focus(without, fx, 0.6, 720, 480, 58, 214, 4)
        self.assertAlmostEqual(with_top["cy"], 480 - 58)                             # half of it out
        self.assertGreater(without["cy"], with_top["cy"])

    def test_calm_and_off_are_as_before(self):
        for sid in ("nes", "n64", "psx"):
            self.shelf(sid)
            for setting in (("calm", True), ("full", False)):
                self.app.cfg.motion, self.app.cfg.animations = setting
                got = []
                for p in (0.2, 0.4, 0.5, 0.8):
                    self.at("insert", p)
                    got.append(self.frame())
                with mock.patch.object(slot_door, "wanted", return_value=False):
                    for p, g in zip((0.2, 0.4, 0.5, 0.8), got):
                        self.at("insert", p)
                        self.assertEqual(self.frame(), g)
            self.app.cfg.motion, self.app.cfg.animations = "full", True

    def test_no_flash_and_no_sudden_lid(self):
        self.shelf("psx")
        self.at("insert", 0.8)
        with mock.patch("pygame.draw.ellipse") as ellipse:
            self.frame()
        self.assertEqual([c for c in ellipse.call_args_list if c.args[1][:3] == (255, 244, 205)], [])
        self.at("insert", 0.71)
        self.assertTrue(0 < self.door()[1] < 1)

    def test_pictures_are_made_once(self):
        self.shelf("nes")
        for _ in range(2):
            for k in range(60):
                self.at("insert", k / 60)
                self.frame()
            n = len(slot_door._cache)
        for k in range(60):
            self.at("insert", k / 60)
            self.frame()
        self.assertEqual(len(slot_door._cache), n)


class WideTests(DoorTests):
    SIZE = (852, 480)


class UprightTests(Base):
    SIZE = (480, 900)

    def test_shut_at_rest(self):
        got = self.shelf("n64")
        self.assertEqual(self.door(), ("double", 0.0))
        self.app.cfg.motion = "calm"
        self.assertNotEqual(self.settled(), got)


class SlidingBarTests(Base):
    BAR = "off"

    def test_it_comes_up_shut(self):
        self.shelf("nes")
        self.at("insert", 0.08)
        self.assertEqual(self.door(), ("raised", 0.0))
        self.frame()


class SpTests(Base):
    BUILD = "lite"

    def test_few_steps(self):
        self.shelf("nes")
        seen = set()
        for k in range(101):
            self.at("insert", k / 100)
            seen.add(self.door()[1])
        self.assertEqual(len(seen), slot_door.LITE_STEPS + 1)


class OffTests(Base):
    MOVES = ()

    def test_none(self):
        for sid in ("nes", "n64", "psx"):
            got = self.shelf(sid)
            self.assertIsNone(self.door())
            self.app.cfg.motion = "calm"
            self.assertEqual(self.settled(), got)
            self.app.cfg.motion = "full"
            self.assertEqual(slot_door.top(self.app, self.app.theme, sid, 300.0), 0.0)


class PictureTests(Base):
    def test_every_console(self):
        for sid, kind in slot_door.KIND.items():
            layers = bars._console_layers(sid, None, 720)
            n = layers["notch"]
            depth = bars.CONSOLE_BARS[sid]["entry"][2]
            self.assertEqual(slot_door.plate(sid, n).get_size(), (n, depth))
            shut = slot_door.shut(layers, sid)
            self.assertIs(slot_door.shut(layers, sid), shut)
            self.assertEqual(shut.get_size(), layers["front"].get_size())
            mid = (360, depth // 3)
            self.assertEqual(layers["front"].get_at(mid).a, 0)
            self.assertEqual(shut.get_at(mid).a, 255, sid)
            for k in range(1, 15):
                o = k / 14
                f, b = slot_door.front(sid, n, kind, o), slot_door.back(sid, n, kind, o)
                if f is not None:
                    self.assertEqual(f.get_size(), (n, depth))
                if kind in ("double", "inward"):
                    self.assertIsNone(b)
                if o == 1:
                    self.assertIsNone(f)
                    self.assertEqual(b is not None, kind in ("flap", "raised", "lid", "tray"), sid)

    def test_every_bar_with_a_door_is_a_console_bar(self):
        for sid in list(slot_door.KIND) + list(slot_door.TOPS):
            self.assertIn(sid, bars.CONSOLE_BARS)
        self.assertEqual(len(slot_door.KIND), 13)


if __name__ == "__main__":
    unittest.main()
