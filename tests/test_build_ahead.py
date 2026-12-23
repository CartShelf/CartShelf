"""Carts built on the label's thread (SP perf.log 2026-11-27: still frames' "prefetch in", median 50 ms, one cart build each on
the main thread): the thread builds the cart around the label it read, the main thread only takes it. The same picture as a
cart built on the main thread, to the byte; a cart built before a clear / forget, or while a game runs, is never used."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import art, scale, systems  # noqa: E402
from cartshelf.theme import Theme  # noqa: E402


class BuildAhead(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.display.set_mode((64, 64))
        art._fonts.clear()                       # an earlier test may have quit pygame, leaving dead cached fonts
        self._scale = (scale.S, scale.ART)
        scale.set_scale(1.0)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.n = 0

    def tearDown(self):
        scale.set_scale(*self._scale)

    def game(self, sid, colour=None):
        self.n += 1
        pic = pygame.Surface((300, 220), pygame.SRCALPHA)
        pic.fill(((30 + self.n * 20) % 256, 90, 160, 255))
        pygame.draw.circle(pic, (240, 200, 40, 255), (150, 110), 70)
        path = Path(self.tmp.name, f"{sid}{self.n}.png")
        pygame.image.save(pic, str(path))
        key = f"{sid}:game{self.n}.rom"
        g = SimpleNamespace(key=key, title=f"Game {self.n}", system=systems.BY_ID[sid], choices=[("label", path)],
                            label=path, label_kind="label")
        theme = Theme()
        if colour:
            theme.cart_games = {key: {"colour": colour, "finish": "solid"}}
        return g, theme

    def wait(self, c, args):
        for _ in range(400):
            if c.loader.has(args):
                return
            time.sleep(0.01)
        self.fail("the label's thread never finished")

    def ahead(self, g, theme, between=None):
        """(the cart as _base gives it after the thread built it, whether the thread's one was used)."""
        c = art.ArtCache(theme=theme)
        args = c._label_args(g)
        self.assertFalse(c._ready(g))                 # queued: label, shell, cart on the thread
        self.wait(c, args)
        if between:
            between(c)
        used = g.key in c._ahead
        return c._base(g), used, c

    def printed(self, sid="gba"):
        self.n += 1
        return SimpleNamespace(key=f"{sid}:plain{self.n}.rom", title=f"A Longer Title {self.n}", system=systems.BY_ID[sid], choices=[],
                               label=None, label_kind=None)

    def test_a_printed_cart_comes_from_the_thread_while_the_shelf_scrolls(self):
        for sid, colour in (("gba", None), ("ports", None), ("psx", None), ("snes", "#4060a0")):
            with self.subTest(sid):
                g, theme = self.printed(sid), Theme()
                if colour:
                    theme.cart_games = {g.key: {"colour": colour, "finish": "solid"}}
                want = self.main_built(g, theme)
                c = art.ArtCache(theme=theme)
                self.assertTrue(c._ready(g))                      # at rest: drawn in the frame, never a stand-in first
                c.scrolled = time.monotonic() + 60
                self.assertFalse(c._ready(g))
                self.wait(c, c._job_args(g))
                self.assertIn(g.key, c._ahead)
                c.begin_frame()
                self.same(c._base(g), want)
                self.assertEqual((c.built_last, c.taken_last), (0, 1))

    def test_a_photo_that_is_no_whole_cart_is_cut_on_the_thread(self):
        g, theme = self.game("snes")
        g.choices, g.label_kind = [("cart", g.label)], "cart"
        real = art.ArtCache._fit

        def fit(path, w, h, sid, cart_label):                  # (a backdrop: whole_photo refuses it)
            return pygame.Surface((1, 1), pygame.SRCALPHA) if cart_label == art.PHOTO else real(path, w, h, sid, cart_label)
        with mock.patch.object(art.ArtCache, "_fit", staticmethod(fit)), mock.patch.object(art, "label_choice", lambda t, x: ("cart", g.label)):
            want = self.main_built(g, theme)
            got, used, c = self.ahead(g, theme)
        self.assertTrue(used)
        self.same(got, want)

    def test_a_scroll_builds_no_cart_in_the_frame(self):
        """Every cart of a first pass asked for ahead (look_ahead): none is drawn on the main thread."""
        games = [self.printed("ports") if n % 3 else self.game("ports")[0] for n in range(18)]
        c = art.ArtCache(theme=Theme())
        c.scrolled = time.monotonic() + 60
        for at in range(len(games)):
            c.begin_frame()
            c.look_ahead(games[at:at + 6])
            for g in games[at:at + 1]:
                self.wait(c, c._job_args(g))
                self.assertTrue(c._ready(g))
                c._base(g)
            self.assertEqual(c.built_last, 0, games[at].key)

    def main_built(self, g, theme):
        return art.ArtCache(theme=theme)._base(g)    # label read and cart built on the main thread, as before

    def same(self, a, b):
        self.assertEqual(a.get_size(), b.get_size())
        self.assertEqual(pygame.image.tobytes(a, "RGBA"), pygame.image.tobytes(b, "RGBA"))

    def test_the_threads_cart_is_the_main_threads_to_the_byte(self):
        for sid, colour in (("gba", None), ("gba", "#3366cc"), ("nes", None), ("psx", None), ("snes", "#cc3344"), ("nds", None)):
            with self.subTest(sid=sid, colour=colour):
                g, theme = self.game(sid, colour)
                got, used, c = self.ahead(g, theme)
                self.assertTrue(used, "the cart was not built on the thread")
                self.assertIn(g.key, c.base)
                self.same(got, self.main_built(g, theme))

    def test_a_clear_or_forget_meanwhile_throws_the_threads_cart_away(self):
        for step in (lambda c: c.clear(), lambda c, k=None: c.forget("other")):
            g, theme = self.game("gba")
            c = art.ArtCache(theme=theme)
            args = c._label_args(g)
            c._ready(g)
            self.wait(c, args)
            built = c._ahead[g.key][2]
            step(c)
            got = c._base(g)
            self.assertIsNot(got, built)
            self.same(got, self.main_built(g, theme))

    def test_nothing_is_built_ahead_while_a_game_runs(self):
        g, theme = self.game("gba")
        c = art.ArtCache(theme=theme)
        c.paused = True
        args = c._label_args(g)
        c._ready(g)
        self.wait(c, args)
        self.assertNotIn(g.key, c._ahead)
        c.paused = False
        self.same(c._base(g), self.main_built(g, theme))

    def test_a_printed_label_stays_on_the_main_thread(self):
        g = SimpleNamespace(key="gba:none.gba", title="No Art", system=systems.BY_ID["gba"], choices=[], label=None,
                            label_kind=None)
        c = art.ArtCache(theme=Theme())
        self.assertIsNone(c._label_args(g))
        self.assertTrue(c._ready(g))
        c._base(g)
        self.assertFalse(c._ahead)

    def test_prefetch_takes_the_threads_cart(self):
        g, theme = self.game("gba", "#22aa66")
        c = art.ArtCache(theme=theme)
        self.assertTrue(c.prefetch([g]))              # asks the thread
        self.wait(c, c._label_args(g))
        self.assertIn(g.key, c._ahead)
        c.begin_frame()
        self.assertTrue(c.prefetch([g]))              # takes it: no build on this frame
        self.assertNotIn(g.key, c._ahead)
        self.same(c.base[g.key], self.main_built(g, theme))

    def test_carts_never_picked_up_are_not_kept_for_ever(self):
        c = art.ArtCache(theme=Theme())
        games = [self.game("gba")[0] for _ in range(45)]
        for g in games:
            c._ready(g)
        for _ in range(800):
            if not c.loader.pending():
                break
            time.sleep(0.01)
        self.assertLessEqual(len(c._ahead), art.AHEAD_MAX)

    # -- art while scrolling (owner, 2026-12-22) -------------------------
    def sized(self, g, theme):
        c = art.ArtCache(theme=theme)
        c.rest_size = lambda media, dim, real=False: 108 if dim else 172
        return c

    def test_the_resting_sizes_come_with_the_cart_to_the_byte(self):
        g, theme = self.game("gba")
        c, plain = self.sized(g, theme), self.sized(g, theme)
        c._ready(g)
        self.wait(c, c._label_args(g))
        c._base(g)
        plain._base(g)
        with mock.patch.object(art, "_at_rest", side_effect=AssertionError("resized on the main thread")):
            got = [c.get_exact(g, q, dim) for q, dim in ((172, False), (108, True))]
        for surf, (q, dim) in zip(got, ((172, False), (108, True))):
            self.same(surf, plain.get_exact(g, q, dim))

    def test_the_turned_carts_outline_comes_with_it(self):
        from cartshelf import tilt3d
        tilt3d._outlines.clear()
        self.addCleanup(tilt3d._outlines.clear)
        g, theme = self.game("gba")
        c = self.sized(g, theme)
        c._ready(g)
        self.wait(c, c._label_args(g))
        c._base(g)
        ref = c.get_exact(g, 172, False)
        with mock.patch.object(tilt3d, "outline_of", side_effect=AssertionError("worked out on the main thread")):
            got = tilt3d._outline(ref, (g.key, False))
        self.assertEqual(got, tilt3d.outline_of(ref))

    def test_the_preparation_waits_while_the_shelf_scrolls(self):
        g, theme = self.game("gba")
        c = art.ArtCache(theme=theme, cache_dir=Path(self.tmp.name, "labels"))
        self.addCleanup(c.stop)
        with mock.patch.object(art, "SCROLL_S", 0.4):
            c.scrolled = time.monotonic()
            c.start_prep([g])
            time.sleep(0.2)
            self.assertEqual(c.prepped, 0)
            for _ in range(300):
                if c.prepped:
                    break
                time.sleep(0.01)
        self.assertEqual(c.prepped, 1)                # the shelf rests: it goes on

    def test_a_whole_cart_photo_comes_ready_too(self):
        g, theme = self.game("gba")
        c = self.sized(g, theme)
        args = (g.label, 300, 220, "gba", art.PLAIN)
        with mock.patch.object(c, "_label_args", return_value=args):
            c._ready(g)
            self.wait(c, args)
            self.assertIn(g.key, c._ahead)
            c._base(g)
        self.assertIn((g.key, 172, False), c.scaled)

    def test_several_finished_carts_appear_in_one_moving_frame(self):
        theme = Theme()
        games = [self.game("gba")[0] for _ in range(5)]
        c = self.sized(games[0], theme)
        for g in games:
            c._ready(g)
        for g in games:
            self.wait(c, c._label_args(g))
        c.begin_frame()
        with mock.patch.object(art, "use_draft", return_value=True):
            for g in games:
                c.get(g, 172)
        self.assertEqual(sum(g.key in c.base for g in games), art.TAKE_MAX)

    def test_looking_ahead_asks_nearest_first_and_drops_those_gone_by(self):
        games = [self.game("gba")[0] for _ in range(8)]
        c = self.sized(games[0], Theme())
        c.loader.thread = []                       # no threads: the queue as it is asked for
        for g in games[:4]:
            c._ready(g)
        c.look_ahead([games[4], games[5], games[3]], games[6:])
        self.assertEqual(list(c.loader.jobs), [c._label_args(games[n]) for n in (4, 5, 3)])
        self.assertEqual(c.loader.busy, set(c.loader.jobs))
        self.assertEqual(set(c.loader.after), set(c.loader.jobs))
        self.assertEqual(c._prep_near, games[6:])
        c._ready(games[0])                         # back on the screen: asked for again
        self.assertIn(c._label_args(games[0]), c.loader.jobs)


if __name__ == "__main__":
    unittest.main()
