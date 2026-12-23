"""Mixed cart shapes on one shelf are spaced by their own widths (owner, 2026-11-22: "when using multiple
shapes I want them more spread apart"; a wide Genesis cart picked on a Steam shelf covered its neighbours).
One-shape shelves keep exactly the old spacing."""
import math
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import shelf_fx  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

MIX = ["md", "port", "snes", "gba", "disc", "dvd", "nds", "md", "n64", "port"]   # carts and discs (no cases: owner)


class MixedSpacingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "ports").mkdir(parents=True)
        for i in range(len(MIX)):
            (roms / "ports" / f"Game {i:02}.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        (roms / "nes").mkdir()
        for i in range(6):
            (roms / "nes" / f"N{i}.nes").write_bytes(b"x")
        self.app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True),
                       headless=True)
        self.app.cfg.animations = False

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def shape_ports(self):
        games = sorted(self.app.library["ports"], key=lambda g: g.title)
        for g, m in zip(games, MIX):
            if m != "port":
                self.app.theme.cart_games[g.key] = {"shape": m}
        self.app.apply_shapes(everything=True)
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("ports"))

    def items(self, cam):
        """(x, drawn width) of every item draw_media draws at this camera position, left to right."""
        app, r = self.app, self.app.renderer
        app.cam = cam
        app.state.positions[app.shelf.id] = int(round(cam))
        seen = []
        with mock.patch.object(shelf_fx, "_draw_item",
                               lambda r_, c, g, kind, st, floor: seen.append((st["x"], r.art.get(g, st["h"]).get_width()))):
            shelf_fx.draw_media(r, app.canvas, app, app.shelf, 0)
        return sorted(seen)

    def test_mixed_shapes_never_overlap_at_rest_or_while_scrolling(self):
        self.shape_ports()
        self.assertTrue(self.app.shelf.shaped)
        self.assertGreater(len(self.app.shelf.medias), 3)
        n = len(self.app.shelf.games)
        for step in range(0, (n - 1) * 4 + 1):
            cam = step / 4
            row = self.items(cam)
            for (x1, w1), (x2, w2) in zip(row, row[1:]):
                gap = (x2 - w2 / 2) - (x1 + w1 / 2)
                self.assertGreaterEqual(gap, -1, f"cam {cam}: items overlap by {-gap:.1f} px")
            if step % 4 == 0:                            # at rest: a real gap, like a one-shape shelf
                gaps = [(x2 - w2 / 2) - (x1 + w1 / 2) for (x1, w1), (x2, w2) in zip(row, row[1:])]
                self.assertGreaterEqual(min(gaps), 8, f"cam {cam}: {gaps}")

    def test_scrolling_is_continuous(self):
        self.shape_ports()
        sp = shelf_fx._WidthSpacing(self.app.shelf.games, 2.999999, 1.0)
        at = shelf_fx._WidthSpacing(self.app.shelf.games, 3.0, 1.0)
        for i in range(len(self.app.shelf.games)):
            self.assertAlmostEqual(sp(i), at(i), places=3)

    def test_equal_widths_give_exactly_the_old_spacing(self):
        from cartshelf.art import media_size
        from cartshelf.ui import NEIGHBOUR, box_height
        games = sorted(self.app.library["nes"], key=lambda g: g.title)
        w = media_size("nes", box_height("nes", 1.0))[0]
        s2 = w * NEIGHBOUR + 14
        s1 = w * 0.5 + w * NEIGHBOUR * 0.5 + 22
        for cam in (0, 0.3, 1.0, 2.5, 4.75, 5):
            sp = shelf_fx._WidthSpacing(games, cam, 1.0)
            for i in range(len(games)):
                d = i - cam
                old = math.copysign(s1 * min(abs(d), 1) + s2 * max(abs(d) - 1, 0), d)
                self.assertAlmostEqual(sp(i), old, places=6, msg=(cam, i))

    def test_every_mixed_shelf_gives_each_cart_its_own_room(self):
        """All Games, Favorites, Recently Played, New Games, folders and search: the gap between two carts is a one-shape shelf's,
        whatever else is on the shelf (2026-12-22: one wide cart put every narrow one far apart)."""
        from cartshelf import folders
        app = self.app
        app.cfg.all_games_shelf = True
        ports = sorted(app.library["ports"], key=lambda g: g.title)
        app.state.favorites += [ports[0].key, app.library["nes"][0].key, ports[1].key, ports[2].key]
        app.state.recents[:] = [app.library["nes"][1].key, ports[3].key, ports[4].key, ports[5].key]
        fid = folders.new(app.cfg.data_dir, "Mine", None, [g.key for g in ports[:3]])
        app.build_shelves()

        def shelf(sid):
            return next(s for s in app.shelves if s.id == sid)

        def carts(sid, cam):
            app.mode = "home"
            app.enter_shelf([s.id for s in app.shelves].index(sid))
            return self.items(cam)
        for sid in ("all", "favorites", "recents"):
            self.assertTrue(shelf(sid).by_width, sid)
            self.assertFalse(shelf(sid).shaped, sid)                  # (the bottom bar's rule: as before)
            self.assertFalse(shelf(sid).real, sid)
            for cam in range(len(shelf(sid).games)):
                row = carts(sid, float(cam))
                near = min(range(len(row)), key=lambda k: abs(row[k][0] - app.canvas.get_width() / 2))
                self.assertAlmostEqual(row[near][0], app.canvas.get_width() / 2, delta=0.5)        # the picked one in the middle
                for k, ((x1, w1), (x2, w2)) in enumerate(zip(row, row[1:])):
                    want = 22 if near in (k, k + 1) else 14
                    self.assertAlmostEqual((x2 - w2 / 2) - (x1 + w1 / 2), want, delta=2.5, msg=(sid, cam, k))
        app.theme.cart_games[ports[0].key] = {"shape": "gba"}
        app.apply_shapes(everything=True)
        self.assertTrue(shelf("ports").shaped)
        self.assertTrue(shelf(folders.shelf_id(fid)).shaped)
        app.theme.bar_mode = "carts"                                # the bottom bar's usual rule (a Deck has one since 2026-12-11)
        deck = ports[1]
        app.state.favorites.append(deck.key)
        app.build_shelves()

        def bar(sid, game):
            app.mode = "home"
            app.enter_shelf([s.id for s in app.shelves].index(sid))
            app.set_index([g.key for g in app.shelf.games].index(game.key))
            return app.renderer.bar_visible(app)
        for sid in ("all", "favorites"):
            self.assertTrue(bar(sid, deck), sid)                   # the Deck has its bay too (owner 2026-12-11)
            self.assertTrue(bar(sid, ports[0]), sid)                # (the shaped one goes into a slot: its bar shows)
        self.assertTrue(bar("ports", deck))                         # the shaped shelf keeps its bar over a Deck
        with mock.patch.dict(os.environ, {"CARTSHELF_REAL_SIZES": "1"}):     # PC / Android: as before
            app.build_shelves()
            self.assertTrue(shelf("all").shaped)
            self.assertTrue(shelf("all").real)

    def test_one_shape_shelves_keep_the_old_path(self):
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("nes"))
        self.assertFalse(self.app.shelf.shaped)
        with mock.patch.object(shelf_fx, "_WidthSpacing", side_effect=AssertionError("used")):
            self.app.render()
        ports = next(s for s in self.app.shelves if s.id == "ports")
        self.assertFalse(ports.shaped)                       # Ports untouched: the old path too

    def test_a_shape_picked_in_the_editor_refreshes_the_shelf(self):
        self.app.mode = "home"
        self.app.enter_shelf([s.id for s in self.app.shelves].index("ports"))
        self.app.open_studio()
        self.app.studio.set_shape("md")
        self.assertTrue(self.app.shelf.shaped)
        self.assertIn("md", self.app.shelf.medias)            # was the shelf's old list: the overlap bug

    def test_a_long_jump_on_a_big_shelf(self):
        """All Games, thousands long: a disc's roll asks where it rests from any distance, no recursion and no count of every game."""
        games = [mock.Mock(**{"system.media": MIX[n % len(MIX)]}) for n in range(5000)]
        sp = shelf_fx._WidthSpacing(games, 2.5, 1.0)
        t0 = time.perf_counter()
        far = [sp.rest(4990, i) for i in range(12)]
        self.assertLess(time.perf_counter() - t0, 0.05)
        self.assertEqual(far, [shelf_fx._WidthSpacing(games, 9.25, 1.0).rest(4990, i) for i in range(12)])      # the same from frame to frame
        self.assertTrue(all(x < -10000 for x in far))

    def test_spacing_is_cheap(self):
        self.shape_ports()
        t0 = time.perf_counter()
        for k in range(400):
            sp = shelf_fx._WidthSpacing(self.app.shelf.games, (k % 37) / 4, 1.0)
            for i in range(len(self.app.shelf.games)):
                sp(i)
        per_frame_ms = (time.perf_counter() - t0) * 1000 / 400
        self.assertLess(per_frame_ms, 1.0)                  # far inside a frame even at ~10x on the RG SP

    def test_a_selected_dvd_or_gamecube_disc_rests_still(self):
        self.app.cfg.animations = True
        self.app.mode = "shelf"
        for media, bobs in (("dvd", False), ("gcdisc", False), ("disc", False), ("cd", False), ("snes", True)):
            game = mock.Mock()
            game.system.media = media
            with mock.patch.object(type(self.app), "game", new_callable=mock.PropertyMock, return_value=game):
                self.assertEqual(bool(self.app.idle_motion), bobs, media)


if __name__ == "__main__":
    unittest.main()
