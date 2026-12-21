"""The Cart Editor's Reset tile (owner, 2026-11-24: "a 6th tile here to reset to default style for the given cart? this would reset it's shape to the orig
too"; at once, the tile is Undo as long as the editor is open; the shape of its shelf)."""
import copy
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

from cartshelf import cart_console, cart_shuffle, console_colours as cc, pointer, scale, shapes, shells, studio  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.scale import px as P  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402,F401

GAMES = (("n64", "z64", ("A", "B")), ("psx", "chd", ("D",)), ("ports", "sh", ("F", "G", "H")))
ORANGE = {"colour": "#e0782c", "finish": "clear"}
ORIGINAL = {"colour": "original", "finish": "solid"}          # pinned while its shelf has a colour (Reset = the system's own, 2026-12-21)


class Base(unittest.TestCase):
    profile = "rg34xx-sp"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        self.addCleanup(cart_shuffle.ON.__setitem__, 0, cart_shuffle.ON[0])
        roms = Path(tmp.name, "roms")
        for sid, ext, names in GAMES:
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / f"{n}.{ext}").write_bytes(b"x")
        self.tmp, self.data = Path(tmp.name), Path(tmp.name, "data")
        self.app = App(load_config(str(roms), str(self.data), dry_run=True, windowed=True, profile=self.profile), headless=True)
        self.app.cfg.animations = False
        self.app.theme.bar_mode, self.app.theme.bar_style = "carts", "system"

    def pictures(self, game):
        out = []
        for n, kind in enumerate(("art", "alt")):
            p = self.tmp / f"{game.title}{n}.png"
            s = pygame.Surface((200, 280))
            s.fill((60 + 90 * n, 120, 200 - 90 * n))
            pygame.image.save(s, str(p))
            out.append((kind, p))
        game.label_kind, game.label = out[0]
        game.__dict__["choices"] = tuple(out)
        return out

    def open(self, sid, own=None, i=0, pictures=True):
        app = self.app
        app.mode, app.menu, app.studio = "home", None, None
        app.enter_shelf([s.id for s in app.shelves].index(sid))
        app.set_index(i)
        app.fx.items.clear()
        if pictures and "_pics" not in app.game.__dict__:
            app.game.__dict__["_pics"] = self.pictures(app.game)
        key = app.game.key
        if own is not None:
            app.theme.cart_games[key] = dict(own)
            app.renderer.art.forget(key)          # as the app's own writers do (Studio._saved): closing the editor builds the selected cart at once
        app.build_shelves()
        app.set_index(next(k for k, g in enumerate(app.shelf.games) if g.key == key))
        app.open_studio()
        app.studio_move = None
        st = app.studio
        self.assertIsNotNone(st)
        st.sel = st.options().index("reset")
        return st

    def own(self):
        return dict(self.app.theme.cart_games.get(self.app.game.key, {}))

    def saved(self):
        return json.loads((self.data / "theme.json").read_text(encoding="utf-8"))["cart_games"]

    def sub(self):
        st = self.app.studio
        return studio.tile_name(st, "reset"), studio._sub(st, "reset"), studio.dimmed(st, "reset")


class WhatItResets(Base):
    def test_label_colours_finish_and_shape(self):
        st = self.open("ports", {"shape": "gba", **ORANGE})
        pic = str(st.choices[1][1])
        st._set(label=pic, label_shape="gba", label_hue=0.3)
        self.assertEqual((st.game.system.media, st.finish()), ("gba", "clear"))
        self.app.on_action("a")
        self.assertEqual((self.own(), self.saved()), ({}, {}))
        self.assertEqual(self.app.game.system.media, "port")                         # its shelf's
        self.assertIs(self.app.studio, st)
        self.assertEqual((st.printer, st.grid, st.hue_sel, st.group), (0, 0, 0, 0))
        self.assertEqual(st.shape_choices()[st.shape_sel][0], "port")
        self.assertEqual(st.options()[st.sel], "reset")                              # (a Deck has other tiles)
        self.assertEqual(self.sub(), ("Undo", "My style back", False))

    def test_what_stays(self):
        st = self.open("ports", {"shape": "gba", "bottom": "n64", **ORANGE})
        th, key = self.app.theme, st.game.key
        th.cart_systems = {"ports": {"colour": "#2f6fd8"}}
        th.console_systems = {"gba": {"colour": "#3c9a4c", "finish": "clear"}}
        th.cart_games["other"] = {"colour": "#c8352e"}
        self.app.state.toggle_favorite(key)
        self.app.state.played(key, 60)
        before = copy.deepcopy((th.cart_systems, th.console_systems, th.bar_style, self.app.state.favorites, self.app.state.plays))
        files = {p.name: p.read_bytes() for p in self.tmp.glob("*.png")}
        self.app.on_action("a")
        self.assertEqual(self.own(), {"bottom": "n64", **ORIGINAL})                  # whose bar it is, too; drawn, not the shelf's blue
        self.assertEqual(copy.deepcopy((th.cart_systems, th.console_systems, th.bar_style, self.app.state.favorites, self.app.state.plays)), before)
        self.assertEqual(th.cart_games["other"], {"colour": "#c8352e"})
        self.assertEqual({p.name: p.read_bytes() for p in self.tmp.glob("*.png")}, files)
        self.assertEqual([c[1] for c in st.choices[:2]], [c[1] for c in self.app.game.__dict__.get("_pics") or st.choices[:2]])

    def test_the_system_s_own_colour_not_the_shelf_s(self):
        """Owner 2026-12-21: Reset = "the default style ... and default color of that system", not the shelf's colour."""
        self.app.theme.cart_systems = {"n64": {"colour": "#2f6fd8", "finish": "glossy"}}
        st = self.open("n64", {"colour": "#e0782c", "finish": "clear"})
        self.app.on_action("a")
        self.assertEqual(shells.resolve(self.app.theme, st.game), ("original", "solid"))
        self.assertEqual((self.own(), st.game.system.media), (ORIGINAL, "n64"))
        self.assertEqual(self.app.theme.cart_systems, {"n64": {"colour": "#2f6fd8", "finish": "glossy"}})   # the shelf keeps it
        self.assertEqual(self.sub(), ("Undo", "My style back", False))
        self.app.on_action("a")
        self.assertEqual(self.own(), {"colour": "#e0782c", "finish": "clear"})
        self.app.on_action("a")
        self.app.close_studio()
        self.open("n64")                                                             # later: nothing left to reset
        self.assertEqual(self.sub(), ("Reset", "Already default", True))

    def test_a_game_on_the_shelf_s_colour_goes_to_the_system_s(self):
        self.app.theme.cart_systems = {"n64": {"colour": "#2f6fd8"}}
        self.open("n64")
        self.assertEqual(self.sub(), ("Reset", "Back to default", False))
        self.app.on_action("a")
        self.assertEqual(self.own(), ORIGINAL)

    def test_no_shelf_colour_stores_nothing(self):
        self.open("n64", {"colour": "#e0782c", "finish": "clear"})
        self.app.on_action("a")
        self.assertEqual(self.own(), {})

    def test_the_shape_of_the_whole_shelf(self):
        self.app.theme.cart_systems = {"ports": {"shape": "nes"}}
        st = self.open("ports", {"shape": "gba", **ORANGE})
        self.assertEqual(st.game.system.media, "gba")
        self.app.on_action("a")                                                      # its system's shape, not the shelf's
        self.assertEqual((st.game.system.media, self.app.theme.cart_systems), ("port", {"ports": {"shape": "nes"}}))
        self.assertEqual(self.own(), {"shape": "port"})

    def test_a_shuffle_of_this_game(self):
        st = self.open("ports", {"shape": "gba", "shuffled": True, cart_console.DEALT: {"colour": "#3c9a4c", "finish": "clear"}})
        self.assertTrue(st.styled())
        self.app.on_action("a")
        self.assertEqual((self.own(), st.game.system.media), ({}, "port"))

    def test_the_shuffle_of_all_systems_stays(self):
        cart_shuffle.ON[0] = True
        st = self.open("n64", {**ORANGE, "label": "text"})
        th = self.app.theme
        th.cart_shuffle = {"seed": 7}
        self.assertEqual(shells.resolve(th, st.game), ("#e0782c", "clear"))          # its own colour wins
        self.app.on_action("a")
        self.assertEqual((self.own(), th.cart_shuffle), ({}, {"seed": 7}))
        self.assertEqual(shells.resolve(th, st.game), cart_shuffle.of(th, st.game))  # then the shuffle's shows
        self.app.on_action("a")
        self.assertEqual((self.own(), th.cart_shuffle), ({**ORANGE, "label": "text"}, {"seed": 7}))

    def test_a_colour_the_shuffle_hides_is_left_for_back_to_before(self):
        """PC's review: it doesn't show, so taking it away changes nothing on the cart, and "Back to before" would have lost it."""
        cart_shuffle.ON[0] = True
        st = self.open("n64", {**ORANGE, "hsv": [30, 80, 90]})
        th = self.app.theme
        th.cart_shuffle = {"seed": 7, "over": [st.game.key]}
        self.assertEqual(self.sub(), ("Reset", "Already default", True))
        st._set(label="text")
        shown = shells.resolve(th, st.game)
        st.sel = st.options().index("reset")
        self.app.on_action("a")
        self.assertEqual((self.own(), th.cart_shuffle), ({**ORANGE, "hsv": [30, 80, 90]}, {"seed": 7, "over": [st.game.key]}))
        self.assertEqual(shells.resolve(th, st.game), shown)
        self.app.on_action("a")
        self.assertEqual(self.own(), {**ORANGE, "hsv": [30, 80, 90], "label": "text"})
        th.cart_shuffle = {}
        self.assertEqual(shells.resolve(th, st.game), ("#e0782c", "clear"))

    def test_the_menu_s_sliders_too(self):
        """PC's review: menus.cart_colour_menu keeps the sliders' own numbers beside the colour."""
        from cartshelf import menus
        st = self.open("n64")
        self.app.close_studio()
        menu = menus.cart_colour_menu(self.app, game=self.app.game).load()
        for it in menu.items:
            if it.kind == "slider":
                it.change(it.value + 5 if it.value < 90 else it.value - 5)
        own = self.own()
        self.assertIn("hsv", own)
        self.assertLessEqual(set(own), set(studio.STYLE))
        st = self.open("n64")
        self.assertTrue(st.styled())
        self.app.on_action("a")
        self.assertEqual((self.own(), self.app.theme.cart_games), ({}, {}))
        self.app.on_action("a")
        self.assertEqual(self.own(), own)

    def test_every_key_the_app_writes_is_known(self):
        """A new kind of entry in cart_games has to be put in STYLE, or here with what stays."""
        self.assertEqual(set(studio.STYLE) | {"bottom"}, {"label", "label_shape", "label_hue", "colour", "finish", "hsv", "shape", "shuffled", cart_console.DEALT, "bottom",
                                                                    "shuffled_colour"})       # (the Whole shelf row's Shuffle, shelf_colours.py)

    def test_default_picked_is_no_style(self):
        st = self.open("n64", {"colour": "default", "finish": "default", "shuffled": False})
        self.assertFalse(st.styled())
        self.assertEqual(self.sub(), ("Reset", "Already default", True))

    def test_the_picture_is_the_untouched_game_s(self):
        for sid, own in (("ports", {"shape": "gba", **ORANGE}), ("n64", {"colour": "#2f6fd8", "finish": "glossy"})):
            self.open(sid)
            self.app.render()
            fresh = pygame.image.tobytes(self.app.renderer.art._base(self.app.game), "RGBA")
            self.app.close_studio()
            self.open(sid, own)
            self.assertNotEqual(pygame.image.tobytes(self.app.renderer.art._base(self.app.game), "RGBA"), fresh, sid)
            self.app.on_action("a")
            self.assertEqual(pygame.image.tobytes(self.app.renderer.art._base(self.app.game), "RGBA"), fresh, sid)
            self.app.close_studio()


class Undo(Base):
    STYLE = {"bottom": "n64", "shape": "gba", "shuffled": True, "colour": "#e0782c", "finish": "clear", "dealt": {"colour": "#3c9a4c", "finish": "solid"}}

    def test_exactly_as_it_was(self):
        st = self.open("ports", self.STYLE)
        st._set(label=str(st.choices[1][1]), label_shape="gba", label_hue=0.5)
        before, pic = copy.deepcopy(self.app.theme.cart_games), pygame.image.tobytes(self.app.renderer.art._base(st.game), "RGBA")
        places = (st.printer, st.grid, st.group, st.hue_sel, st.shape_sel)
        st._find_style(), st._find_shape()
        places = (st.printer, st.grid, st.group, st.hue_sel, st.shape_sel)
        self.app.on_action("a")
        self.assertNotEqual(self.app.theme.cart_games, before)
        self.app.on_action("a")
        self.assertEqual(self.app.theme.cart_games, before)
        self.assertEqual(json.dumps(self.app.theme.cart_games[st.game.key]), json.dumps(before[st.game.key]))        # in the file too
        self.assertEqual(self.saved()[st.game.key], before[st.game.key])
        self.assertEqual(pygame.image.tobytes(self.app.renderer.art._base(st.game), "RGBA"), pic)
        self.assertEqual((st.printer, st.grid, st.group, st.hue_sel, st.shape_sel), places)
        self.assertEqual(self.sub(), ("Reset", "Back to default", False))
        self.app.on_action("a")                                                      # and again
        self.assertEqual(self.own(), {"bottom": "n64"})

    def test_closing_ends_it(self):
        self.open("ports", self.STYLE)
        self.app.on_action("a")
        self.app.on_action("b")
        self.assertIsNone(self.app.studio)
        self.assertEqual(self.own(), {"bottom": "n64"})
        self.open("ports")
        self.assertEqual(self.sub(), ("Reset", "Already default", True))
        self.app.on_action("a")
        self.assertEqual(self.own(), {"bottom": "n64"})

    def test_another_style_picked_ends_it(self):
        for do in (lambda st: st._set(colour="#2f6fd8"), lambda st: st._set(label="text"), lambda st: st.set_shape("nes"),
                   lambda st: st.set_shelf_shape("nes", False), lambda st: st.shuffle_shelf(True)):
            st = self.open("ports", {"shape": "gba", **ORANGE})
            self.app.on_action("a")
            self.assertIsNotNone(st.undo)
            do(st)
            self.assertIsNone(st.undo)
            self.assertNotEqual(studio.tile_name(st, "reset"), "Undo")
            self.app.close_studio()
            self.app.theme.cart_systems = {}

    def test_its_bottom_bar_changed_since_is_kept(self):
        st = self.open("ports", self.STYLE)
        self.app.on_action("a")
        st.set_bottom("psx")
        self.assertEqual(studio.tile_name(st, "reset"), "Undo")
        st.sel = st.options().index("reset")
        self.app.on_action("a")
        self.assertEqual(self.own(), {**self.STYLE, "bottom": "psx"})

    def test_nothing_to_reset_does_nothing(self):
        st = self.open("n64")
        games, v = copy.deepcopy(self.app.theme.cart_games), st.version
        self.app.on_action("a")
        self.assertEqual((self.app.theme.cart_games, st.version, st.undo, st.page), (games, v, None, "list"))

    def test_the_other_pages_first(self):
        """Busy (a label goes on): no press gets through."""
        st = self.open("n64", dict(ORANGE))
        with mock.patch.object(studio.Studio, "busy", True):
            self.app.on_action("a")
        self.assertEqual(self.own(), ORANGE)


class TheTile(Base):
    def test_last_on_every_game(self):
        for sid, own in (("n64", None), ("psx", None), ("ports", None), ("ports", {"shape": "n64"}), ("ports", {"shape": "gba", "label": "text"})):
            opts = self.open(sid, own).options()
            self.assertEqual((opts[-1], opts.count("reset")), ("reset", 1), (sid, own))
            self.app.close_studio()
        self.assertEqual(len(opts), 7)

    def test_a_program_s_plain_icon(self):
        st = self.open("ports")
        with mock.patch.object(shapes, "PLAIN", st.game.system.media):
            self.assertEqual(st.options(), ["shape", "reset"])
            self.assertEqual(self.sub(), ("Reset", "Already default", True))
            self.app.theme.cart_games[st.game.key] = {"shape": "gba"}
            self.assertEqual(self.sub(), ("Reset", "Back to default", False))

    def test_not_in_a_locked_kiosk(self):
        with mock.patch.object(self.app.kiosk, "allows", side_effect=lambda f: f != "cart_studio"):
            self.app.mode = "home"
            self.app.enter_shelf([s.id for s in self.app.shelves].index("n64"))
            self.app.fx.items.clear()
            self.app.open_studio()
        self.assertIsNone(self.app.studio)

    def hints(self):
        with mock.patch.object(studio.ml, "hints", wraps=studio.ml.hints) as got:
            self.app.render()
        return got.call_args[0][1]

    def test_the_hints(self):
        self.open("n64", dict(ORANGE))
        self.assertEqual(self.hints(), [("B", "Back"), ("A", "Reset")])
        self.app.on_action("a")
        self.assertEqual(self.hints(), [("B", "Back"), ("A", "Undo")])
        self.app.close_studio()
        self.open("n64")
        self.assertEqual(self.hints(), [("B", "Back")])
        st = self.app.studio
        st.sel = 0
        self.assertEqual(self.hints()[1], ("A", "Open"))

    def test_the_tiles_fit_and_a_click_is_a(self):
        pointer.enable(True)
        self.addCleanup(pointer.enable, False)
        for sid, own, n in (("n64", {}, None), ("ports", {"shape": "gba", "label": "text", **ORANGE}, 7), ("ports", {"shape": "gba", **ORANGE}, 6), ("psx", {}, None)):
            st = self.open(sid, own)
            if n:
                self.assertEqual(len(st.options()), n)
            self.app.render()
            got = [pygame.Rect(r) for r, k, _ in pointer._hits if k == "pick"]
            self.assertEqual(len(got), len(st.options()))
            panel = pygame.Rect(P(studio.PANEL_X) + studio._off(self.app.canvas), P(72), P(720 - studio.PANEL_X), P(480 - 72))
            for i, r in enumerate(got):
                self.assertTrue(panel.contains(r), (sid, r, panel))
                for q in got[:i]:
                    self.assertFalse(r.colliderect(q))
            self.app.close_studio()

    def test_each_look_of_it_is_its_own_picture(self):
        st = self.open("n64", dict(ORANGE))
        self.app.render()
        seen = [pygame.image.tobytes(self.app.canvas, "RGB")]
        self.app.on_action("a")
        self.app.render()
        seen.append(pygame.image.tobytes(self.app.canvas, "RGB"))
        st.undo = None
        self.app.render()
        seen.append(pygame.image.tobytes(self.app.canvas, "RGB"))
        self.assertEqual(len(set(seen)), 3)

    def test_a_walk_over_all_tiles(self):
        st = self.open("ports", {"shape": "gba", "label": "text", **ORANGE})
        st.sel = 0
        seen = set()
        for a in ("right", "down", "left", "down", "right", "down", "left", "up", "right") * 3:
            self.app.on_action(a)
            seen.add(st.options()[st.sel])
        self.assertEqual(seen, set(st.options()))


class TheTilePc(TheTile):
    profile = "pc"

    def open(self, sid, own=None, i=0, pictures=True):
        if sid != "ports":
            return super().open(sid, own, i, pictures)
        p = mock.patch.object(shapes, "flexible", return_value=True)               # (this PC has no Ports: a shape-changing Nintendo 64 game)
        p.start()
        self.addCleanup(p.stop)
        return super().open("n64", own, i, pictures)

    def test_last_on_every_game(self):
        opts = self.open("ports", {"shape": "gba", "label": "text"}).options()
        self.assertEqual((opts[-1], len(opts)), ("reset", 7))


class HelpLine(Base):
    """Owner's pick 3, 2026-11-24: over the keys on the bench, for every game (with Reset nearly all have three rows of tiles)."""
    def test_every_tile_of_every_game_has_it(self):
        from cartshelf import menu_look as ml
        seen = set()
        for sid, own in (("n64", {}), ("n64", {"label": "text"}), ("psx", {}), ("ports", {}), ("ports", {"shape": "gba", "label": "text", **ORANGE})):
            st = self.open(sid, own)
            for k, o in enumerate(st.options()):
                st.sel = k
                lines = studio.help_lines(st, o)
                self.assertTrue(lines, o)
                self.assertLessEqual(len(lines), 2, lines)
                self.assertNotIn("...", "".join(lines))
                with mock.patch.object(studio, "text", wraps=studio.text) as drawn:
                    self.app.render()
                self.assertTrue(set(lines) <= {c.args[1] for c in drawn.call_args_list}, (sid, o))
                seen.add(o)
            self.app.close_studio()
        self.assertEqual(seen, set(studio.NAMES) - {"bottom"})
        self.assertLess(studio.HELP_Y + 9, ml.HINT_Y - 14)                           # over the keys

    def test_under_every_cart(self):
        from cartshelf import art
        top = studio.HELP_Y - 18 - 10
        for media in art.MEDIA:
            pic = studio._tilt(art.render_media(media, None, "Title", "SYS"), media, 1.0)
            self.assertLess(studio.CART_Y + pic.get_height() / 2 / scale.S, top, media)

    def test_not_on_the_other_pages(self):
        st = self.open("n64", dict(ORANGE))
        st.page = "shell"
        with mock.patch.object(studio, "help_lines", side_effect=AssertionError):
            self.app.render()


class HelpLinePc(HelpLine):
    profile = "pc"

    def open(self, sid, own=None, i=0, pictures=True):
        if sid != "ports":
            return super().open(sid, own, i, pictures)
        p = mock.patch.object(shapes, "flexible", return_value=True)
        p.start()
        self.addCleanup(p.stop)
        return super().open("n64", own, i, pictures)

    def test_every_tile_of_every_game_has_it(self):
        super().test_every_tile_of_every_game_has_it()


class AnimationsOn(Base):
    def test_the_paint_rises_on_the_same_shape_only(self):
        self.app.cfg.animations, self.app.cfg.motion = True, "full"
        with mock.patch.object(studio.motion, "on", lambda cfg, what: "full" if what == "paint" else ""):
            st = self.open("n64", dict(ORANGE))
            self.app.on_action("a")
            self.assertIsNotNone(st.paint)
            self.app.close_studio()
            st = self.open("ports", {"shape": "gba", **ORANGE})
            self.app.on_action("a")
            self.assertIsNone(st.paint)
            self.app.render()


if __name__ == "__main__":
    unittest.main()
