"""Posters' styles and the game / picture choice (owner 2026-12-21): the style picker hands over to the shelf, a game's pictures that fit
the style, Get more art for that game only, only the picture picked kept, X steps through the styles, styles saved; posters made on
their own thread in the app."""
import json
import os
import sys
import io
import random
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock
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
                hue = [(60, 200, 60), (60, 60, 200), (200, 200, 60), (60, 200, 200), (200, 60, 200)][list(self.sizes).index(kind) % 5]
                self.found[kind] = Path(picture(self.dest / (kind + ".png"), *self.sizes[kind], hue))   # (each its own look)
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

        def fake(app_, game, kinds, dest, on_done=None, more=False):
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
        self.assertEqual(names, ["Box art", "Box art", "Background"])   # never a screenshot or a cart / disc picture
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
        poster_pick.tidy(self.data, [])                                     # no poster uses it: set aside
        self.assertFalse((self.data / art).exists())
        self.assertEqual(poster_pick.bring_back(self.data, ed.placements), 1)      # ...and there again once one does
        self.assertTrue((self.data / art).is_file())

    def test_an_older_wall_put_back_still_has_its_pictures(self):
        """SP 5 2026-12-24: another wall was up for a while, the editor closed on it, and the first wall's poster came back gray."""
        path, posters = desk.path_for(self.data), self.data / "posters"
        posters.mkdir(parents=True, exist_ok=True)
        (posters / "a.png").write_bytes(b"a")
        desk.save(path, [desk.Placement("poster:gba:Kirby.gba", 300, 100, shape="frame", art="posters/a.png")])
        poster_pick.tidy(self.data, [])
        self.assertFalse((posters / "a.png").exists())
        self.assertEqual(desk.load(path)[0].art, "posters/a.png")            # the first wall read again
        self.assertEqual((posters / "a.png").read_bytes(), b"a")
        for i in range(poster_pick.OLD_KEPT + 3):                            # not without end
            (posters / f"b{i}.png").write_bytes(b"b")
            poster_pick.tidy(self.data, desk.load(path))
        kept = sorted(int(d.name) for d in (posters / "old").iterdir())
        self.assertEqual(len(kept), poster_pick.OLD_KEPT)
        self.assertTrue((posters / "old" / str(kept[-1]) / f"b{poster_pick.OLD_KEPT + 2}.png").is_file())     # the newest ones
        self.assertTrue((posters / "a.png").is_file())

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

    def test_pictures_show_as_they_arrive_and_the_chosen_one_stays(self):
        g = self.game()
        app, ed = self.app(g)
        app.cfg.data_dir = None
        poster_pick.action(app, "a")
        app.cfg.data_dir = self.data
        flow = app.poster_pick
        self.settle(flow)
        flow.style_sel = [s for s, _ in flow.styles].index("")
        poster_pick.action(app, "a")
        flow.stage, flow.shape = "art", ""
        flow.cands, flow.sel = list(dict(flow.styles)[""]), 0
        chosen = flow.cands[0][1]
        job = flow.job = Fetch(poster_pick.fetch_dir(self.data, g.key), {k: (512, 512) for k in ("box-2D~us", "box-2D~jp", "fanart~@pc")})
        app.poster_pick = flow
        job.run(["box-2D~jp"])
        job.finished = False                                                # still going
        poster_pick.poll(app)
        self.settle(flow)
        self.assertIs(flow.job, job)
        self.assertIn("1 so far", flow.note)
        self.assertEqual(flow.cands[flow.sel][1], chosen)
        job.run(job.sizes)
        poster_pick.poll(app)
        self.settle(flow)
        self.assertIsNone(flow.job)
        self.assertEqual(flow.cands[flow.sel][1], chosen)
        self.assertEqual([c[0] for c in flow.cands][-3:], ["Box art, USA", "Box art, Japan", "Background, PC"])

    def test_while_still_looking_it_says_so_and_one_picture_is_not_taken_at_once(self):
        g = SimpleNamespace(key="gba:Kirby.gba", title="Kirby", label=self.box, choices=(), system=None, path="/x/Kirby.gba")
        app, ed = self.app(g)
        app.cfg.data_dir = None
        poster_pick.action(app, "a")
        flow = app.poster_pick
        self.settle(flow)
        flow.job = SimpleNamespace(finished=False, found={}, message="", cancel=lambda: None)      # the sites haven't answered yet
        said, was = [], poster_pick._veil
        self.addCleanup(setattr, poster_pick, "_veil", was)
        poster_pick._veil = lambda c, f, b, title, note: said.append(note)
        c = pygame.Surface((720, 480))
        draw = lambda: (poster_pick.draw_styles if flow.stage == "style" else poster_pick.draw_art)(c, flow, c, lambda *a: None)    # noqa: E731
        draw()
        self.assertIn("so far", said[-1])
        self.assertEqual(poster_pick.working(flow), "Still getting pictures")      # the spinner says it, on both pages
        poster_pick.action(app, "a")                                        # one picture so far: its page, not straight to the wall
        self.assertEqual((flow.stage, len(flow.cands)), ("art", 1))
        draw()
        self.assertEqual(poster_pick.working(flow), "Still getting pictures")
        flow.job = None
        draw()
        self.assertEqual(said[-1], "1 picture fits this style")
        self.assertEqual(poster_pick.working(flow), "")

    def test_pictures_that_arrive_while_a_later_batch_is_placed(self):
        class Growing(dict):                                   # (the fetch's thread adds one whenever a name is looked up)
            pass
        found = Growing({f"n{i}": 1 for i in range(5)})

        class Later(dict):
            def __setitem__(self, k, v):
                found[f"new{len(found)}"] = 1
                super().__setitem__(k, v)
        flow = SimpleNamespace(fetched=object(), first_ones={"n0"}, later=Later(), job=SimpleNamespace(found=found))
        poster_pick._place(flow)
        self.assertEqual(flow.later, {f"n{i}": i for i in range(1, 5)})

    def nothing_app(self, needs):
        """The picker open on a game without any picture, its fetch just ended with `needs`."""
        from cartshelf import scraper
        from cartshelf.accounts import Accounts
        g = SimpleNamespace(key="ports:Game.sh", title="Game", label=None, choices=(), system=None, path="/x/Game.sh")
        app, _ed = self.app(g)
        app.accounts, app.menu, app.entry, app.fetches = Accounts(path=self.data / "accounts.json"), None, None, []
        app.cfg.roms_dir = str(self.data / "roms")

        def fake(app_, game, kinds, dest, on_done=None, more=False):
            app.fetches.append(game.key)
            return SimpleNamespace(finished=True, found={}, message="No pictures found for Game", needs=needs, cancel=lambda: None)
        self.addCleanup(setattr, scraper, "fetch_art", scraper.fetch_art)
        scraper.fetch_art = fake
        poster_pick.action(app, "a")
        self.turn(app)
        return app, app.poster_pick

    def turn(self, app):
        poster_pick.poll(app)
        self.settle(app.poster_pick)

    def shown(self, flow):
        """(the large words, the button, the hints) of the page as drawn."""
        from unittest import mock
        words, buttons, keys = [], [], []
        c = pygame.Surface((720, 480))
        with mock.patch.object(poster_pick, "text", side_effect=lambda size, t, col: words.append((size, t)) or pygame.Surface((9, 9))), \
                mock.patch.object(poster_pick.ml, "ask_button", side_effect=lambda _c, r, t, *a: buttons.append(t)):
            poster_pick.draw_styles(c, flow, c, lambda _c, pairs: keys.extend(pairs))
        return " ".join(t for size, t in words if size >= poster_pick.P(20)), buttons, keys

    def test_nothing_found_is_said_large_and_a_tries_again(self):
        app, flow = self.nothing_app("")
        words, buttons, keys = self.shown(flow)
        self.assertIn("No art for this game yet", words)
        self.assertEqual((buttons, keys), (["Try again"], [("A", "Try again"), ("B", "Another game")]))
        for a in ("a", "x"):
            poster_pick.action(app, a)
            self.turn(app)
        self.assertEqual((len(app.fetches), app.menu), (3, None))

    def test_a_port_that_needs_an_account_opens_accounts_and_comes_back(self):
        app, flow = self.nothing_app("Add an account")
        words, buttons, keys = self.shown(flow)
        self.assertIn("No art for this port yet Add an account", words)
        self.assertEqual((buttons, keys), (["Open Accounts"], [("A", "Open Accounts"), ("B", "Another game")]))
        poster_pick.action(app, "x")                          # nothing to ask: no search
        poster_pick.action(app, "a")
        self.assertEqual([i.label for i in app.menu.items], ["ScreenScraper", "SteamGridDB key"])
        for a in ("a", "b", "left"):                           # the presses are the menu's now
            self.assertFalse(poster_pick.action(app, a))
        app.menu = None                                         # closed with nothing added: the same page, no search
        self.turn(app)
        self.assertEqual((flow.stage, flow.game.title, len(app.fetches)), ("style", "Game", 1))
        poster_pick.action(app, "a")
        app.accounts.sgdb_key = "not-a-real-key"
        self.turn(app)
        self.assertEqual(len(app.fetches), 1)                   # (not before Accounts is closed)
        app.menu = None
        for _ in range(4):                                      # looked for again by itself, once
            self.turn(app)
        self.assertEqual((flow.stage, flow.game.title, len(app.fetches)), ("style", "Game", 2))

    def test_without_an_account_the_styles_page_says_so_and_x_adds_one(self):
        app, flow = self.nothing_app("")
        self.assertEqual(flow.note, poster_pick.NO_ACCOUNT)
        flow.styles = [("", [("Your picture", picture(self.data / "own.png", 60, 90), "")])]
        _words, _buttons, keys = self.shown(flow)
        self.assertIn(("X", "Add account"), keys)
        poster_pick.action(app, "x")
        self.assertEqual([i.label for i in app.menu.items], ["ScreenScraper", "SteamGridDB key"])
        app.accounts.sgdb_key, app.menu = "not-a-real-key", None
        self.turn(app)                                          # looked for again by itself
        self.assertEqual(len(app.fetches), 2)
        self.turn(app)
        self.assertEqual(flow.note, "No new pictures found for this game: the ones on your SD card")
        flow.styles = [("", [("Your picture", str(self.data / "own.png"), "")])]
        self.assertNotIn(("X", "Add account"), self.shown(flow)[2])

    def test_leaving_a_game_lets_go_of_its_pictures(self):
        from cartshelf import looks, versions
        pic = Path(self.data) / "a.png"
        pygame.image.save(self.busy(1), str(pic))
        looks.Looks().new_file(pic)
        versions.same_files(pic, pic)
        poster_look._make_preview((poster_look.PREVIEW, str(pic), 60, 1, "square"))
        kept = (looks._files, versions._grids, versions._pairs, poster_look._previews, poster_look._opened)
        self.assertTrue(all(kept))
        poster_pick._stop(poster_pick.Flow(None, None, "shelf"))
        self.assertFalse(looks._files or versions._grids or versions._pairs or poster_look._previews or str(pic) in poster_look._opened)

    def test_the_dimmed_wall_is_kept_until_the_wall_changes(self):
        flow = poster_pick.Flow(None, None, "shelf")
        c, wall = pygame.Surface((720, 480)), pygame.Surface((720, 480))
        wall.fill((200, 200, 200))
        poster_pick._veil(c, flow, wall, "A", "b")
        kept = flow.dimmed[1]
        poster_pick._veil(c, flow, wall, "A", "c")
        self.assertIs(flow.dimmed[1], kept)
        self.assertLess(c.get_at((5, 300))[0], 200)                    # the wall round the panel: dimmed, still in view
        poster_pick._veil(c, flow, wall.copy(), "A", "c")
        self.assertIsNot(flow.dimmed[1], kept)

    @staticmethod
    def busy(n, w=300, h=300):
        return pygame.image.frombytes(random.Random(n).randbytes(w * h * 3), (w, h), "RGB")

    def test_a_small_or_nearly_empty_picture_goes_last(self):
        got = Path(self.data)
        pics = {"good": self.busy(1), "small": self.busy(2, 200, 120), "empty": pygame.Surface((1200, 400))}
        for name, pic in pics.items():
            pygame.image.save(pic, str(got / (name + ".png")))
        later = {n: poster_pick._later((n, str(got / (n + ".png")), poster_pick.FETCHED, p.get_size(), "box-2D")) for n, p in pics.items()}
        self.assertEqual(later, {"good": False, "small": True, "empty": True})
        self.assertFalse(poster_pick._later(("own", str(got / "small.png"), "", (200, 120), "")))      # (the game's own: as it was)

    def test_other_versions_of_a_painting_come_after_everything_else(self):
        from unittest import mock
        pics = [(n, "/x/" + n, poster_pick.FETCHED, (600, 900), k) for n, k in
                (("Box art", "box-2D"), ("Poster", "sgdb-grid"), ("Poster 2", "sgdb-grid"), ("Poster 3", "sgdb-grid"), ("Back", "sgdb-hero"))]
        with mock.patch("cartshelf.versions.groups", side_effect=lambda p, look: [0, 0, 2][:len(p)]):
            got = poster_pick._versions_last(pics, pics)
            fit = poster_pick._versions_last(pics[2:], pics)            # (the first one doesn't fit this style: the next stands for it)
        self.assertEqual([c[0] for c in got], ["Box art", "Poster", "Poster 3", "Back", "Poster 2"])
        self.assertEqual(got[-1][2], "Another version of Poster")
        self.assertEqual([c[0] for c in fit], ["Poster 2", "Poster 3", "Back"])

    def test_pictures_show_before_versions_are_told_and_new_ones_do_not_wait(self):
        import threading
        from unittest import mock
        g = SimpleNamespace(key="gba:Game.gba", title="Game", label=None, choices=(), system=None, path="/x/Game.gba")
        app, stopped, go, seen = SimpleNamespace(cfg=SimpleNamespace(data_dir=self.data)), [], threading.Event(), []
        flow = poster_pick.Flow(None, None, "shelf")
        flow.game = g

        def tell(game, data_dir, stop, rest):
            go.wait(5)
            stopped.append(stop())
            return not stop()
        with mock.patch.object(poster_pick, "survey", side_effect=lambda *_a, **_k: seen.append(1) or [("square", [(f"look {len(seen)}", "/x/a", "")])]), \
                mock.patch.object(poster_pick, "tell_versions", side_effect=tell):
            poster_pick._look(app, flow)
            first = flow.looking
            for _ in range(500):
                if flow.styles:
                    break
                time.sleep(0.01)
            self.assertEqual(flow.styles[0][1][0][0], "look 1")
            self.assertTrue(first.is_alive())
            self.assertFalse(flow.busy)                     # (nothing the player waits for)
            poster_pick._look(app, flow)                   # another picture came
            second = flow.looking
            go.set()
            first.join(5)
            second.join(5)
        self.assertEqual(sorted(stopped), [False, True])       # the first one gave up, the second one sorted
        self.assertEqual(len(seen), 3)

    def test_sorting_the_versions_waits_while_buttons_are_pressed(self):
        from unittest import mock
        g = SimpleNamespace(key="gba:Game.gba", title="Game", label=None, choices=(), system=None, path="/x/Game.gba")
        app = SimpleNamespace(cfg=SimpleNamespace(data_dir=self.data), last_press=time.monotonic() + 60)     # (still pressing)
        flow, rested = poster_pick.Flow(None, None, "shelf"), []
        flow.game = g

        def tell(game, data_dir, stop, rest):
            rest()
            rested.append(stop())
            return False
        with mock.patch.object(poster_pick, "survey", return_value=[]), mock.patch.object(poster_pick, "tell_versions", side_effect=tell):
            poster_pick._look(app, flow)
            time.sleep(0.2)
            self.assertEqual(rested, [])
            app.last_press = 0.0
            flow.looking.join(5)
            self.assertEqual(rested, [False])
            app.last_press = time.monotonic() + 60
            poster_pick._look(app, flow)
            time.sleep(0.1)
            poster_pick._stop(flow)                        # the picker closes: no more waiting
            flow.looking.join(5)
        self.assertEqual(rested, [False, True])

    def loaded(self, ended=False, cands=3):
        """The page of a style, its first pictures there; a stand-in for SteamGridDB's search."""
        g = self.game()
        app, _ed = self.app(g)
        app.cfg.data_dir = self.data
        flow = app.poster_pick
        flow.game, flow.stage, flow.shape = g, "art", "tall"
        flow.cands = [(f"Picture {n}", f"/x/{n}.png", "") for n in range(cands)]
        flow.styles = [("tall", list(flow.cands))]
        search = SimpleNamespace(ended=lambda kinds=None: ended, count=lambda kinds=None: (30, 212))
        flow.fetched = SimpleNamespace(fan_made=search, found={}, full={}, finished=True)
        return app, flow, search

    def test_load_more_is_the_last_tile_only_when_there_are_more(self):
        from unittest import mock
        for ended, words in ((False, True), (True, False)):
            app, flow, _search = self.loaded(ended)
            tiles, c = [], pygame.Surface((720, 480))
            with mock.patch.object(poster_pick, "_page", side_effect=lambda c, f, b, ti, n, t, *a, **k: tiles.extend(t)), \
                    mock.patch.object(poster_look, "preview", side_effect=lambda p, s, side: pygame.Surface((side, side))):
                poster_pick.draw_art(c, flow, c, lambda *a: None)
            self.assertEqual([cap for _pic, cap in tiles][-1] == "Load more", words)
            self.assertIn("30 of 212", poster_pick.seen_of_all(flow))
            poster_pick.action(app, "left")                      # round to the end: the tile when there is one, else the last picture
            self.assertEqual(flow.sel, 3 if words else 2)

    def test_load_more_puts_the_new_ones_behind_and_goes_on_until_some_fit(self):
        from unittest import mock
        from cartshelf import scraper
        app, flow, search = self.loaded()
        batches = []

        class Batch:
            def __init__(self, before, kinds):
                self.found, self.full, self.fan_made, self.finished, self.message = before.found, {}, search, False, ""
                batches.append((self, kinds))

            def start(self):
                pass
        with mock.patch.object(scraper, "MoreFanMade", Batch), mock.patch.object(poster_pick, "_look"):
            flow.sel = 3
            poster_pick.action(app, "a")
            self.assertEqual(len(batches), 1)
            self.assertIn("sgdb-grid", batches[0][1])
            self.assertNotIn("sgdb-hero", batches[0][1])          # (never fills a tall poster: not asked for)
            poster_pick.action(app, "a")                          # pressed again meanwhile: nothing
            batches[0][0].finished = True                          # none of them fits
            poster_pick.poll(app)
            poster_pick.poll(app)
            self.assertEqual(len(batches), 2)
            batches[1][0].found["sgdb-grid~9"] = Path("/x/9.png")
            batches[1][0].finished = True
            flow.cands += [(f"New {n}", f"/x/new{n}.png", "") for n in range(poster_pick.ENOUGH)]
            poster_pick.poll(app)
            poster_pick.poll(app)
        self.assertEqual((len(batches), flow.more_from, flow.later), (2, None, {"sgdb-grid~9": 1}))
        self.assertEqual(flow.cands[flow.sel][0], "New 0")        # what the tile turned into

    def test_the_full_picture_is_put_up_and_the_preview_when_it_cannot_be_had(self):
        from unittest import mock
        from cartshelf import scraper, smart_crop
        for full, kept in ((pygame.Surface((600, 900)), (600, 900)), (None, (200, 300)), (pygame.Surface((900, 600)), (200, 300))):
            app, flow, _search = self.loaded()
            here = poster_pick.fetch_dir(self.data, flow.game.key)
            here.mkdir(parents=True, exist_ok=True)
            small = here / "sgdb-grid~2.jpg"
            pygame.image.save(pygame.Surface((200, 300)), str(small))
            smart_crop.learn(str(small), pygame.image.load(str(small)))
            info = smart_crop.known(small)
            out = io.BytesIO()
            if full is not None:
                pygame.image.save(full, out, "x.png")
            flow.fetched.full["sgdb-grid~2"] = "https://cdn2.steamgriddb.com/2.png"
            flow.cands = [("Fan-made poster 2", str(small), "")]
            put = []
            flow.editor.put_poster = lambda key, shape, art: put.append(art) or True
            with mock.patch("cartshelf.sgdb_art.http_get", return_value=(200 if full else 404, out.getvalue())):
                poster_pick.action(app, "a")
                self.assertFalse(put)                              # (not on the frame)
                for _ in range(500):
                    if flow.putting is None or flow.putting.done:
                        break
                    time.sleep(0.01)
                poster_pick.poll(app)
            self.assertEqual(len(put), 1)
            art = Path(self.data) / put[0]
            self.assertEqual(poster_pick.image_size(art), kept)
            self.assertEqual(smart_crop.known(art), info)          # (cut as it was shown)
            self.assertTrue(poster_pick.allowed(art.stem.split("-", 1)[1]))
            self.assertFalse(here.exists())

    def test_later_pictures_stay_behind_the_ones_that_were_there(self):
        g = SimpleNamespace(key="gba:Game.gba", title="Game", label=None, choices=(), system=None, path="/x/Game.gba")
        got = poster_pick.fetch_dir(self.data, g.key)
        got.mkdir(parents=True)
        for n, name in enumerate(("sgdb-hero", "sgdb-grid", "sgdb-grid~2", "sgdb-grid~3")):
            pygame.image.save(self.busy(n), str(got / (name + ".png")))
        got = dict(poster_pick.survey(g, self.data, ("",), {"sgdb-grid~3": 1, "sgdb-grid~2": 2}))[""]
        self.assertEqual([c[0] for c in got], ["Fan-made poster", "Fan-made background", "Fan-made poster 3", "Fan-made poster 2"])

    def test_fetched_art_without_a_title_goes_last(self):
        from unittest import mock
        from cartshelf import smart_crop
        g = SimpleNamespace(key="gba:Game.gba", title="Game", label=None, choices=(), system=None, path="/x/Game.gba")
        got = poster_pick.fetch_dir(self.data, g.key)
        got.mkdir(parents=True)
        for n, name in enumerate(("box-2D", "fanart", "sgdb-grid", "sgdb-grid~2", "sgdb-grid~3")):
            pygame.image.save(self.busy(n), str(got / (name + ".png")))
        seen = {"box-2D": None, "fanart": None, "sgdb-grid": None, "sgdb-grid~2": "unsure", "sgdb-grid~3": [0, 0, 1, 1]}
        with mock.patch.object(smart_crop, "known", side_effect=lambda p: {"b": 0, "t": seen[Path(p).stem]}), \
                mock.patch.object(poster_pick, "fits", return_value=True), mock.patch("cartshelf.looks.Looks.new_file", return_value=True):
            names = [c[0] for c in poster_pick.candidates(g, "square", self.data)[0]]
        self.assertEqual(names, ["Box art", "Fan-made poster 2", "Fan-made poster 3", "Background", "Fan-made poster"])

    def test_the_style_page_says_what_the_picture_is(self):
        from unittest import mock
        flow = poster_pick.Flow(None, None, "shelf")
        flow.game, flow.stage = SimpleNamespace(title="Game"), "style"
        c, words = pygame.Surface((720, 480)), []
        for pics in ([("Fan-made poster", "/x/a.png", "")], [("Box art, Japan", "/x/b.png", ""), ("Background", "/x/c.png", "")]):
            flow.styles = [("square", pics)]
            with mock.patch.object(poster_pick, "text", side_effect=lambda size, t, col: words.append(t) or pygame.Surface((9, 9))):
                poster_pick.draw_styles(c, flow, c, lambda *_a: None)
        said = " | ".join(words)                      # (under the large preview: wrapped, so the spaces are single)
        self.assertIn("Fan-made poster - the only picture for this style", said)
        self.assertIn("Box art, Japan - the first of 2 pictures for this style", said)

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


class PreviewTests(unittest.TestCase):
    """The picker's previews: made on the poster thread, only those that show, never handed over while still being read."""

    def setUp(self):
        pygame.init()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pic = str(Path(self.tmp.name) / "a.png")
        s = pygame.Surface((90, 60))
        s.fill((200, 40, 40))
        pygame.image.save(s, self.pic)
        poster_look.clear()
        self.addCleanup(poster_look.clear)

    def test_it_fills_its_square_in_every_style(self):
        for shape in poster_look.SHAPES:
            w, h = poster_look.preview(self.pic, shape, 100).get_size()
            self.assertLessEqual(max(w, h), 100, shape)
            self.assertGreaterEqual(max(w, h), 94, shape)

    def test_made_on_the_thread_with_its_shadow_before_it_is_shown(self):
        done, was = [], poster_look._shadow
        self.addCleanup(setattr, poster_look, "BACKGROUND", False)
        self.addCleanup(setattr, poster_look, "_shadow", was)
        poster_look.BACKGROUND = True

        def shadow(s):
            done.append((threading.current_thread().name, bool(poster_look._previews)))
            return was(s)
        poster_look._shadow = shadow
        card = poster_look.preview(self.pic, "", 80)
        self.assertLessEqual(max(card.get_size()), 80)
        for _ in range(200):
            if poster_look._previews and not poster_look.making():
                break
            time.sleep(0.01)
        self.assertEqual(done, [("posters", False)])
        self.assertIsNot(poster_look.preview(self.pic, "", 80), card)

    def test_only_the_tiles_that_show_are_asked_for(self):
        asked = []
        tile = pygame.Surface((10, 10))
        tiles = [(lambda side, i=i: asked.append(i) or tile, str(i)) for i in range(30)]
        c = pygame.Surface((720, 480))
        top = poster_pick.top_row(15, 30)
        poster_pick._grid(c, tiles, 15, poster_pick.panel_rect(c), top)
        self.assertEqual(asked, list(range(top * 4, top * 4 + 12)))     # 12 at a time, the chosen one among them
        self.assertIn(15, asked)

    def test_the_grid_moves_by_rows_and_pages(self):
        step = poster_pick._step
        self.assertEqual(step(1, "down", 11), 5)
        self.assertEqual(step(9, "down", 11), 9)                         # the last row: stays
        self.assertEqual(step(6, "down", 11), 10)                        # to the short last row's end
        self.assertEqual(step(5, "up", 11), 1)
        self.assertEqual(step(10, "right", 11), 0)                       # round at the end
        self.assertEqual(step(3, "r", 40), 15)                           # R1: a page of 12
        self.assertEqual(step(3, "l", 40), 0)
        self.assertEqual(poster_pick.top_row(13, 40, 0), 1)              # scrolled just enough to show it
        self.assertEqual(poster_pick.top_row(2, 40, 1), 0)


class SearchWhilePicking(unittest.TestCase):
    """L1 while a poster's game is picked (owner 2026-12-24, SP 6: the search opened, A and B still went to the picker behind it)."""

    def setUp(self):
        pygame.init()
        from cartshelf import scraper
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        for sid, names in (("gb", ["Zelda", "Tetris"]), ("nes", ["Zelda II", "Contra", "Metroid"])):
            (base / "roms" / sid).mkdir(parents=True)
            for n in names:
                (base / "roms" / sid / f"{n}.zip").write_bytes(b"x")
        cfg = load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True)
        cfg.animations = False
        self.fetch, scraper.fetch_art = scraper.fetch_art, self.no_fetch
        self.app = app = App(cfg, headless=True)
        app.whats_new = None
        app.launch = lambda *a: self.fail("a game started")
        app.desk = [desk.Placement(desk.STICKERS[0], 100, 100), desk.Placement(desk.STICKERS[1], 400, 100)]
        app.enter_shelf(self.at("gb"))
        app.open_desk_editor()
        self.editor = app.desk_editor
        self.wall = [vars(p).copy() for p in self.editor.placements]
        poster_pick.start(app)

    @staticmethod
    def no_fetch(*a, **k):
        raise OSError("no network in a test")

    def tearDown(self):
        from cartshelf import scraper
        scraper.fetch_art = self.fetch
        flow = self.app.poster_pick
        if flow is not None and flow.looking is not None:
            flow.looking.join(10)
        self.app.sounds.suspend()                            # (never pygame.quit: the pictures the other tests here made are kept)
        self.tmp.cleanup()

    def at(self, sid):
        return [s.id for s in self.app.shelves].index(sid)

    def press(self, *presses):
        for a in presses:
            self.app.on_action(a)
            self.app.render()

    def same_wall(self):
        self.assertEqual([vars(p) for p in self.editor.placements], self.wall)

    def find(self, words):
        self.press("l")
        self.app.search.type_text(words)
        self.press("start")

    def test_every_press_is_the_searchs_own(self):
        self.press("l")
        app, flow = self.app, self.app.poster_pick
        self.press("a", "y", "a", "x", "right", "a")
        self.assertEqual(app.search.query, "q qw")
        self.assertIs(app.poster_pick, flow)
        self.assertEqual((flow.stage, app.desk_editor), ("game", None))
        self.press("b", "b", "b", "b")                       # each deletes a letter
        self.assertEqual(app.search.query, "")
        self.press("b")                                      # nothing left: closed, still picking
        self.assertIsNone(app.search)
        self.assertEqual((app.poster_pick, flow.stage, app.shelf.id), (flow, "game", "gb"))
        self.press("b")
        self.assertIs(app.desk_editor, self.editor)
        self.same_wall()

    def test_the_game_found_goes_to_the_poster(self):
        app = self.app
        self.find("metroid")
        self.assertEqual((app.shelf.id, app.game.title), ("search", "Metroid"))
        self.assertEqual(poster_pick.hints(app)[1], ("B", "All games"))
        self.press("a")
        self.assertEqual((app.poster_pick.stage, app.poster_pick.game.title), ("style", "Metroid"))
        self.press("b")                                      # another game: the matches again
        self.assertEqual((app.poster_pick.stage, app.shelf.id), ("game", "search"))
        self.press("a")
        with mock.patch.object(self.app, "notify"):
            app.poster_pick.shape = ""
            poster_pick._put(app, app.poster_pick, str(Path(self.tmp.name) / "x.png"))
        self.assertIs(app.desk_editor, self.editor)
        self.assertEqual(self.editor.chosen.sticker, poster.for_game("nes:Metroid.zip"))
        self.assertIsNone(app.search_shelf)                  # the search went with the picking
        self.assertEqual((app.mode, app.shelf.id), ("shelf", "gb"))

    def test_b_goes_back_one_step_at_a_time(self):
        app = self.app
        self.find("zelda")
        self.press("l")                                      # searched again from the matches, with the words
        self.assertEqual(app.search.query, "zelda")
        self.press("select", "b")
        self.assertEqual((app.shelf.id, app.search_shelf), ("gb", None))
        self.assertIsNotNone(app.poster_pick)
        self.assertEqual(poster_pick.hints(app)[1], ("B", "Back to the wall"))
        self.press("b")
        self.assertIs(app.desk_editor, self.editor)
        self.same_wall()

    def test_a_search_open_before_stays(self):
        app = self.app
        self.press("b")
        app.desk_editor = None
        app.open_search("zelda")
        app.show_search_results()
        app.open_desk_editor()
        self.editor = app.desk_editor
        poster_pick.start(app)
        self.press("b")
        self.assertIs(app.desk_editor, self.editor)
        self.assertEqual(app.shelf.id, "search")

    def test_no_other_button_does_anything(self):
        app = self.app
        before = (app.shelf.id, dict(app.cfg.shelf_sorts or {}), app.cfg.games_zoom)
        for a in ("r", "x", "y", "select", "start", "menu", "hold"):
            with mock.patch.object(app.input, "is_down", lambda name, a=a: name == a):
                self.press(a)
                app.t += 5
                app._held_select(app.t)
                app._r_tick()
                app._start_tick(0.1)
            for name in ("menu", "search", "studio", "switcher", "filter_pick", "page", "resume_prompt", "_spin"):
                self.assertIsNone(getattr(app, name), (a, name))
            self.assertEqual(app.poster_pick.stage, "game", a)
        self.assertEqual((app.shelf.id, dict(app.cfg.shelf_sorts or {}), app.cfg.games_zoom), before)
        self.assertTrue(app.covered())                       # nothing opens by itself over it either
        self.press("b")
        self.same_wall()

    def test_random_presses_never_touch_the_wall(self):
        app, rng = self.app, random.Random(5)
        for _ in range(400):
            a = rng.choice(("l", "l", "a", "b", "y", "x", "r", "select", "start", "up", "down", "left", "right", "l2", "r2"))
            if app.desk_editor is not None:                  # (B from the shelf: back in the editor, seen as such)
                self.assertIsNone(app.search)
                poster_pick.start(app)
            app.on_action(a)
            self.same_wall()
            if app.poster_pick is None:
                self.assertIs(app.desk_editor, self.editor)

    def test_a_game_from_outside_keeps_the_wall(self):
        app = self.app
        self.editor.placements[0].x += 40
        self.editor.changed = True
        x = self.editor.placements[0].x
        self.find("zelda")
        poster_pick.leave(app)
        app.close_desk_editor()
        self.assertEqual((app.poster_pick, app.search_shelf, app.desk[0].x), (None, None, x))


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

    def test_a_carried_one_moves_over_the_others_but_isnt_put_down_there(self):
        """owner 12-24: carry it past the others freely; the ring turns red over one, and A doesn't put it down there."""
        e = self.ed([desk.Placement("heart", 200, 200), desk.Placement("star5", 400, 200)])
        e.selected = 0
        e.action("a")
        start = (e.chosen.x, e.chosen.y)
        seen_blocked = False
        for _ in range(40):
            e.action("right")
            seen_blocked = seen_blocked or e.blocked()
            if e.blocked():
                e.action("a")                                    # over the star: refused, still held
                self.assertTrue(e.held)
                self.assertIn("No room", e.message)
        self.assertTrue(seen_blocked)                            # it went over the star...
        self.assertGreater(e.chosen.x, 400)                      # ...and on past it
        e.action("a")
        self.assertFalse(e.held)
        e.selected = len(e.placements) - 1
        e.action("a")
        for _ in range(60):
            e.action("left")
            if e.blocked():
                break
        self.assertTrue(e.blocked())
        e.settle()                                               # the editor closes over the star: back where it was lifted
        self.assertFalse(e.held)
        self.assertEqual(e._overlap(e.selected), 0)
        self.assertGreater(e.chosen.x, 400)
        del start

    def test_closing_over_another_puts_it_back(self):
        """B and START alike (START let go of it first until 2026-12-24, so the two were saved on top of each other)."""
        for button in ("b", "start"):
            with self.subTest(button):
                e = self.ed([desk.Placement("heart", 200, 200), desk.Placement("star5", 300, 200)])
                e.selected = 0
                e.action("a")
                for _ in range(12):
                    e.action("right")
                    if e.blocked():
                        break
                self.assertTrue(e.blocked())
                self.assertEqual(e.action(button), "close")
                self.assertFalse(e.held)
                self.assertEqual((e.chosen.x, e.chosen.y), (200, 200))
                self.assertIn("Put back", e.message)

    def test_the_ring_is_red_while_it_cant_go_down(self):
        from cartshelf import desk_look
        e = self.ed([desk.Placement("heart", 300, 200), desk.Placement("star5", 400, 200)])
        e.selected = 0
        e.action("a")
        rings = []
        real = desk_look._ring
        self.addCleanup(setattr, desk_look, "_ring", real)
        desk_look._ring = lambda c, x, y, r, held, blocked=False: rings.append(blocked)
        c = pygame.Surface((720, 480))
        desk_look.draw_editor(c, e)
        while not e.blocked():
            e.action("right")
        desk_look.draw_editor(c, e)
        self.assertEqual(rings, [False, True])

    def test_x_skips_a_style_that_would_overlap(self):
        """SP 6 t1: X on a Framed tall poster seemed to do nothing (Framed wide, next, would have overlapped its neighbour)."""
        from cartshelf import desk_look
        tall = desk.Placement("poster:r", 300, 200, 0, False, 1.0, "frame_tall")
        half = desk_look.placed("poster:r", 0, 1.0, "frame_tall", "").get_width() // 2
        e = self.ed([tall, desk.Placement("heart", 300 + half + 40, 200)])
        e.selected = 0
        e.action("a")
        self.assertEqual(e._overlap(e.selected), 0)
        e.carry = False                         # (the finger editor: nothing may overlap even while held)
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
        half = desk_look.placed("poster:r", 0, 1.0, "record", "").get_width() // 2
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
        self.assertGreater(e._overlap(e.selected), 0)            # carried: it may grow over the heart...
        self.assertTrue(e.blocked())                             # ...but can't be put down so
        e.carry = False                                          # the finger editor: growing stops at the heart
        e.chosen.size = before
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
        e.action("left")                                          # further in: carried there, but not put down
        self.assertTrue(e.blocked())
        e.action("right")
        e.action("right")                                         # apart: fine
        self.assertLess(e._overlap(e.selected), was)
        e.action("a")
        self.assertFalse(e.held)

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


class PickerPacingTest(unittest.TestCase):
    """SP 5 g1: behind the picker the hidden cart bob redrew the whole screen 15 times a second. The panel is a still page now,
    redrawn on a press, and only the loading bar moves (30 a second)."""

    def _app(self, stage, busy=False, menu=None):
        from types import SimpleNamespace
        pick = SimpleNamespace(stage=stage, busy=busy)
        return SimpleNamespace(poster_pick=pick, menu=menu)

    def test_covers_only_the_style_and_art_pages(self):
        self.assertTrue(poster_pick.covers(self._app("style")))
        self.assertTrue(poster_pick.covers(self._app("art")))
        self.assertFalse(poster_pick.covers(self._app("game")))          # the shelf shows: its cart may bob
        self.assertFalse(poster_pick.covers(self._app("art", menu=object())))   # Accounts over it
        from types import SimpleNamespace
        self.assertFalse(poster_pick.covers(SimpleNamespace(poster_pick=None, menu=None)))

    def test_only_the_loading_bar_moves(self):
        self.assertTrue(poster_pick.sliding(self._app("style", busy=True)))
        self.assertFalse(poster_pick.sliding(self._app("style")))
        self.assertFalse(poster_pick.sliding(self._app("game", busy=True)))

    def test_redraw_says_why(self):
        from cartshelf import redraw
        from types import SimpleNamespace
        app = self._app("art", busy=True)
        app.__dict__.update(_renders=999, animating=False, idle_motion=False, shelf_label=None, t=0.0,
                            renderer=SimpleNamespace(level_moving=lambda now: False))
        self.assertEqual(redraw.live(app, 0.0), "poster search")

    def test_the_chosen_tiles_words_sit_under_the_grid(self):
        c = pygame.Surface((640, 480))
        full = poster_pick.panel_rect(c)
        c.fill((0, 0, 0))
        poster_pick._corner(c, "Box art, PC  -  the first of 4 pictures for this style")
        top = pygame.Rect(full.right - 200, 0, 200, full.y + 40)       # where the amber SD pill shows: nothing drawn there
        self.assertFalse(any(c.get_at((x, y))[:3] != (0, 0, 0) for x in range(top.x, top.right, 3) for y in range(top.y, top.bottom, 3)))
        self.assertTrue(any(c.get_at((x, y))[:3] != (0, 0, 0) for x in range(full.x, full.x + 200, 2)
                            for y in range(full.bottom - 30, full.bottom)))


from cartshelf.scale import px as P


class SpinnerTest(unittest.TestCase):
    """While pictures are still being fetched a turning spinner says so on both pages; it goes when everything is in."""

    def test_words_follow_the_work(self):
        from types import SimpleNamespace
        self.assertEqual(poster_pick.working(SimpleNamespace(busy=True, more_from=None, putting=None)), "Still getting pictures")
        self.assertEqual(poster_pick.working(SimpleNamespace(busy=False, more_from=12, putting=None)), "Loading more pictures")
        self.assertEqual(poster_pick.working(SimpleNamespace(busy=False, more_from=None, putting=object())), "Getting the full picture")
        self.assertEqual(poster_pick.working(SimpleNamespace(busy=False, more_from=None, putting=None)), "")

    def test_it_turns_and_stays_clear_of_the_grid(self):
        c = pygame.Surface((640, 480))
        a = c.copy(); b = c.copy()
        box = poster_pick._working(a, None, "Still getting pictures", ms=0)
        poster_pick._working(b, None, "Still getting pictures", ms=250)
        self.assertGreater(box.w, 0)
        self.assertNotEqual(pygame.image.tobytes(a, "RGB"), pygame.image.tobytes(b, "RGB"))     # it moves
        full = poster_pick.panel_rect(c)
        self.assertLessEqual(box.bottom, full.y + P(58))                 # above the grid
        self.assertGreaterEqual(box.top, full.y + P(14))                 # below where the amber SD pill reaches
        self.assertEqual(poster_pick._working(c, None, ""), pygame.Rect(0, 0, 0, 0))   # nothing on its way: nothing shown


class LineUpTests(unittest.TestCase):
    """Posters catch on each other's top, middle and bottom while moved, and on each other's height while resized, with a thin
    guide line; the next press goes on past (owner 12-24: two posters 8 px apart looked in line while one was held)."""

    def setUp(self):
        pygame.init()
        from cartshelf import art, desk_look
        art.reset_fonts()
        self.outline = desk_look.outline
        poster_look.clear()

    def ed(self, placements):
        tick = iter(range(0, 10 ** 6, 2))                  # presses 2 s apart: taps, not a held D-pad's glide
        e = desk.Editor(list(placements), posters=[], styles=True, outline=self.outline, clock=lambda: next(tick))
        e.selected = len(e.placements) - 1
        e.action("a")                                      # held
        return e

    def test_a_poster_off_the_grid_line_catches_it_and_moves_on(self):
        a = desk.Placement("poster:a", 200, 203, 0, False, 1.0, "tall")
        b = desk.Placement("poster:b", 420, 180, 0, False, 1.0, "tall")
        e = self.ed([a, b])
        box_a = e._box(0)
        for _ in range(6):
            e.action("down")
            if e.guides:
                break
        self.assertEqual(e._box(e.selected).top, box_a.top)              # exactly in line, though 3 px off the 8 px grid
        self.assertEqual(e.guides[0][:2], ("h", box_a.top))
        self.assertEqual(e.message, "In line")
        y = e.chosen.y
        e.action("down")                                                  # one more press: on past it
        self.assertEqual(e.chosen.y, y + desk.GRID)
        self.assertEqual(e.guides, [])

    def test_resizing_catches_the_other_posters_height(self):
        a = desk.Placement("poster:a", 200, 200, 0, False, 1.3, "frame_tall")
        b = desk.Placement("poster:b", 480, 200, 0, False, 1.0, "tall")
        e = self.ed([a, b])
        other = e._box(0)
        for _ in range(8):
            e.action("r2")
            if "same" in e.message:
                break
        self.assertIn("same", e.message)
        mine = e._box(e.selected)
        self.assertEqual(mine.h if "height" in e.message else mine.w, other.h if "height" in e.message else other.w)

    def test_a_held_poster_is_drawn_where_it_is(self):
        from cartshelf import desk_look
        p = desk.Placement("poster:a", 300, 200, 0, False, 1.0, "tall")
        e = self.ed([p])
        c = pygame.Surface((720, 480))
        calls = []
        real = desk_look.draw_one
        self.addCleanup(setattr, desk_look, "draw_one", real)
        desk_look.draw_one = lambda c, name, x, y, *a: calls.append((x, y)) or real(c, name, x, y, *a)
        desk_look.draw_editor(c, e)
        self.assertEqual(calls[0], desk_look._at(c, e.chosen))           # no lift: in line looks in line


class KeptPageTest(unittest.TestCase):
    """SP 5 g3: a press redrew 12 tiles and the panel's words (17 ms). The page is kept; a press draws the chosen tile alone."""

    def test_a_press_draws_only_the_chosen_tile(self):
        from unittest import mock
        pygame.init()
        flow = poster_pick.Flow(None, None, "shelf")
        flow.game, flow.stage, flow.shape = SimpleNamespace(title="A game", key="k"), "art", "tall"
        flow.cands = [(f"Picture {n}", f"/x/{n}.png", "") for n in range(20)]
        pics = {}
        c = pygame.Surface((720, 480))
        back = pygame.Surface((720, 480))
        poster_pick._PAGE.clear()
        drawn = []
        real = poster_pick._tile
        with mock.patch.object(poster_look, "preview", side_effect=lambda p, s, side: pics.setdefault((p, side), pygame.Surface((side, side)))), \
                mock.patch.object(poster_pick, "_tile", side_effect=lambda *a: drawn.append(a[4]) or real(*a)), \
                mock.patch.object(poster_pick, "can_load_more", return_value=False):
            poster_pick.draw_art(c, flow, back, lambda *a: None)
            self.assertEqual(drawn.count(False), 12)                   # the first frame: the whole page
            drawn.clear()
            flow.sel = 1
            poster_pick.draw_art(c, flow, back, lambda *a: None)
            self.assertEqual(drawn, [True])                            # a press: the chosen tile alone
            drawn.clear()
            flow.sel = 12                                              # scrolled a row: the whole page again
            poster_pick.draw_art(c, flow, back, lambda *a: None)
            self.assertEqual(drawn.count(False), 12)


class PictureTilesTest(unittest.TestCase):
    def test_picture_tiles_have_no_caption_and_a_larger_picture(self):
        rect = pygame.Rect(0, 0, 400, 330)
        tiles = [(lambda side: pygame.Surface((side, side)), "Picture 1")]
        with_cap = poster_pick._layout(tiles, rect)[0][0]
        without = poster_pick._layout(tiles, rect, captions=False, aspect=2 / 3)[0][0]
        self.assertIsNone(without[2])
        self.assertGreater(without[1].get_width(), with_cap[1].get_width())


class BigPreviewTest(unittest.TestCase):
    """owner 12-28: the hovered tile is shown large at the panel's right, on the styles page and the pictures page; the panel
    stays the same size (as much wall in view as before)."""

    def test_the_hovered_one_is_shown_large(self):
        from unittest import mock
        pygame.init()
        flow = poster_pick.Flow(None, None, "shelf")
        flow.game, flow.stage, flow.shape = SimpleNamespace(title="A game", key="k"), "art", "tall"
        flow.cands = [(f"Picture {n}", f"/x/{n}.png", "From a site") for n in range(8)]
        flow.sel = 3
        asked = []
        c = pygame.Surface((640, 480))
        poster_pick._PAGE.clear()
        with mock.patch.object(poster_look, "preview", side_effect=lambda p, s, side: asked.append((p, side)) or pygame.Surface((side, side))), \
                mock.patch.object(poster_pick, "can_load_more", return_value=False):
            poster_pick.draw_art(c, flow, pygame.Surface((640, 480)), lambda *a: None)
        big = max(side for _p, side in asked)
        self.assertEqual([p for p, side in asked if side == big], ["/x/3.png"])     # the hovered one, large
        tile = min(side for _p, side in asked)
        self.assertGreater(big, 2 * tile)
        self.assertTrue(poster_pick.panel_rect(c).contains(poster_pick._big_rect(c)))
        self.assertFalse(poster_pick._content(c).colliderect(poster_pick._big_rect(c)))
