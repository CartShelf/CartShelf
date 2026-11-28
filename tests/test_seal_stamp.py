"""#18: a new award's seal is stamped on its cart (seal_stamp.py)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import motion, ra_progress, seal_stamp  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


class FakeRA:
    """What seal_stamp reads of RAProgress: new dicts on every reload, as the real one swaps them."""
    def __init__(self, user, awards):
        self.user = user
        self.load(awards)

    def load(self, awards):
        self._progress, self._key_hash = dict(awards), {}

    def progress_for(self, key):
        award = self._progress.get(key)
        return None if award is None else (5, 10, award)


def pixels(s):
    return pygame.image.tobytes(s, "RGB")


class Base(unittest.TestCase):
    SID, EXT = "gba", "gba"
    SIZE = (720, 480)
    MOVES = ("seal",)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "roms" / self.SID).mkdir(parents=True)
        for n in ("Alpha", "Bravo", "Cargo"):
            (self.base / "roms" / self.SID / f"{n}.{self.EXT}").write_bytes(b"x")
        self.clock = 1000.0
        for name, value in (("MOVES", {"lite": self.MOVES, "pc": (), "android": ()}), ("now", lambda: self.clock)):
            p = mock.patch.object(motion, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(ra_progress.activate, ra_progress._active)
        self.app = App(load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, scale=1),
                       headless=True)
        self.addCleanup(pygame.quit)
        self.app.cfg.motion = "full"
        if self.SIZE != (720, 480):
            self.app.canvas = pygame.Surface(self.SIZE)
            self.app.cfg.width, self.app.cfg.height = self.SIZE
            self.app.renderer = type(self.app.renderer)(self.app.cfg, self.app.theme)
        self.app.enter_shelf([s.id for s in self.app.shelves].index(self.SID))
        self.app.t += 10
        self.app.state.positions[self.SID] = 1
        self.app.cam = 1.0
        self.keys = [g.key for g in self.app.shelf.games]
        self.ra = FakeRA("Me", {k: "none" for k in self.keys})
        ra_progress.activate(self.ra)
        seal_stamp.tick(self.app)

    def arrive(self, award="mastered", i=1):
        self.ra.load({**self.ra._progress, self.keys[i]: award})
        seal_stamp.tick(self.app)

    def frame(self):
        self.app.toast = None
        self.app.renderer.draw(self.app.canvas, self.app)
        return pixels(self.app.canvas)

    def still(self):
        m, self.app.seal_stamp = self.app.seal_stamp, None
        c = self.frame()
        self.app.seal_stamp = m
        return c

    def saved(self):
        return json.loads((self.base / "data" / "state.json").read_text())["awards"]


class StampTests(Base):
    def test_stamped_then_exactly_the_still_seal(self):
        bare = self.frame()
        for lv, secs, award in (("full", 0.45, "beaten"), ("calm", 0.2, "mastered")):
            self.app.cfg.motion = lv
            self.arrive(award)
            m = self.app.seal_stamp
            self.assertEqual((m.key, m.seconds), (self.keys[1], secs))
            self.assertTrue(self.app.animating)
            seen = set()
            for _ in range(6):
                seen.add(self.frame())
                self.clock += secs / 6.5
            self.assertEqual(len(seen), 6)
            self.clock += 0.1
            done = self.frame()
            self.assertIsNone(self.app.seal_stamp)
            self.assertEqual(done, self.still())
            self.assertNotEqual(done, bare)

    def test_it_starts_big_and_the_first_frame_has_no_seal_yet(self):
        self.arrive()
        m, self.app.seal_stamp, self.app.seal_waits = self.app.seal_stamp, None, self.keys[1]
        for _ in range(4):
            bare = self.frame()                          # everything but the seal
        self.app.seal_stamp, self.app.seal_waits = m, None
        self.assertTrue(self.frame() == bare)
        self.clock += 0.1
        big = self.frame()
        self.clock += 0.5
        small = self.frame()

        def lit(p):
            return sum(p[k:k + 3] != bare[k:k + 3] for k in range(0, len(p), 3))
        self.assertGreater(lit(big), 2 * lit(small))

    def test_a_press_skips_to_the_finished_seal(self):
        self.arrive()
        self.frame()
        self.app.on_action("x")
        self.assertIsNone(self.app.seal_stamp)

    def test_it_waits_for_the_cart_to_settle_and_shows_no_seal_meanwhile(self):
        key = self.keys[1]
        self.app.fx.add("hop", self.app.t, 0.5, key="another")
        self.arrive()
        self.assertIsNone(self.app.seal_stamp)
        self.assertTrue(seal_stamp.waiting(self.app, key))
        self.assertTrue(seal_stamp.waiting(self.app, key))
        self.frame()
        self.app.t += 1
        seal_stamp.tick(self.app)
        self.assertEqual(self.app.seal_stamp.key, key)

    def test_it_waits_for_the_cart_that_still_has_to_come_out(self):
        self.app.exit_key = self.keys[1]                 # Android (exit_show.py)
        self.arrive()
        self.assertIsNone(self.app.seal_stamp)
        self.app.exit_key = None
        seal_stamp.tick(self.app)
        self.assertIsNotNone(self.app.seal_stamp)

    def test_moved_on_or_another_game_it_is_just_there(self):
        self.arrive(i=0)
        self.assertIsNone(self.app.seal_stamp)
        self.assertIsNone(self.app.seal_waits)
        self.app.fx.add("hop", self.app.t, 0.5, key="another")
        self.arrive(i=1)
        self.app.state.positions[self.SID] = 2
        seal_stamp.tick(self.app)
        self.assertIsNone(self.app.seal_waits)
        self.app.t += 1
        self.app.state.positions[self.SID] = 1
        seal_stamp.tick(self.app)
        self.assertIsNone(self.app.seal_stamp)

    def test_never_for_old_awards(self):
        # a game matched for the first time, with an award already
        self.ra.load({k: v for k, v in self.ra._progress.items() if k != self.keys[1]})
        self.app.state.awards["games"].pop(self.keys[1])
        seal_stamp.tick(self.app)
        self.arrive("mastered")
        self.assertIsNone(self.app.seal_stamp)
        self.assertEqual(self.saved()["games"][self.keys[1]], "mastered")
        # another user's
        self.app.state.positions[self.SID] = 0
        self.app.cam = 0.0
        ra_progress.activate(FakeRA("Other", {k: "beaten" for k in self.keys}))
        seal_stamp.tick(self.app)
        self.assertIsNone(self.app.seal_stamp)
        self.assertEqual((self.saved()["user"], self.saved()["games"][self.keys[0]]), ("other", "beaten"))

    def test_only_upwards_and_only_once(self):
        self.arrive("mastered")
        self.assertIsNotNone(self.app.seal_stamp)
        self.app.seal_stamp = None
        self.ra.load(dict(self.ra._progress))            # the same again
        seal_stamp.tick(self.app)
        self.arrive("beaten")                            # a smaller one
        self.assertIsNone(self.app.seal_stamp)
        self.app.state = type(self.app.state).load(self.base / "data" / "state.json")     # after a restart
        self.app.state.positions[self.SID] = 1
        self.app.seal_data = None
        seal_stamp.tick(self.app)
        self.assertIsNone(self.app.seal_stamp)

    def test_a_new_award_after_a_restart_is_stamped(self):
        self.app.state = type(self.app.state).load(self.base / "data" / "state.json")
        self.app.state.positions[self.SID] = 1
        self.app.seal_data = None
        self.ra.load({**self.ra._progress, self.keys[1]: "beaten"})
        seal_stamp.tick(self.app)
        self.assertIsNotNone(self.app.seal_stamp)

    def test_nothing_is_read_or_written_between_changes(self):
        with mock.patch.object(self.ra, "progress_for", side_effect=AssertionError), \
                mock.patch.object(type(self.app.state), "save", side_effect=AssertionError):
            for _ in range(5):
                seal_stamp.tick(self.app)

    def test_animations_off_it_is_just_there(self):
        self.app.cfg.animations = False
        self.arrive()
        self.assertIsNone(self.app.seal_stamp)
        self.assertIsNone(self.app.seal_waits)

    def test_a_damaged_state_file(self):
        for bad in (None, [], {"user": "me", "games": []}, {"games": {"x": 3}}):
            self.app.state.awards = bad
            self.app.seal_data = None
            seal_stamp.tick(self.app)
            self.assertEqual(self.app.state.awards["user"], "me")
            self.assertIsNone(self.app.seal_stamp)


class DiscTests(StampTests):
    SID, EXT = "psx", "cue"


class UprightTests(StampTests):
    SIZE = (480, 900)


class OffTests(Base):
    MOVES = ()

    def test_a_build_without_it_keeps_nothing(self):
        self.arrive()
        self.assertEqual(self.app.state.awards, {})
        self.assertIsNone(self.app.seal_stamp)

    def test_the_seal_at_rest(self):
        from cartshelf import ra_look, shelf_fx, sticker_place
        self.arrive()
        game = self.app.shelf.games[1]
        cart = pygame.Rect(40, 60, 174, 100)
        fx, fy, fr = sticker_place.on_cart(self.app, game, True)
        self.assertEqual(round(2 * fr * 100), 16)
        for alpha in (1.0, 0.5):
            a, b = pygame.Surface((300, 200)), pygame.Surface((300, 200))
            shelf_fx._award_seal(a, game, cart, alpha, self.app)
            mark = ra_look.award_mark("mastered", 16)
            if alpha < 1:
                mark = mark.copy()
                mark.set_alpha(127)
            b.blit(mark, (round(40 + fx * 174 - 8), round(60 + fy * 100 - 8)))
            self.assertEqual(pixels(a), pixels(b))


if __name__ == "__main__":
    unittest.main()
