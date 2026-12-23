"""Mixed shelves at real-life sizes (owner's pick "compromise", 2026-11-23): a DS card is smaller than a disc, on every
shelf of more than one shape; one-shape shelves, and the handheld until its speed test, stay exactly as before."""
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

from cartshelf import app as app_mod, art, shelf_fx  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.profiles import PROFILES  # noqa: E402
from cartshelf.ui import NEIGHBOUR, box_height  # noqa: E402


class RealSizesTests(unittest.TestCase):
    GAMES = (("nds", ".nds", 14), ("psx", ".chd", 1), ("gba", ".gba", 2))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = mock.patch.dict(os.environ, {"CARTSHELF_REAL_SIZES": "1"})
        env.start()
        self.addCleanup(env.stop)
        roms = Path(self.tmp.name) / "roms"
        for sid, ext, n in self.GAMES:
            (roms / sid).mkdir(parents=True)
            for i in range(n):
                (roms / sid / f"{'M' if sid == 'psx' else 'C'} {sid} {i:02}{ext}").write_bytes(b"x")
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        cfg.all_games_shelf, cfg.animations = True, False
        self.app = App(cfg, headless=True)
        self.addCleanup(pygame.quit)

    def shelf(self, sid):
        return next(s for s in self.app.shelves if s.id == sid)

    def open(self, sid, i=0):
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index(sid))
        self.app.set_index(i)
        self.app.cam = float(i)

    def drawn(self, cam=None):
        app, seen = self.app, []
        if cam is not None:
            app.cam = cam
        with mock.patch.object(shelf_fx, "_draw_item",
                               lambda r, c, g, kind, st, floor: seen.append((st["x"], st["h"], g, st))):
            shelf_fx.draw_media(app.renderer, app.canvas, app, app.shelf, 0)
        return sorted(seen, key=lambda s: s[0])

    def test_the_switch_is_off_on_the_handheld(self):
        builds = {p.build for p in PROFILES.values()}
        self.assertTrue({"lite", "pc"} <= builds)
        for name, profile in PROFILES.items():
            self.app.cfg.profile = name
            with mock.patch.dict(os.environ):
                os.environ.pop("CARTSHELF_REAL_SIZES")
                self.assertEqual(app_mod.real_sizes_on(self.app.cfg), profile.build != "lite", name)
            for v in ("0", "1"):
                with mock.patch.dict(os.environ, {"CARTSHELF_REAL_SIZES": v}):
                    self.assertEqual(app_mod.real_sizes_on(self.app.cfg), v == "1", name)

    def test_a_file_in_the_data_folder_turns_it_on_for_the_handhelds_speed_test(self):
        cfg = self.app.cfg
        cfg.profile = next(n for n, p in PROFILES.items() if p.build == "lite")
        flag = cfg.data_dir / "real_sizes"
        with mock.patch.dict(os.environ):
            os.environ.pop("CARTSHELF_REAL_SIZES")
            self.assertFalse(app_mod.real_sizes_on(cfg))
            flag.write_text("", encoding="utf-8")
            self.assertTrue(app_mod.real_sizes_on(cfg))
            os.environ["CARTSHELF_REAL_SIZES"] = "0"          # the environment still wins
            self.assertFalse(app_mod.real_sizes_on(cfg))
            flag.unlink()

    def test_only_shelves_of_more_than_one_shape(self):
        self.assertTrue(self.shelf("all").real)
        for sid in ("nds", "psx", "gba"):
            self.assertFalse(self.shelf(sid).real)
        self.app.state.favorites.append(self.app.library["nds"][0].key)
        self.app.build_shelves()
        self.assertFalse(self.shelf("favorites").real)
        self.app.state.favorites.append(self.app.library["psx"][0].key)
        self.app.build_shelves()
        self.assertTrue(self.shelf("favorites").real)
        self.assertFalse(self.shelf("all").shaped)          # the bottom bar's rule (bar_visible) is untouched
        with mock.patch.dict(os.environ, {"CARTSHELF_REAL_SIZES": "0"}):
            self.app.build_shelves()
            self.assertFalse(any(s.real for s in self.app.shelves))

    def test_a_filter_down_to_one_shape_keeps_the_sizes(self):
        from cartshelf import filters
        self.app.state.set_status(self.app.library["nds"][0].key, "playing")
        ids = [f[0] if isinstance(f, tuple) else f for f in filters.FILTERS]
        name = next(f for f in ids if len(filters.apply(f, list(self.shelf("all").games), self.app.state)[0]) == 1)
        self.app.cfg.shelf_filters = {"all": name}
        self.app.build_shelves()
        self.assertEqual(self.shelf("all").medias, ["nds"])
        self.assertTrue(self.shelf("all").real)

    def test_sizes_on_the_shelf(self):
        self.assertLess(box_height("nds", 1.0, True), box_height("gcdisc", 1.0, True))
        self.assertEqual(box_height("disc", 1.0, True), box_height("disc"))
        self.assertAlmostEqual(box_height("nds", 1.3, True), box_height("nds", 1.0, True) * 1.3)   # Games size
        self.open("all")
        for _, h, g, st in self.drawn():
            near = 1.0 if g is self.app.game else NEIGHBOUR
            self.assertAlmostEqual(h, box_height(g.system.media, 1.0, True) * near, places=4)
            self.assertTrue(st["real"])
        self.open("nds")
        for _, h, g, st in self.drawn():
            self.assertAlmostEqual(h, box_height("nds") * (1.0 if g is self.app.game else NEIGHBOUR), places=4)
            self.assertFalse(st["real"])

    def test_the_remembered_factor_follows_a_new_cart_picture(self):
        with mock.patch.object(art, "media_aspect", return_value=1.0):
            square = art.real_scale("nds")
        with mock.patch.object(art, "media_aspect", return_value=0.5):
            tall = art.real_scale("nds")
            self.assertEqual(art.real_scale("nds"), tall)
        self.assertNotEqual(square, tall)

    def test_small_carts_reach_both_edges_of_the_screen(self):
        self.open("all", 8)
        w, games = self.app.renderer.w, self.app.shelf.games
        self.assertGreater(len(self.drawn()), 9)
        for cam in (6.0, 7.5, 8.25):
            row = self.drawn(cam)
            first, last = row[0], row[-1]
            self.assertTrue(first[0] - 45 <= 0 or first[2] is games[0], (cam, first[0]))
            self.assertTrue(last[0] + 45 >= w or last[2] is games[-1], (cam, last[0]))

    def test_never_overlapping_and_always_continuous(self):
        self.open("all")
        before = {}
        for step in range((len(self.app.shelf.games) - 1) * 8 + 1):
            row = self.drawn(step / 8)
            for (x1, h1, g1, _), (x2, h2, g2, _) in zip(row, row[1:]):
                w1, w2 = (art.media_size(g.system.media, h)[0] for g, h in ((g1, h1), (g2, h2)))
                self.assertGreaterEqual((x2 - w2 / 2) - (x1 + w1 / 2), -1.5, step)
            now = {g.key: x for x, _, g, _ in row}
            for k in set(now) & set(before):
                self.assertLess(abs(now[k] - before[k]), 60, (step, k))
            before = now

    def test_the_spacing_is_the_same_numbers_as_before(self):
        """rest() is one step further than the game before it: the sum it used to make from scratch every time."""
        self.open("all")
        sp = shelf_fx._WidthSpacing(self.app.shelf.games, 3.0, 1.0)
        w, nb, P = sp.width, sp.neighbour, shelf_fx.P
        for k in (0, 3, 9):
            for i in range(len(self.app.shelf.games)):
                got = 0.0
                if i != k:
                    step = 1 if i > k else -1
                    got = w(k) * 0.5 + w(k + step) * nb * 0.5 + P(22)
                    for j in range(k + step, i, step):
                        got += w(j) * nb * 0.5 + w(j + step) * nb * 0.5 + P(14)
                    got *= step
                self.assertAlmostEqual(sp.rest(k, i), got, places=9)

    def test_background_work_prepares_the_sizes_the_shelf_draws(self):
        r = self.app.renderer
        self.open("all", 4)
        for _ in range(400):
            r.art.begin_frame()
            r.prefetch(self.app)
            time.sleep(0.002)                         # (printed carts come from the label threads too)
        g = self.app.shelf.games[5]
        real_q, full_q = r.art._rest_q(g, True, True), r.art._rest_q(g, True)
        self.assertLess(real_q, full_q)
        self.assertIn((g.key, real_q, True), r.art.scaled)
        with mock.patch.object(art, "smoothscale", side_effect=AssertionError("resized while drawing")):
            row = self.drawn()
            for _, h, g, st in row:
                if g is not self.app.game:        # (the selected cart is already on the screen)
                    r.art.get(g, h, dim=st["dim"], real=True)

    def test_the_slot_fits_the_small_cart(self):
        self.open("all", next(i for i, g in enumerate(self.shelf("all").games) if g.system.id == "nds"))
        small = self.app.renderer._live_cart_w(self.app)
        self.open("nds")
        self.assertLess(small, self.app.renderer._live_cart_w(self.app) * 0.6)

    @unittest.skip("needs the Android files, not in this repository")
    def test_small_carts_have_48_dp_touch_areas_on_android_only(self):
        from types import SimpleNamespace
        from cartshelf import pointer
        self.open("all", 8)
        app = self.app
        self.addCleanup(pointer.enable, False)
        pointer.enable(True)

        def hits(touch):
            app.input.remote, app.input.last_device = touch, "touch" if touch else "pad"
            pointer.begin_frame()
            from cartshelf.android import insets
            with mock.patch.object(insets, "screen", return_value=SimpleNamespace(density=2.0)), \
                    mock.patch.object(shelf_fx, "_draw_item"):
                shelf_fx.draw_media(app.renderer, app.canvas, app, app.shelf, 0)
            return [(r, arg) for r, kind, arg in pointer._hits if kind == "item"]
        self.assertEqual(hits(False), [])                       # pad, mouse: only the pictures' own areas
        got = sorted(hits(True), key=lambda it: it[0].centerx)
        self.assertGreater(len(got), 8)
        centres = {st["i"]: x for x, _, _, st in self.drawn()}
        need = 48 * 2.0 * app.canvas.get_width() / (app.window.get_width() if app.window else app.canvas.get_width())
        order = sorted(centres, key=centres.get)
        for rect, i in got:
            k = order.index(i)
            self.assertGreaterEqual(rect.h, int(need) - 1)
            for j in (k - 1, k + 1):                            # never past the next cart's middle
                if 0 <= j < len(order):
                    other = centres[order[j]]
                    self.assertTrue(rect.right <= other + 1 if other > centres[i] else rect.left >= other - 1)
            self.assertTrue(rect.collidepoint(centres[i], rect.centery))
        real = next(s for s in app.shelves if s.id == "nds")
        self.assertFalse(real.real)
        self.open("nds", 3)
        self.assertEqual(hits(True), [])                        # one-shape shelves: as before


if __name__ == "__main__":
    unittest.main()
