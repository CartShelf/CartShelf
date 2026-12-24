"""#28, step 3: carts in their console's colours, and Match my console (cart_console.py)."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import cart_console as own, console_colours as cc, menus, pointer, shells, studio, systems  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared

EVERY = list(systems.SYSTEMS) + list(systems.PC_SYSTEMS) + list(systems.PC_EMU_SYSTEMS)


def of(sid):
    return next(s for s in EVERY if s.id == sid)


def shaped(sid, media):
    base = of(sid)
    return SimpleNamespace(id=base.id, media=media, _base=base, name=base.name, short=base.short)


class WhoseTests(unittest.TestCase):
    def test_a_game_in_its_own_shape(self):
        for sid in ("n64", "gba", "gb", "gbc", "nes", "snes", "megadrive", "nds", "n3ds", "switch", "psp", "pcengine", "mastersystem"):
            self.assertEqual(own.console_of(of(sid)), sid)
        self.assertEqual(own.console_of(of("gamegear")), "gamegear")          # drawn as the Master System's cart, its own presets
        self.assertEqual(own.presets(of("gamegear")), cc.palette("gamegear"))

    def test_another_shape_decides(self):
        self.assertEqual(own.console_of(shaped("steam", "n64")), "n64")
        self.assertEqual(own.console_of(shaped("ports", "gbc")), "gbc")
        self.assertEqual(own.presets(shaped("steam", "n64")), cc.palette("n64"))
        for media in ("port", "cd", "disc", "dvd", "gcdisc", "floppy", "pico8", "stream"):
            self.assertIsNone(own.console_of(shaped("steam", media)))

    def test_none(self):
        for sid in ("psx", "dreamcast", "pcenginecd", "wii", "gc", "ps2", "c64", "pico8", "ports", "steam"):
            self.assertEqual((own.console_of(of(sid)), own.presets(of(sid)), own.items(None, of(sid))[1:]), (None, (), []), sid)
            self.assertFalse(own.offered(None, of(sid)))
        self.assertIsNone(own.console_of(None))

    def test_the_presets_offered(self):
        n = sum(len(own.presets(s)) for s in EVERY)
        self.assertEqual(n, 92)                                                # of 133: no disc systems, no floppy
        for s in EVERY:
            for name, colour, finish in own.presets(s):
                self.assertEqual(own.preset_name(s, colour.upper(), finish), name)
        self.assertIsNone(own.preset_name(of("n64"), "#123456", "solid"))

    def test_snes_has_only_match(self):
        self.assertEqual(own.items(None, of("snes")), [("Auto", "original", None), ("Match my console", "console", None)])


class ResolveTests(unittest.TestCase):
    def got(self, systems_=None, games=None, consoles=None, sid="n64", media=None):
        th = SimpleNamespace(cart_systems=systems_ or {}, cart_games=games or {}, console_systems=consoles or {})
        system = shaped(sid, media) if media else of(sid)
        return shells.resolve(th, SimpleNamespace(key="k", system=system))

    def test_match(self):
        match = {"n64": {"colour": "console"}}
        purple = {"n64": {"colour": "#7a3fa6", "finish": "clear"}}
        self.assertEqual(self.got(match), ("original", "solid"))                                    # the console as drawn
        self.assertEqual(self.got(match, consoles=purple), ("#7a3fa6", "clear"))
        self.assertEqual(self.got(match, consoles={"n64": {"colour": "#7a3fa6", "finish": "glossy"}}), ("#7a3fa6", "glossy"))
        self.assertEqual(self.got(None, {"k": {"colour": "console"}}, purple), ("#7a3fa6", "clear"))

    def test_a_finish_picked_wins(self):
        purple = {"n64": {"colour": "#7a3fa6", "finish": "clear"}}
        self.assertEqual(self.got({"n64": {"colour": "console", "finish": "glitter"}}, consoles=purple), ("#7a3fa6", "glitter"))
        self.assertEqual(self.got({"n64": {"colour": "console"}}, {"k": {"finish": "solid"}}, purple), ("#7a3fa6", "solid"))
        self.assertEqual(self.got({"n64": {"finish": "glossy"}}, {"k": {"colour": "console"}}, purple), ("#7a3fa6", "clear"))

    def test_a_games_own_colour_wins(self):
        purple = {"n64": {"colour": "#7a3fa6", "finish": "clear"}}
        self.assertEqual(self.got({"n64": {"colour": "console"}}, {"k": {"colour": "#112233"}}, purple), ("#112233", "solid"))
        self.assertEqual(self.got({"n64": {"colour": "console"}}, {"k": {"colour": "original"}}, purple), ("original", "solid"))

    def test_the_shapes_console(self):
        both = {"n64": {"colour": "#7a3fa6"}, "gba": {"colour": "#b92a30"}}
        for media, want in (("n64", "#7a3fa6"), ("gba", "#b92a30"), ("port", "original"), ("cd", "original")):
            self.assertEqual(self.got({"steam": {"colour": "console"}}, consoles=both, sid="steam", media=media)[0], want)

    def test_as_before_without(self):
        self.assertEqual(self.got(), ("original", "solid"))
        self.assertEqual(self.got({"n64": {"colour": "#111111", "finish": "clear"}}, {"k": {"colour": "#222222"}}), ("#222222", "clear"))
        self.assertEqual(self.got({"n64": {"finish": "default"}}, {"k": {"finish": "default"}}), ("original", "solid"))


class AppTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        base = Path(tmp.name)
        for sid, ext in (("n64", "z64"), ("snes", "sfc"), ("psx", "chd")):
            (base / "roms" / sid).mkdir(parents=True)
            for n in ("Amber", "Birch"):
                (base / "roms" / sid / f"{n}.{ext}").write_bytes(b"x")
        self.app = a = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1), headless=True)
        a.cfg.animations = False
        self.file = base / "data" / "theme.json"
        self.go("n64")

    def go(self, sid):
        a = self.app
        a.mode, a.menu = "home", None
        a.enter_shelf([s.id for s in a.shelves].index(sid))
        a.fx.items.clear()

    def edit(self):
        self.app.studio = studio.Studio(self.app, self.app.game)
        st = self.app.studio
        st.sel = st.options().index("shell") if "shell" in st.options() else 0
        return st

    def own(self):
        return self.app.theme.cart_games.get(self.app.game.key)

    # -- the Cart Editor

    def test_the_second_group(self):
        st = self.edit()
        st.action("a")
        self.assertEqual((st.page, st.group), ("shell", 0))
        st.action("r")
        self.assertEqual((st.group, st.grid), (1, 0))
        self.assertEqual([i[0] for i in st.shell_items()][:3], ["Auto", "Match my console", "Charcoal"])
        st.action("right")
        self.assertIsNone(self.own())                                                  # (only looked at; A picks it)
        st.action("a")
        self.assertEqual(self.own(), {"colour": "console"})
        name, colour, finish = next(p for p in cc.palette("n64") if p[2] == "clear")
        while st.shell_items()[st.grid][0] != name:
            st.action("right")
        self.assertEqual(self.own(), {"colour": "console"})
        st.action("a")
        self.assertEqual(self.own(), {"colour": colour, "finish": "clear"})            # in its own plastic, saved at once
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8"))["cart_games"], {self.app.game.key: {"colour": colour, "finish": "clear"}})
        self.assertEqual(studio._sub(st, "shell"), name)
        st.action("b")
        again = self.edit()
        self.assertEqual((again.group, again.shell_name()), (1, name))                 # opens on it
        again.action("a")
        again.action("l")
        self.assertEqual((again.group, again.grid), (0, 0))

    def test_up_from_the_top_row_is_the_other_group(self):
        """A TV's remote has no L / R (owner, 2026-11-24)."""
        now = [100.0]
        with mock.patch.object(studio.time, "monotonic", lambda: now[0]):
            st = self.edit()
            st.action("a")
            ptr, self.app.pointer = self.app.pointer, pointer.Pointer()
            for pause in (0, .1, .5, .1, 1.0):           # a mouse's wheel is "up" too: nothing, whatever the pauses
                now[0] += pause
                self.app.pointer._wheel(self.app, SimpleNamespace(y=1, x=0))
                self.assertEqual((st.page, st.group), ("shell", 0))
            self.assertFalse(self.app.pointer.wheeling)
            self.app.pointer = ptr
            st.action("up")
            self.assertEqual(st.group, 1)
            for _ in range(20):                          # held down: not back and forth
                now[0] += .1
                st.action("up")
            self.assertEqual(st.group, 1)
            now[0] += 1
            st.action("up")
            self.assertEqual((st.group, self.own()), (0, None))          # no colour changed by it
            now[0] += 1
            st.action("down")
            at = st.grid
            self.assertGreaterEqual(at, studio.COLS)
            st.action("up")
            self.assertEqual((st.group, st.grid), (0, at - studio.COLS))            # from a lower row: a row up
        st.page, st.hue_sel = "label_colour", 0
        st.action("up")
        self.assertEqual(st.group, 0)

    def test_up_does_nothing_where_there_is_one_group(self):
        self.go("psx")
        st = self.edit()
        st.page = "shell"
        st.action("up")
        self.assertEqual((st.group, st.grid), (0, 0))

    def test_the_finish_can_be_changed_after(self):
        st = self.edit()
        st.action("a")
        st.action("r")
        for _ in range(4):
            st.action("right")
        st.action("a")
        st.action("b")
        colour = self.own()["colour"]
        st._cycle_finish(1)
        self.assertEqual(self.own()["colour"], colour)

    def test_carts_without(self):
        self.go("psx")
        st = self.edit()
        self.assertNotIn("shell", st.options())
        st.page = "shell"
        st.action("r")
        self.assertEqual((st.group, st.console_items()), (0, []))

    def test_every_page_draws_and_the_title_is_a_button(self):
        a = self.app
        a.theme.console_systems = {"n64": {"colour": "#7a3fa6", "finish": "clear"}}
        st = self.edit()
        st.action("a")
        with mock.patch.object(pointer, "ACTIVE", [True]):
            for _ in range(2):
                pointer._hits.clear()
                a.toast = None
                a.renderer.draw(a.canvas, a)
                press = [x for r, k, x in pointer._hits if k == "press"]
                from cartshelf import shelf_colours
                row = len(shelf_colours.choices(st)) if shelf_colours.here(st) else 0     # (the Whole shelf row's buttons, after it)
                self.assertEqual(len(press), 1 + row)
                self.assertEqual(press[0], st.switch_group)
                picks = [x for r, k, x in pointer._hits if k == "pick"]
                self.assertEqual(len(picks), len(st.shell_items()))
                press[0]()
            pointer._hits.clear()
        self.assertEqual(st.group, 0)

    def test_a_group_that_went_away(self):
        st = self.edit()
        st.action("a")
        st.action("r")
        st.grid = 9
        with mock.patch.object(st, "console_items", return_value=[]):
            self.assertEqual((st.shell_items()[0][0], st.group, st.grid), ("Auto", 0, 0))

    # -- the menu pages

    def page(self, **kw):
        menu = menus.cart_colour_menu(self.app, **kw).load()
        return menu, {i.label: i for i in menu.items}

    def test_the_systems_page(self):
        menu, it = self.page(system_id="n64")
        names = [v for _, v in it["Colour"].options]
        self.assertIn("Match my console", names)
        self.assertEqual(names[-len(cc.palette("n64")):], [n for n, _, _ in cc.palette("n64")])
        it["Colour"].change("console")
        self.assertEqual(self.app.theme.cart_systems["n64"], {"colour": "console"})
        name, colour, finish = next(p for p in cc.palette("n64") if p[2] == "clear")
        it["Colour"].change("preset:" + name)
        self.assertEqual(self.app.theme.cart_systems["n64"], {"colour": colour, "finish": "clear"})
        self.assertEqual(it["Colour"].get(), "preset:" + name)
        it["Finish"].change("glossy")
        self.assertEqual(it["Colour"].get(), colour)                                   # the colour alone: not that preset any more
        it["Reset"].action()
        self.assertNotIn("n64", self.app.theme.cart_systems)
        _, it = self.page(system_id="psx")
        self.assertNotIn("Match my console", [v for _, v in it["Colour"].options])
        _, it = self.page(system_id="snes")
        self.assertEqual([v for _, v in it["Colour"].options][-1], "Match my console")

    def test_every_value_reads_back(self):
        for kw in ({"system_id": "n64"}, {"game": self.app.game}):
            _, it = self.page(**kw)
            for v, _ in it["Colour"].options:
                it["Colour"].change(v)
                self.assertEqual(it["Colour"].get(), v, kw)

    def test_use_for_all_keeps_following(self):
        self.app.theme.console_systems = {"n64": {"colour": "#7a3fa6", "finish": "clear"}}
        _, it = self.page(game=self.app.game)
        it["Colour"].change("console")
        next(i for k, i in it.items() if k.startswith("Use for all")).action().items[-1].action()     # (it asks first: yes)
        self.assertEqual(self.app.theme.cart_systems["n64"], {"colour": "console"})
        self.assertEqual(shells.resolve(self.app.theme, self.app.game), ("#7a3fa6", "clear"))

    # -- following

    def pixels(self):
        return pygame.image.tobytes(self.app.renderer.art._base(self.app.game), "RGBA")

    def test_a_new_console_colour_changes_its_carts_at_once(self):
        a = self.app
        as_drawn = self.pixels()
        a.theme.cart_systems["n64"] = {"colour": "console"}
        a.renderer.art.clear()
        self.assertEqual(self.pixels(), as_drawn)
        it = cc.Setting(a, "n64")
        seen = {as_drawn}
        for name in ("Gold", "Clear purple"):
            it.pick(name)
            seen.add(self.pixels())
        it.set_finish("glossy")
        seen.add(self.pixels())
        self.assertEqual(len(seen), 4)
        it.reset()
        self.assertEqual(self.pixels(), as_drawn)

    def test_the_carts_are_left_alone_when_none_follows(self):
        a = self.app
        self.pixels()
        kept = dict(a.renderer.art.base)
        cc.Setting(a, "n64").pick("Gold")
        self.assertEqual(dict(a.renderer.art.base), kept)
        for broken in ({"x": "word"}, None, {"n64": {"colour": "console"}}):
            a.theme.cart_systems = broken
            self.assertEqual(own.in_use(a.theme), broken is not None and "n64" in broken)
        a.theme.cart_systems = {}


if __name__ == "__main__":
    unittest.main()
