"""Look > Theme > Cart & console colours > Shuffle cart colours (cart_shuffle.py; owner's OK of picture 2A, 2026-11-24)."""
import json
import os
import random
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests import temp_dirs  # noqa: E402

import pygame  # noqa: E402

from cartshelf import cart_shuffle as cs, console_colours as cc, menus, scale, shapes, shells, systems  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.theme import Theme  # noqa: E402

GAMES = (("gbc", "gbc", 12), ("n64", "z64", 8), ("nes", "nes", 12), ("snes", "sfc", 3), ("psx", "chd", 2))


class Base(unittest.TestCase):
    profile, shown = "pc", True

    def setUp(self):
        self.root = temp_dirs.own(self)       # (removed last, tried again while the App's writers finish: WinError 145, 2026-12-04)
        self.addCleanup(pygame.quit)
        self.addCleanup(cs.ON.__setitem__, 0, cs.ON[0])
        self.addCleanup(scale.set_scale, scale.S, scale.ART)       # the PC profile sets its own
        for sid, ext, n in GAMES:
            (self.root / "roms" / sid).mkdir(parents=True)
            for i in range(n):
                (self.root / "roms" / sid / f"Game {i:02d}.{ext}").write_bytes(b"x")
        self.make()

    def make(self):
        with mock.patch("cartshelf.pc.sources", return_value=[]):
            self.app = App(load_config(str(self.root / "roms"), str(self.root / "data"), dry_run=True, windowed=True, profile=self.profile), headless=True)
        app = self.app       # (before the folder goes: its label threads end; full suites 2026-11-30, WinError 145 removing data/cache)
        self.addCleanup(lambda: self.assertTrue(app.renderer.art.stop(10.0)))
        self.th = self.app.theme

    def games(self, sid):
        return self.app.library[sid]

    def looks(self, sid=None):
        return {g.key: shells.resolve(self.th, g) for s, gs in self.app.library.items() for g in gs if sid in (None, s)}

    def shuffle(self, own=False, seed=1):
        cs.shuffle(self.app, own, random.Random(seed))


class Colours(Base):
    def test_each_gets_a_known_colour_of_its_console_in_its_plastic(self):
        before = self.looks()
        self.shuffle()
        for sid in ("gbc", "n64"):
            known = {(c, f) for _, c, f in cc.palette(sid)}
            got = set(self.looks(sid).values())
            self.assertLessEqual(got, known, sid)
            self.assertGreater(len(got), 3, sid)                              # not one for all
        white = (cc.palette("nes")[0][1], cc.palette("nes")[0][2])
        self.assertEqual(set(self.looks("nes").values()), {white, ("original", "solid")})       # one known colour: some as drawn
        for sid in ("snes", "psx"):
            self.assertEqual(self.looks(sid), {k: v for k, v in before.items() if k in self.looks(sid)}, sid)

    def test_the_same_after_a_restart_and_for_a_new_game_only_one_more(self):
        self.shuffle()
        was = self.looks()
        (self.root / "roms/n64/New.z64").write_bytes(b"x")
        self.make()
        with mock.patch("cartshelf.pc.sources", return_value=[]):
            self.app.rescan()
        now = self.looks()
        self.assertEqual({k: v for k, v in now.items() if k in was}, was)
        self.assertEqual(len(now), len(was) + 1)
        self.assertIn(now["n64:New.z64"], {(c, f) for _, c, f in cc.palette("n64")})

    def test_another_shuffle_is_another_one_and_back_is_as_it_was(self):
        before = self.looks()
        self.shuffle()
        one = self.looks()
        self.shuffle(seed=2)
        self.assertNotEqual(self.looks(), one)
        cs.back(self.app)
        self.assertEqual((self.looks(), self.th.cart_shuffle), (before, {}))
        self.assertEqual(json.loads((self.root / "data/theme.json").read_text(encoding="utf-8"))["cart_shuffle"], {})

    def test_picked_colours_stay_and_come_back(self):
        g, h = self.games("gbc")[:2]
        self.th.cart_games[g.key] = {"colour": "#123456", "finish": "glitter", "shape": "gbc"}
        self.th.cart_games[h.key] = {"dealt": {"colour": "#654321", "finish": "solid"}}
        self.th.cart_systems["n64"] = {"colour": "#222222"}
        before = self.looks()
        self.shuffle()
        self.assertEqual(shells.resolve(self.th, g), ("#123456", "glitter"))
        self.assertEqual(shells.resolve(self.th, h), ("#654321", "solid"))
        self.assertEqual(set(self.looks("n64").values()), {("#222222", "solid")})             # its system's
        self.shuffle(own=True)
        self.assertNotEqual(shells.resolve(self.th, g)[0], "#123456")
        self.assertIn(shells.resolve(self.th, g), {(c, f) for _, c, f in cc.palette("gbc")})
        self.assertEqual(shells.resolve(self.th, h), ("#654321", "solid"))                    # the shelf's own shuffle
        self.assertGreater(len(set(self.looks("n64").values())), 2)
        self.assertEqual(self.th.cart_games[g.key], {"colour": "#123456", "finish": "glitter", "shape": "gbc"})     # nothing lost
        cs.back(self.app)
        self.assertEqual(self.looks(), before)

    def test_a_colour_picked_afterwards_shows(self):
        g = self.games("gbc")[0]
        self.th.cart_games[g.key] = {"colour": "#123456"}
        self.th.cart_systems["n64"] = {"colour": "#222222"}
        self.shuffle(own=True)
        self.assertEqual(set(cs.over(self.th)), {g.key, "system:n64"})
        page = menus.cart_colour_menu(self.app, system_id="n64").load()
        next(i for i in page.items if i.label == "Finish").change("clear")
        self.assertEqual(set(self.looks("n64").values()), {("#222222", "clear")})
        from cartshelf.studio import Studio
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gbc"))
        Studio(self.app, g)._set(colour="#abcdef")
        self.assertEqual((shells.resolve(self.th, g)[0], cs.over(self.th)), ("#abcdef", []))

    def test_only_a_finish_of_its_own(self):
        g = self.games("gbc")[0]
        self.shuffle()
        colour = shells.resolve(self.th, g)[0]
        self.th.cart_games[g.key] = {"finish": "glitter"}
        self.assertEqual(shells.resolve(self.th, g), (colour, "glitter"))

    def test_use_for_all_makes_it_the_system_s(self):
        g = self.games("gbc")[0]
        self.shuffle()
        want = shells.resolve(self.th, g)
        page = menus.cart_colour_menu(self.app, game=g).load()
        next(i for i in page.items if i.label == "Use for all GBC carts").action().items[-1].action()      # (it asks first: yes)
        self.assertEqual(set(self.looks("gbc").values()), {want})

    def test_the_shape_decides(self):
        steam = systems.PC_SYSTEMS[0]
        game = SimpleNamespace(key="steam:1", system=shapes.system_in(steam, "n64"))
        deck = SimpleNamespace(key="steam:1", system=steam)
        self.shuffle()
        self.assertIn(cs.of(self.th, game), [(c, f) for _, c, f in cc.palette("n64")])
        self.assertIsNone(cs.of(self.th, deck))

    def test_a_preset_look_keeps_it_and_odd_files_are_none(self):
        self.shuffle()
        self.th.apply_preset("midnight")
        self.assertTrue(cs.state(self.th))
        for odd in (5, [], "x", {"seed": "y"}, {"seed": 3, "over": 7}, None):
            self.th.cart_shuffle = odd
            self.looks()
            self.assertEqual(cs.over(self.th), [])
        self.assertIsNone(cs.of(SimpleNamespace(), self.games("gbc")[0]))

    def test_the_carts_are_drawn_anew(self):
        art = self.app.renderer.art
        g = self.games("gbc")[0]
        one = pygame.image.tobytes(art._base(g), "RGBA")
        self.shuffle()
        self.assertEqual(len(art.base), 0)
        two = pygame.image.tobytes(art._base(g), "RGBA")
        self.assertNotEqual(one, two)
        cs.back(self.app)
        self.assertEqual(pygame.image.tobytes(art._base(g), "RGBA"), one)

    def test_the_editor_opens_on_it(self):
        from cartshelf.studio import Studio
        self.shuffle()
        self.app.enter_shelf([s.id for s in self.app.shelves].index("gbc"))
        for g in self.games("gbc"):
            st = Studio(self.app, g)
            self.assertEqual((st.group, st.shell_items()[st.grid][1]), (1, shells.resolve(self.th, g)[0]), g.key)


class ThePage(Base):
    def item(self, page, label):
        return next(i for i in page.items if i.label == label)

    def test_where_it_is(self):
        for sid in ("gbc", "n64"):
            self.app.mode = "home"
            self.app.enter_shelf([s.id for s in self.app.shelves].index(sid))
            page = menus.colour_systems(self.app)
            self.assertEqual(page.items[0].label, "Shuffle cart colours")
            self.assertEqual(page.items[page.sel].label, systems.BY_ID[sid].name)              # still opens on the shelf's
            self.assertLessEqual(len(page.items), menus.GROUP_MAX)

    def editor(self):
        app = self.app
        app.cfg.animations = False
        app.mode, app.menu = "home", None
        app.enter_shelf([s.id for s in app.shelves].index("gbc"))
        app.fx.items.clear()
        app.open_studio()
        app.studio_move = None
        return app.studio

    def hints(self):
        from cartshelf import menu_look as ml
        with mock.patch.object(ml, "hints") as got:
            self.app.render()
        return got.call_args.args[1]

    def test_x_on_the_shell_colour_page_opens_it(self):
        st = self.editor()
        self.assertNotIn(("X", "Shuffle all systems"), self.hints())                 # not on the tiles
        self.app.on_action("x")
        self.assertIs(self.app.studio, st)
        st.page = "label_colour"
        self.app.on_action("x")
        self.assertIs(self.app.studio, st)
        st.page = "shell"
        self.assertIn(("X", "Shuffle all systems"), self.hints())
        self.app.on_action("x")
        self.assertIsNone(self.app.studio)                                           # one thing open
        self.assertEqual((self.app.menu.title, self.app.mode), ("Shuffle cart colours", "shelf"))
        self.app.render()
        self.item(self.app.menu, "Shuffle all systems").action()
        self.app.on_action("b")
        self.assertEqual((self.app.menu, self.app.mode), (None, "shelf"))
        self.assertTrue(cs.state(self.th))

    def test_its_rows(self):
        page = cs.page(self.app).load()
        self.app.menu = page
        self.assertEqual([i.label for i in page.items], ["Shuffle all systems", "My own colours too", "To colour", "As they are"])   # no Back to
        self.assertEqual((self.item(page, "To colour").value, self.item(page, "As they are").value), ("32 of 37 games", "SNES, discs"))  # before yet
        self.assertEqual(self.th.cart_shuffle, {})
        self.item(page, "Shuffle all systems").action()
        self.assertEqual([i.label for i in page.items][:3], ["Shuffle again", "My own colours too", "Coloured"])
        self.assertEqual(page.items[-1].label, "Back to before")                  # there once something is shuffled (owner's pick A, 2026-11-30)
        seed = cs.state(self.th)["seed"]
        self.item(page, "Shuffle again").action()
        self.assertNotEqual(cs.state(self.th)["seed"], seed)
        page.sel = len(page.items) - 1
        self.item(page, "Back to before").action()
        self.assertEqual(([i.label for i in page.items][0], self.th.cart_shuffle), ("Shuffle all systems", {}))
        self.assertNotIn("Back to before", [i.label for i in page.items])        # gone again, the cursor on the last row there is
        self.assertEqual(page.sel, len(page.items) - 1)
        self.app.render()

    def test_my_own_colours_too_is_at_once_and_back(self):
        g = self.games("gbc")[0]
        self.th.cart_games[g.key] = {"colour": "#123456"}
        page = cs.page(self.app).load()
        self.assertEqual(self.item(page, "To colour").value, "31 of 37 games")
        self.item(page, "My own colours too").change(True)
        self.assertEqual((self.item(page, "To colour").value, self.th.cart_shuffle), ("32 of 37 games", {}))      # nothing yet
        self.item(page, "Shuffle all systems").action()
        self.assertNotEqual(shells.resolve(self.th, g)[0], "#123456")
        seed = cs.state(self.th)["seed"]
        self.item(page, "My own colours too").change(False)
        self.assertEqual((shells.resolve(self.th, g)[0], cs.state(self.th)["seed"]), ("#123456", seed))
        self.item(page, "My own colours too").change(True)
        self.assertTrue(cs.page(self.app).load().items[1].value)

    def test_a_big_library_asks_once_a_system_and_the_words_stay_short(self):
        real, asked = cs.colours, []
        g = self.games("gbc")[0]
        self.app.library["gbc"] = [g] * 3000
        for sid in ("pico8", "c64", "ports", "dreamcast"):
            self.app.library[sid] = [SimpleNamespace(key=f"{sid}:x", system=systems.BY_ID[sid])]
        with mock.patch.object(cs, "colours", lambda s: asked.append(s.id) or real(s)):
            got = cs.counted(self.app, False)
        self.assertEqual(sorted(asked), sorted(set(asked)))
        self.assertEqual(got[2], "SNES, discs, others")
        plain = systems.System("user-programs", "Program", "PROGR", shapes.PLAIN, (0, 0, 0), ())
        self.app.library["user-programs"] = [SimpleNamespace(key="user-programs:p1", system=plain)]
        self.assertEqual(cs.counted(self.app, False)[2], "SNES, discs, programs, others")

    def test_hidden_games_are_not_counted(self):
        self.app.set_hidden(self.games("gbc")[0], True)
        self.assertEqual(cs.counted(self.app, False)[:2], (31, 36))

    def test_in_a_locked_kiosk_there_is_no_such_page(self):
        from cartshelf.kiosk import ALLOWED
        self.assertNotIn("Shuffle cart colours", ALLOWED)


class Handheld(Base):
    profile = "rg34xx-sp"

    def test_not_there_until_its_speed_test(self):
        self.assertFalse(cs.ON[0])
        self.assertNotIn("Shuffle cart colours", [i.label for i in menus.colour_systems(self.app).items])
        before = self.looks()
        self.th.cart_shuffle = {"seed": 5, "over": []}                        # a theme.json from a PC
        self.assertEqual(self.looks(), before)

    def test_no_x_in_its_editor(self):
        app = self.app
        app.enter_shelf([s.id for s in app.shelves].index("gbc"))
        app.fx.items.clear()
        app.open_studio()
        st = app.studio
        st.page = "shell"
        from cartshelf import menu_look as ml
        with mock.patch.object(ml, "hints") as got:
            app.render()
        self.assertEqual(got.call_args.args[1], [("B", "Back"), ("A", "Whole shelf")])
        app.on_action("x")
        self.assertIs(app.studio, st)

    def test_a_file_turns_it_on_for_the_test(self):
        (self.root / "data").mkdir(exist_ok=True)
        (self.root / "data" / "cart_shuffle").write_text("")
        self.make()
        self.assertTrue(cs.ON[0])
        self.assertIn("Shuffle cart colours", [i.label for i in menus.colour_systems(self.app).items])


class Kept(unittest.TestCase):
    def test_saved_and_loaded(self):
        with tempfile.TemporaryDirectory() as d:
            th = Theme.load(Path(d) / "theme.json")
            th.cart_shuffle = {"seed": 7, "over": ["a"]}
            th.save()
            self.assertEqual(Theme.load(Path(d) / "theme.json").cart_shuffle, {"seed": 7, "over": ["a"]})


if __name__ == "__main__":
    unittest.main()
