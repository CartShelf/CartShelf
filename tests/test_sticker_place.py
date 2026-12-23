"""Where the seal (and the favourite's star) sits on a cart (sticker_place.py), and the fetch after a game (ra_menus.after_game)."""
import json
import math
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import anim, art, ra_menus, ra_progress, sticker_place  # noqa: E402

SHAPES = ("nes", "snes", "md", "sms", "gb", "gbc", "gba", "nds", "n64", "pico8", "hucard", "umd", "port", "disc", "cd", "n3dscard", "switchcard")


class PlaceTests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        pygame.display.set_mode((16, 16))
        art.reset_fonts()
        sticker_place.clear()
        self.addCleanup(sticker_place.clear)

    def spot(self, media, right):
        s = sticker_place._shape(media)
        w, h = s.get_size()
        fx, fy, fr = sticker_place.on_shape(media, right)
        return s, fx * w, fy * h, fr * h

    def test_wholly_inside_every_outline(self):
        for media in SHAPES:
            for right in (False, True):
                s, x, y, r = self.spot(media, right)
                for deg in range(0, 360, 10):
                    p = (round(x + r * math.cos(math.radians(deg))), round(y + r * math.sin(math.radians(deg))))
                    self.assertTrue(s.get_rect().collidepoint(p), (media, right, p))
                    self.assertGreater(s.get_at(p).a, 150, (media, right, deg))

    def test_star_top_left_seal_top_right(self):
        for media in SHAPES:
            s, x0, y0, _ = self.spot(media, False)
            _, x1, y1, _ = self.spot(media, True)
            w, h = s.get_size()
            self.assertLess(x0, w * 0.3, media)
            self.assertGreater(x1, w * 0.7, media)
            self.assertLess(y0, h * 0.45, media)
            if media != "nes":
                self.assertLess(y1, h * 0.45, media)

    def test_sixteen_percent_across(self):
        for media in ("gba", "gb", "snes", "disc"):
            self.assertAlmostEqual(sticker_place.on_shape(media, True)[2], 0.08)
        self.assertLess(sticker_place.on_shape("pico8", True)[2], 0.08)               # narrow: by its width

    def test_nes_right_is_smaller_below_the_label_the_left_as_ever(self):
        s, x, y, r = self.spot("nes", True)
        _, ly, _, lh = art.template("nes")[1]
        self.assertGreater(y - r, (ly + lh) * s.get_height())
        self.assertAlmostEqual(r / s.get_height(), 0.06)
        self.assertAlmostEqual(sticker_place.on_shape("nes", False)[2], 0.08)

    def test_discs_clear_of_the_title_and_the_hub(self):
        for media in ("disc", "cd"):
            for right in (False, True):
                s, x, y, r = self.spot(media, right)
                h = s.get_height()
                self.assertGreater(y - r, h * 0.25)                                    # the title ends above
                self.assertGreater(math.hypot(x - h / 2, y - h / 2) - r, h * 0.2)      # the hub
                self.assertLess(y, h / 2)

    @mock.patch.dict(sticker_place.PLACES, clear=True)             # (a shape that isn't in the table)
    def test_worked_out_once_per_shape(self):
        app = SimpleNamespace(renderer=SimpleNamespace(theme=None, art=SimpleNamespace(base={})))
        app.renderer.art.picture = lambda g: app.renderer.art.base.get(g.key)
        game = SimpleNamespace(key="k", system=SimpleNamespace(media="gba"))
        with mock.patch.object(art, "label_choice", return_value=("text", None)), \
                mock.patch.object(sticker_place, "_place", wraps=sticker_place._place) as place:
            for _ in range(20):
                sticker_place.on_cart(app, game, True)
            self.assertEqual(place.call_count, 1)

    def test_a_photo_of_the_whole_cart_has_its_own_outline(self):
        photo = pygame.Surface((200, 200), pygame.SRCALPHA)
        pygame.draw.rect(photo, (90, 90, 90, 255), (40, 60, 120, 120))
        app = SimpleNamespace(renderer=SimpleNamespace(theme=None, art=SimpleNamespace(base={})))
        app.renderer.art.picture = lambda g: app.renderer.art.base.get(g.key)
        game = SimpleNamespace(key="k", system=SimpleNamespace(media="gba"))
        with mock.patch.object(art, "label_choice", return_value=("cart", Path("a.png"))):
            self.assertEqual(sticker_place.on_cart(app, game, True), sticker_place.on_shape("gba", True))    # not loaded yet
            app.renderer.art.base["k"] = photo
            fx, fy, fr = sticker_place.on_cart(app, game, True)
        self.assertLess(fx * 200 + fr * 200, 160)
        self.assertGreater(fy * 200 - fr * 200, 60)

    def test_every_shape_the_games_have(self):
        from cartshelf.systems import for_build
        for media in {s.media for b in ("lite", "pc", "android") for s in for_build(b)}:
            self.assertEqual(len(sticker_place.on_shape(media, True)), 3, media)
            self.assertIsNotNone(anim.kind_of(media))


class AheadTests(unittest.TestCase):
    """Nothing is searched for on the main thread at a cart's first view (the SP's bench of e5f0056: 10-130 ms)."""

    def setUp(self):
        pygame.init()
        art.reset_fonts()
        sticker_place.clear()
        self.addCleanup(sticker_place.clear)

    def test_the_table_has_every_shape_and_is_what_is_worked_out(self):
        self.assertEqual(set(sticker_place.PLACES), set(art.MEDIA))
        for media in art.MEDIA:
            shape = sticker_place._shape(media)
            for right in (False, True):
                self.assertEqual(sticker_place._place(shape, media, right), sticker_place.PLACES[media][right], media)

    def test_drawn_shapes_are_never_drawn_for_it(self):
        with mock.patch.object(sticker_place, "_shape", side_effect=AssertionError):
            for media in art.MEDIA:
                for right in (False, True):
                    sticker_place.on_shape(media, right)

    def test_a_photo_is_looked_at_in_the_label_thread(self):
        import threading
        with tempfile.TemporaryDirectory() as d:
            pic = Path(d) / "a.png"
            s = pygame.Surface((300, 340), pygame.SRCALPHA)
            pygame.draw.rect(s, (90, 90, 90, 255), (10, 10, 280, 320), border_radius=20)
            pygame.image.save(s, str(pic))
            cache = art.ArtCache()
            game = SimpleNamespace(key="gb:a", system=SimpleNamespace(id="gb", media="gb", short="GB"), title="A")
            args = (pic, 228, 260, "gb", art.PHOTO)
            seen, real = [], sticker_place._place
            cache.stickers = lambda g: (False, True)
            with mock.patch.object(cache, "_label_args", return_value=args),                     mock.patch.object(sticker_place, "_place", side_effect=lambda *a: (seen.append(threading.current_thread().name), real(*a))[1]):
                self.assertFalse(cache._ready(game))
                end = time.monotonic() + 20
                while not cache.loader.has(args) and time.monotonic() < end:
                    time.sleep(0.01)
                self.assertTrue(cache.loader.has(args))
                label = cache.loader.done[args]
                self.assertEqual(len(seen), 2)
                self.assertTrue(all(n.startswith("labels-") for n in seen), seen)
                self.assertEqual(set(sticker_place._kept), {("gb", False, str(pic)), ("gb", True, str(pic))})
                for right in (False, True):
                    self.assertEqual(sticker_place._kept[("gb", right, str(pic))], real(label, "gb", right))
                self.assertEqual(cache.loader.after, {})

    def test_a_cart_without_stickers_isnt_looked_at(self):
        cache = art.ArtCache()
        cache.stickers = lambda g: ()
        game = SimpleNamespace(key="gb:a", system=SimpleNamespace(id="gb", media="gb", short="GB"), title="A")
        with mock.patch.object(cache, "_label_args", return_value=(Path("x.png"), 10, 10, "gb", art.PHOTO)), mock.patch.object(cache.loader, "request"), mock.patch.object(cache, "_build_with"):
            cache._ready(game)
        self.assertEqual(cache.loader.after, {})

    def test_a_failure_there_doesnt_lose_the_label(self):
        cache = art.ArtCache()
        cache.loader.work = lambda *a: "label"

        def bad(label):
            raise ValueError
        args = ("p", 1, 1, "gb", art.PHOTO)
        cache.loader.after[args] = bad
        with self.assertLogs("cartshelf.art", "ERROR"):
            cache.loader.request(args)
            end = time.monotonic() + 20
            while not cache.loader.has(args) and time.monotonic() < end:
                time.sleep(0.01)
        self.assertEqual(cache.loader.take(args), (True, "label"))

    def test_whose_stickers(self):
        app = SimpleNamespace(cfg=SimpleNamespace(profile="pc"), state=SimpleNamespace(is_favorite=lambda k: k == "f"))
        with mock.patch("cartshelf.star_sticker.wanted", return_value=True),                 mock.patch.object(ra_progress, "progress_for", lambda k: (1, 2, "beaten") if k == "s" else None):
            got = [sticker_place.sides(app, SimpleNamespace(key=k)) for k in ("f", "s", "x")]
        self.assertEqual(got, [(False,), (True,), ()])


class RoomTests(unittest.TestCase):
    """The quick search gives the very spots a try per place gave."""

    def test_the_same_spots(self):
        import random
        rg = random.Random(4)
        for _ in range(40):
            w, h, R = rg.randrange(8, 121), rg.randrange(8, 121), rg.randrange(1, 12)
            s = pygame.Surface((w, h), pygame.SRCALPHA)
            for _ in range(rg.randrange(1, 5)):
                pygame.draw.rect(s, (9, 9, 9, 255), (rg.randrange(-4, w), rg.randrange(-4, h), rg.randrange(1, w), rg.randrange(1, h)),
                                 border_radius=rg.randrange(0, 20))
            mask, dot = pygame.mask.from_surface(s, 200), sticker_place._dot(R)
            full, free = dot.count(), sticker_place._room(mask, R)
            for y in range(h):
                for x in range(w):
                    self.assertEqual(bool(free.get_at((x, y))), mask.overlap_area(dot, (x - R, y - R)) == full, (w, h, R, x, y))

    def test_the_order(self):
        sticker_place.warm()
        near = sticker_place._order()
        self.assertIs(near, sticker_place._order())
        self.assertEqual(near[:4], [(0, 0), (1, 0), (0, 1), (1, 1)])
        n = sticker_place.FINE + 1
        want = sorted(((x, y) for y in range(n) for x in range(n // 2 + 1)), key=lambda p: p[0] ** 2 + p[1] ** 2)
        self.assertEqual(near, want)


class FetchTests(unittest.TestCase):
    """One request when a game ends, at most every 15 minutes, only with a key, silent when offline."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.addCleanup(ra_progress.activate, ra_progress._active)
        self.calls = []
        self.answer = (200, json.dumps({"Count": 1, "Total": 1, "Results": [
            {"GameID": 7, "Title": "T", "MaxPossible": 10, "NumAwarded": 10, "NumAwardedHardcore": 10,
             "HighestAwardKind": "mastered"}]}).encode(), {})
        self.ctl = ra_menus.Controller(self.data, get=self.get)
        self.app = SimpleNamespace(cfg=SimpleNamespace(data_dir=self.data), ra=self.ctl)
        ra_progress.save_credentials(self.data / "accounts.json", "Me", "made-up")
        self.store = ra_progress.RAStore(self.data)
        self.progress = ra_progress.RAProgress(self.store, "Me")
        ra_progress.activate(self.progress)
        p = mock.patch.object(ra_menus, "accounts_path", lambda app: self.data / "accounts.json")
        p.start()
        self.addCleanup(p.stop)
        from cartshelf import ra_badges                       # the badge prefetch after the fetch: never the real site
        for name, value in (("GET", lambda address: (404, b"")), ("PAUSE", 0), ("BG_PAUSE", 0)):
            q = mock.patch.object(ra_badges, name, value)
            q.start()
            self.addCleanup(q.stop)
        self.addCleanup(ra_badges.forget)

    def get(self, url, timeout=0):
        self.calls.append(ra_progress._where(url))
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def after(self):
        got = ra_menus.after_game(self.app)
        self.ctl.wait()
        return got

    def test_the_new_award_is_there(self):
        self.assertTrue(self.after())
        self.assertEqual(len(self.calls), 1)
        self.assertTrue(self.calls[0].endswith("API_GetUserCompletionProgress.php"))
        self.assertEqual(self.progress._progress["7"]["award"], "mastered")

    def test_not_again_within_fifteen_minutes(self):
        self.after()
        self.after()
        self.assertEqual(len(self.calls), 1)
        saved = self.store.load_progress()
        self.store.save_progress(saved["user"], saved["games"])
        p = json.loads((self.store.dir / "progress.json").read_text())
        p["fetched_at"] = time.time() - ra_progress.PROGRESS_MAX_AGE - 5
        (self.store.dir / "progress.json").write_text(json.dumps(p))
        self.after()
        self.assertEqual(len(self.calls), 2)

    def test_no_key_no_user_or_not_set_up(self):
        ra_progress.save_credentials(self.data / "accounts.json", "Me", "")
        self.assertFalse(self.after())
        ra_progress.save_credentials(self.data / "accounts.json", "Me", "made-up")
        ra_progress.activate(None)
        self.assertFalse(self.after())
        ra_progress.activate(ra_progress.RAProgress(self.store, "Another"))
        self.assertFalse(self.after())
        self.assertEqual(self.calls, [])

    def test_offline_keeps_the_saved_numbers_and_says_nothing(self):
        self.after()
        (self.store.dir / "progress.json").write_text(json.dumps({**self.store.load_progress(), "fetched_at": 0}))
        self.answer = ra_progress.RAError("no network")
        with self.assertNoLogs("cartshelf", "ERROR") if hasattr(self, "assertNoLogs") else mock.MagicMock():
            self.assertTrue(self.after())
        self.assertEqual(self.progress._progress["7"]["award"], "mastered")
        self.assertTrue(self.ctl.job.done)

    def test_no_game_file_or_game_list_is_touched(self):
        with mock.patch.object(ra_progress, "_sig", side_effect=AssertionError), \
                mock.patch.object(ra_progress.RAStore, "load_hashes", side_effect=AssertionError), \
                mock.patch.object(ra_progress.RAStore, "all_game_lists", side_effect=AssertionError):
            self.assertTrue(self.after())
        self.assertEqual((self.ctl.job.status, self.ctl.job.errors), ("up to date", []))

    def test_not_while_a_job_runs_and_a_launch_cancels_it(self):
        self.ctl.job = SimpleNamespace(done=False, cancel=mock.Mock(), join=lambda s: None)
        self.assertFalse(ra_menus.after_game(self.app))
        self.ctl.cancel()
        self.ctl.job.cancel.assert_called_once()


class HookTests(unittest.TestCase):
    def test_the_app_asks_when_a_game_ends_and_a_failure_never_stops_it(self):
        from cartshelf.app import App
        app = SimpleNamespace(_headless=False)
        with mock.patch.object(ra_menus, "after_game", side_effect=RuntimeError) as hook, \
                mock.patch("cartshelf.app.log"):
            App._fetch_awards(app)
        hook.assert_called_once_with(app)
        app._headless = True
        with mock.patch.object(ra_menus, "after_game", side_effect=AssertionError):
            App._fetch_awards(app)
        source = (Path(__file__).resolve().parent.parent / "cartshelf" / "app.py").read_text(encoding="utf-8")
        self.assertEqual(source.count("self._fetch_awards()"), 3)   # after a game here, on Android, and a handed-over game's once still


if __name__ == "__main__":
    unittest.main()
