"""Posters' styles and the game / picture choice (owner 2026-12-21): the style picker hands over to the shelf, a game's pictures that fit
the style, Get more art for that game only, only the picture picked kept, X steps through the styles, styles saved; posters made on
their own thread in the app."""
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import desk, poster, poster_look, poster_pick  # noqa: E402


def picture(path, w, h, colour=(200, 60, 60)):
    s = pygame.Surface((w, h))
    s.fill(colour)
    if str(path).endswith(".jpg"):
        pygame.image.save(s, str(path))
    else:
        pygame.image.save(s, str(path))
    return str(path)


class Fetch:
    """scraper.ArtFetch's stand-in: writes the asked kinds at once."""

    def __init__(self, dest, sizes):
        self.dest, self.sizes = Path(dest), sizes
        self.finished, self.message, self.found = False, "", {}

    def run(self, kinds):
        for kind in kinds:
            if kind in self.sizes:
                self.dest.mkdir(parents=True, exist_ok=True)
                self.found[kind] = Path(picture(self.dest / (kind + ".png"), *self.sizes[kind]))
        self.finished = True

    def cancel(self):
        pass


class Tests(unittest.TestCase):
    def setUp(self):
        pygame.init()
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.data = self.dir / "data"
        self.data.mkdir()
        self.box = picture(self.dir / "box.png", 640, 635)
        self.wide = picture(self.dir / "wide.jpg", 640, 360)
        poster_look.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def game(self):
        return SimpleNamespace(key="gba:Kirby.gba", title="Kirby", label=self.box, choices=(("art", self.box), ("alt", self.wide)),
                               system=SimpleNamespace(id="gba"), path="/x/Kirby.gba")

    def test_sizes_from_headers(self):
        self.assertEqual(poster_pick.image_size(self.box), (640, 635))
        self.assertEqual(poster_pick.image_size(self.wide), (640, 360))
        self.assertIsNone(poster_pick.image_size(self.dir / "nothing.png"))

    def test_only_box_art_and_background_art(self):
        for kind in ("box-2D", "fanart", "box-2D~jp", "fanart~pc~2"):
            self.assertTrue(poster_pick.allowed(kind), kind)
        for kind in ("ss", "sstitle", "wheel", "screenmarquee", "support-2D", "support-texture", "box-3D", "ss~us", "art", ""):
            self.assertFalse(poster_pick.allowed(kind), kind)
        for kind in ("art", ""):                                          # the game's own box art, or a picture of no known type
            self.assertTrue(poster_pick.allowed(kind, own=True), kind)
        for kind in ("label", "cart", "shape", "alt", "icon", "square"):
            self.assertFalse(poster_pick.allowed(kind, own=True), kind)
        self.assertEqual(set(poster_pick.ALL_KINDS), {"box-2D", "fanart"})   # the fetch asks for those only

    def test_only_pictures_that_fit(self):
        g = self.game()
        got, fit = poster_pick.candidates(g, "frame", self.data)
        self.assertTrue(fit)
        self.assertEqual([c[1] for c in got], [self.box])
        got, fit = poster_pick.candidates(g, "wide", self.data)            # (plain pictures: no title to keep, cropped up to 1.5x)
        self.assertEqual([c[1] for c in got], [self.box])                # (its "alt" picture: not a poster kind)
        got, _ = poster_pick.candidates(g, "", self.data)                 # own shape: every picture of a poster kind
        self.assertEqual(len(got), 1)
        got, fit = poster_pick.candidates(g, "tall", self.data)            # the GBA box with its banner cut off: 0.89, crops tall
        self.assertEqual([c[1] for c in got], [self.box])
        g = SimpleNamespace(key="snes:X.sfc", title="X", label=self.wide, choices=(), system=None, path="/x/X.sfc")
        got, fit = poster_pick.candidates(g, "tall", self.data)            # none fit: none offered (owner 12-22)
        self.assertFalse(fit)
        self.assertEqual(got, [])

    def test_poster_tile_goes_straight_to_the_game_then_its_poster(self):
        e = desk.Editor([], posters=["gba:Kirby.gba"], styles=True, rotating=False)
        self.assertNotIn(poster.ROTATING, e.pick_items)                   # the handheld: no rotating posters
        e.sheet, e.sheet_sel = True, e.sheet_items.index(desk.POSTER)
        self.assertEqual(e.action("a"), "poster_game")                    # the game first (owner 12-22): no row in between
        self.assertIsNone(e.want)
        self.assertTrue(e.put_poster("gba:Kirby.gba", "frame", "posters/a.png"))
        p = e.chosen
        self.assertEqual((p.sticker, p.shape, p.art, e.held), ("poster:gba:Kirby.gba", "frame", "posters/a.png", True))
        e.action("x")                                                     # X: the next style
        self.assertEqual(p.shape, poster_look.SHAPES[poster_look.SHAPES.index("frame") + 1])
        e.fits_style = lambda pl, shape: shape == "record"                # X skips the styles its picture can't fill
        e.action("x")
        self.assertEqual(p.shape, "record")
        e.fits_style = None
        self.assertTrue(e.put_poster("gba:Kirby.gba", "wide", ""))       # the same game again: that one changes
        self.assertEqual((e.poster_count(), e.chosen.shape), (1, "wide"))

    def test_with_rotating_posters_the_tile_offers_a_game_or_rotating(self):
        e = desk.Editor([], posters=["gba:Kirby.gba"], styles=True, rotating=True)
        self.assertEqual(e.pick_items, [desk.GAME, poster.ROTATING])
        e.sheet, e.sheet_sel = True, e.sheet_items.index(desk.POSTER)
        self.assertIsNone(e.action("a"))
        self.assertTrue(e.picking)
        e.pick_sel = 0
        self.assertEqual(e.action("a"), "poster_game")

    def test_styles_saved_and_stickers_unchanged(self):
        path = self.data / "desk.json"
        desk.save(path, [desk.Placement("heart", 100, 100), desk.Placement("poster:a", 200, 120, 5, False, 1.2, "record", "posters/x.png"),
                         desk.Placement("poster:b", 300, 120)])
        raw = json.loads(path.read_text())
        self.assertEqual(raw["stickers"], [{"sticker": "heart", "x": 100, "y": 100, "angle": 0, "peel": False}])
        self.assertNotIn("shape", raw["more"]["posters"][1])               # (nothing for a plain one)
        got = {p.sticker: p for p in desk.load(path)}
        self.assertEqual((got["poster:a"].shape, got["poster:a"].art, got["poster:a"].size), ("record", "posters/x.png", 1.2))
        self.assertEqual(got["poster:b"].shape, "")
        raw["more"]["posters"][0]["shape"] = "nonsense"
        path.write_text(json.dumps(raw))
        self.assertEqual({p.sticker: p for p in desk.load(path)}["poster:a"].shape, "")

    def app(self, game):
        ed = desk.Editor([], posters=[game.key], styles=True, rotating=False)
        notes = []
        app = SimpleNamespace(desk_editor=ed, poster_pick=None, mode="shelf", game=game, home_i=0, shelves=[],
                              cfg=SimpleNamespace(data_dir=str(self.data)), notify=lambda m, *a: notes.append(m))
        poster_pick.start(app)
        return app, ed

    def settle(self, flow):
        for _ in range(500):
            if flow.looking is None or not flow.looking.is_alive():
                return
            time.sleep(0.01)

    def fetching(self, made):
        from cartshelf import scraper

        def fake(app_, game, kinds, dest, on_done=None):
            job = Fetch(dest, {"box-2D": (512, 512), "ss": (240, 160), "support-2D": (300, 310), "fanart": (500, 400)})
            made.append(kinds)
            job.run(kinds)
            return job
        was = scraper.fetch_art
        scraper.fetch_art = fake
        return lambda: setattr(scraper, "fetch_art", was)

    def test_game_then_the_styles_it_fills_then_the_picture(self):
        g = self.game()
        app, ed = self.app(g)
        self.assertIsNone(app.desk_editor)
        self.assertFalse(poster_pick.action(app, "right"))                # the shelf moves as always
        self.assertTrue(poster_pick.action(app, "start"))                 # nothing else does anything
        made = []
        undo = self.fetching(made)
        try:
            poster_pick.action(app, "a")                                  # this game: its styles, and its art fetched
        finally:
            undo()
        flow = app.poster_pick
        self.assertEqual(flow.stage, "style")
        self.assertEqual(made, [poster_pick.ALL_KINDS])                    # one fetch, every kind any style wants
        self.settle(flow)
        poster_pick.poll(app)                                               # the fetch done: looked at again, more styles
        self.settle(flow)
        shapes = [s for s, _ in flow.styles]
        self.assertEqual(shapes, [s for s in poster_look.SHAPES if s in shapes])   # in the editor's order
        self.assertIn("frame", shapes)
        flow.style_sel = shapes.index("frame")
        poster_pick.action(app, "a")
        self.assertEqual(flow.stage, "art")
        names = [c[0] for c in flow.cands]
        self.assertEqual(names, ["Box art", "Box art", "Background art"])   # never a screenshot or a cart / disc picture
        poster_pick.action(app, "b")                                        # back to the styles, the fetch kept
        self.assertEqual(flow.stage, "style")
        poster_pick.action(app, "a")
        poster_pick.action(app, "left")                                     # the background art (last)
        poster_pick.action(app, "a")
        self.assertIs(app.desk_editor, ed)
        self.assertIsNone(app.poster_pick)
        art = ed.chosen.art
        self.assertEqual(ed.chosen.shape, "frame")
        self.assertTrue(art.startswith("posters/") and (self.data / art).is_file(), art)
        self.assertFalse(poster_pick.fetch_dir(self.data, g.key).exists())   # the rest of that fetch: gone
        poster_pick.tidy(self.data, ed.placements)
        self.assertTrue((self.data / art).is_file())
        poster_pick.tidy(self.data, [])                                     # no poster uses it: gone
        self.assertFalse((self.data / art).exists())

    def test_one_picture_for_a_style_skips_the_picture_step(self):
        g = SimpleNamespace(key="gba:Kirby.gba", title="Kirby", label=self.box, choices=(), system=None, path="/x/Kirby.gba")
        app, ed = self.app(g)
        app.cfg.data_dir = None                                             # (no fetch: the SD card's art only)
        poster_pick.action(app, "a")
        flow = app.poster_pick
        self.settle(flow)
        self.assertTrue(flow.styles)
        poster_pick.action(app, "a")                                        # its one picture: straight on the wall
        self.assertIs(app.desk_editor, ed)
        self.assertEqual(ed.chosen.shape, flow.shape)

    def test_a_fetch_with_nothing_new_says_so_not_that_there_is_nothing(self):
        app, ed = self.app(self.game())
        app.cfg.data_dir = None
        poster_pick.action(app, "a")
        flow = app.poster_pick
        self.settle(flow)
        job = Fetch(self.dir / "none", {})
        job.finished, job.message = True, "No pictures found for this game"
        flow.job = job
        poster_pick.poll(app)
        self.settle(flow)
        self.assertEqual(flow.note, "No new pictures found for this game: the ones on your SD card")
        flow.job = job
        job.message = "No network"
        poster_pick.poll(app)
        self.settle(flow)
        self.assertEqual(flow.note, "No new pictures: No network")
        flow.job = job
        job.message = "network error at https://a.site/a/long/address.png: timed out"
        poster_pick.poll(app)
        self.settle(flow)
        self.assertEqual(flow.note, "No new pictures: no answer from the internet")      # never an address on screen

    def test_a_ports_own_picture_is_not_called_box_art(self):
        g = SimpleNamespace(key="ports:Game.sh", title="Game", label=self.wide, choices=(("art", self.wide),), system=None, path="/x/Game.sh")
        got, _ = poster_pick.candidates(g, "wide", self.data)
        self.assertEqual([c[0] for c in got], ["Your picture"])
        got, _ = poster_pick.candidates(self.game(), "", self.data)
        self.assertEqual(got[0][0], "Box art")                              # (a console game's own art stays box art)

    def test_the_wall_behind_the_picker_has_the_posters_put_up_in_this_edit(self):
        from cartshelf import ui
        app, ed = self.app(self.game())
        ed.placements.append(desk.Placement("poster:gba:Other.gba", 200, 120))
        app.desk = []
        self.assertIs(ui._wall_now(app), ed.placements)
        app.poster_pick = None
        app.desk = [desk.Placement("heart", 10, 10)]
        self.assertIs(ui._wall_now(app), app.desk)

    def test_a_crash_leaves_no_fetched_pictures(self):
        got = poster_pick.fetch_dir(self.data, "gba:Kirby.gba")
        got.mkdir(parents=True)
        (got / "ss.png").write_bytes(b"x")
        poster_pick.clear_fetched(self.data)
        self.assertFalse(got.exists())

    def test_back_from_the_shelf_to_the_wall(self):
        app, ed = self.app(self.game())
        app.cfg.data_dir = None
        poster_pick.action(app, "a")
        poster_pick.action(app, "b")                                        # another game
        self.assertEqual(app.poster_pick.stage, "game")
        poster_pick.action(app, "b")
        self.assertIs(app.desk_editor, ed)

    def test_made_on_the_thread_meanwhile_a_card(self):
        poster_look.BACKGROUND = True
        try:
            first = poster_look.picture(self.box, 10, 1.0, "tape", "frame", wait=False)
            for _ in range(200):
                if not poster_look.making():
                    break
                time.sleep(0.01)
            real = poster_look.picture(self.box, 10, 1.0, "tape", "frame", wait=False)
            self.assertIsNot(first, real)
            self.assertIs(real, poster_look.picture(self.box, 10, 1.0, "tape", "frame", wait=False))
        finally:
            poster_look.BACKGROUND = False

    def test_every_style_draws_turned_and_missing(self):
        for shape in poster_look.SHAPES:
            for path in (self.box, None):
                s = poster_look.picture(path, 15, 1.0, "tape", shape)
                self.assertGreater(s.get_width(), 8, shape)

    def test_every_style_sizes_like_the_stickers(self):
        for shape in poster_look.SHAPES:
            small = poster_look.picture(self.box, 0, desk.SMALLEST, "tape", shape).get_size()
            big = poster_look.picture(self.box, 0, desk.LARGEST, "tape", shape).get_size()
            self.assertGreater(big[0], small[0] * 1.5, shape)
        e = desk.Editor([desk.Placement("poster:a", 300, 200, shape="record")], posters=["a"], styles=True)
        e.action("a")
        e.action("r2")
        self.assertAlmostEqual(e.chosen.size, 1.1)
        self.assertEqual(e.chosen.shape, "record")

    def test_the_art_page_and_banner_draw(self):
        from cartshelf import desk_look
        app, ed = self.app(self.game())
        c = pygame.Surface((720, 480))
        poster_pick.draw_banner(c, app.poster_pick)
        poster_pick.action(app, "a")
        poster_pick.draw_art(c, app.poster_pick, c.copy(), desk_look._hints)
        app.poster_pick.sel = len(app.poster_pick.cands)
        poster_pick.draw_art(c, app.poster_pick, c.copy(), desk_look._hints)


if __name__ == "__main__":
    unittest.main()


class NoOverlapTests(unittest.TestCase):
    """owner 12-21: stickers and posters never overlap each other (real shapes); anything may sit on the window light (not a placement);
    a wall saved with overlaps stays, and those can only be pulled apart."""

    def setUp(self):
        pygame.init()
        from cartshelf import art, desk_look
        art.reset_fonts()                  # (an earlier test module may have quit pygame: its kept fonts are dead)
        self.outline = desk_look.outline
        poster_look.clear()

    def ed(self, placements):
        return desk.Editor(list(placements), posters=[], styles=True, outline=self.outline)

    def test_a_move_stops_at_the_next_ones_edge(self):
        e = self.ed([desk.Placement("heart", 200, 200), desk.Placement("star5", 400, 200)])
        e.selected = 0
        e.action("a")
        for _ in range(40):
            e.action("right")
        self.assertEqual(e._overlap(e.selected), 0)
        self.assertGreater(e.chosen.x, 300)                      # it got close
        self.assertIn("overlap", e.message)

    def test_x_skips_a_style_that_would_overlap(self):
        """SP 6 t1: X on a Framed tall poster seemed to do nothing (Framed wide, next, would have overlapped its neighbour)."""
        from cartshelf import desk_look
        tall = desk.Placement("poster:r", 300, 200, 0, False, 1.0, "frame_tall")
        half = desk_look.placed("poster:r", 0, False, 1.0, "frame_tall", "").get_width() // 2
        e = self.ed([tall, desk.Placement("heart", 300 + half + 40, 200)])
        e.selected = 0
        e.action("a")
        self.assertEqual(e._overlap(e.selected), 0)
        e.action("x")
        self.assertNotEqual(e.chosen.shape, "frame_tall")                    # it changed...
        self.assertNotEqual(e.chosen.shape, "frame_wide")                    # ...past the one that overlaps
        self.assertEqual(e._overlap(e.selected), 0)
        self.assertIn("skipped", e.message)

    def test_x_says_when_no_style_fits(self):
        e = self.ed([desk.Placement("poster:r", 300, 200, 0, False, 1.0, "frame")])
        e.selected = 0
        e.action("a")
        e._apart = lambda change: False
        e.action("x")
        self.assertEqual(e.chosen.shape, "frame")
        self.assertIn("No other style fits", e.message)

    def test_the_strip_shows_every_item(self):
        """SP 6 t1: with 4 posters, 3 stickers and the window light the 8th tile (the cat) was cut off the strip."""
        from cartshelf import desk_look
        names = ["heart", "star5", "rocket", "poster:a", "poster:b", "poster:c", "poster:d", "heart"]
        e = self.ed([desk.Placement(n, 60 + 80 * i, 100) for i, n in enumerate(names)])
        drawn = []
        real = desk_look._strip_tile
        desk_look._strip_tile = lambda p, side: drawn.append(p) or real(p, side)
        try:
            desk_look._on_wall(pygame.Surface((720, 480)), e)
        finally:
            desk_look._strip_tile = real
        self.assertEqual(len(drawn), len(names))

    def test_round_shapes_count_as_round(self):
        from cartshelf import desk_look
        rec = desk.Placement("poster:r", 300, 200, 0, False, 1.0, "record")
        half = desk_look.placed("poster:r", 0, False, 1.0, "record", "").get_width() // 2
        corner = desk.Placement("heart", 300 + half + 22, 200 + half + 22)      # inside the record's square, outside its circle
        self.assertEqual(self.ed([rec, corner])._overlap(1), 0)
        square = desk.Placement("poster:r", 300, 200, 0, False, 1.0, "frame")
        self.assertGreater(self.ed([square, corner])._overlap(1), 0)

    def test_turning_and_growing_stop_too(self):
        e = self.ed([desk.Placement("poster:a", 300, 200, 0, False, 1.0, "wide"), desk.Placement("heart", 430, 200)])
        e.selected = 0
        e.action("a")
        before = e.chosen.size
        for _ in range(10):
            e.action("r2")
        self.assertEqual(e._overlap(e.selected), 0)
        self.assertLess(e.chosen.size, before + 1.0)

    def test_a_new_one_finds_a_free_spot(self):
        e = self.ed([desk.Placement("heart", *desk.START)])
        e.sheet, e.sheet_sel = True, e.sheet_items.index("star5")
        e.action("a")
        self.assertEqual(e.chosen.sticker, "star5")
        self.assertEqual(e._overlap(e.selected), 0)
        self.assertNotEqual((e.chosen.x, e.chosen.y), desk.START)

    def test_old_overlaps_stay_and_can_only_be_pulled_apart(self):
        e = self.ed([desk.Placement("heart", 300, 200), desk.Placement("star5", 320, 200)])
        e.selected = 1
        e.action("a")
        was = e._overlap(1)
        self.assertGreater(was, 0)
        e.action("left")                                          # further in: refused
        self.assertEqual(e.chosen.x, 320)
        e.action("right")                                         # apart: fine
        self.assertLess(e._overlap(e.selected), was)

    def test_anything_may_sit_on_the_window_light(self):
        e = self.ed([desk.Placement("heart", 300, 200)])
        e.placements.append(desk.Placement("window", 300, 200))
        self.assertEqual(e._overlap(0), 0)
        self.assertEqual(e._overlap(1), 0)

    def test_the_strip_goes_left_to_right(self):
        e = self.ed([desk.Placement("star5", 500, 100), desk.Placement("heart", 100, 100), desk.Placement("ghost", 300, 300)])
        e.selected = 1
        e.action("r")
        self.assertEqual(e.chosen.sticker, "ghost")
        e.action("r")
        self.assertEqual(e.chosen.sticker, "star5")
        e.action("r")
        self.assertEqual(e.chosen.sticker, "heart")
        e.action("l")
        self.assertEqual(e.chosen.sticker, "star5")
        from cartshelf import desk_look
        desk_look.draw_editor(pygame.Surface((720, 480)), e)
