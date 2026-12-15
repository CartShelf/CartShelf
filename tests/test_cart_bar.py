"""Cart Editor > Bottom bar (cart_bar.py): the console's colour from a game's own editor, with the real bar in view (owner's 1A, 2026-11-24)."""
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

from cartshelf import bars, cart_bar, console_colours as cc, menu_look as ml, pointer, scale, shapes, studio  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.scale import px as P  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402,F401

GAMES = (("n64", "z64", ("A", "B")), ("gba", "gba", ("C",)), ("psx", "chd", ("D",)), ("gamegear", "gg", ("E",)), ("ports", "sh", ("F",)))


class Base(unittest.TestCase):
    profile = "rg34xx-sp"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        self.addCleanup(scale.set_scale, scale.S, scale.ART)       # the PC profile sets its own
        roms = Path(tmp.name, "roms")
        for sid, ext, names in GAMES:
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / f"{n}.{ext}").write_bytes(b"x")
        self.data = Path(tmp.name, "data")
        self.app = App(load_config(str(roms), str(self.data), dry_run=True, windowed=True, profile=self.profile), headless=True)
        self.app.cfg.animations = False
        self.app.theme.bar_mode, self.app.theme.bar_style = "carts", "system"

    def open(self, sid, shape=None, page="bar"):
        app = self.app
        app.mode, app.menu, app.studio = "home", None, None
        app.enter_shelf([s.id for s in app.shelves].index(sid))
        app.fx.items.clear()
        if shape:
            app.theme.cart_games[app.game.key] = {"shape": shape}
            app.build_shelves()
        app.open_studio()
        app.studio_move = None
        st = app.studio
        if page:
            st.sel = st.options().index(page)
            app.on_action("a")
            self.assertEqual(st.page, page)
        return st

    def pick(self, st, name):
        st.bar().choose(next(i for i, c in enumerate(st.bar().colours()) if c[0] == name))

    def picture(self):
        self.app.render()
        return self.app.canvas.copy()

    def bar_of(self, s, sid):
        h = bars.bar_height(self.app.theme, sid)
        return pygame.image.tobytes(s.subsurface((0, s.get_height() - h, s.get_width(), h)), "RGB")


class Tile(Base):
    def test_every_console_game_has_it(self):
        for sid in ("n64", "gba", "psx", "gamegear"):
            self.assertEqual(self.open(sid, page=None).options()[-2:], ["bar", "reset"], sid)
        self.assertEqual(self.open("psx", page=None).options()[0], "printer")

    def test_none_while_the_bar_is_off(self):
        self.app.theme.bar_mode = "off"
        for sid in ("n64", "psx", "ports"):
            opts = self.open(sid, page=None).options()
            self.assertFalse({"bar", "bottom"} & set(opts), sid)
        self.app.theme.bar_mode = "all"
        self.assertIn("bar", self.open("n64", page=None).options())

    def test_none_where_the_bar_never_shows(self):
        """Cart shelves: a Deck on a shelf of Decks (Android found it); in a cart's shape it has one."""
        self.assertIn("bar", self.open("ports", page=None).options())          # the Deck has its bay since owner 2026-12-11
        self.assertIn("bar", self.open("ports", "n64", page=None).options())
        self.app.theme.cart_games.clear()
        self.app.build_shelves()
        self.app.theme.bar_mode = "all"
        self.assertIn("bar", self.open("ports", page=None).options())
        self.app.theme.bar_mode = "carts"
        with mock.patch.object(self.app.renderer, "bar_visible", return_value=True):       # a shelf that mixes shapes
            self.assertIn("bar", self.app.studio.options())

    def test_a_shape_changing_game_has_one_tile_for_both(self):
        opts = self.open("ports", "n64", page=None).options()
        self.assertEqual((opts.count("bar"), opts.count("bottom"), opts[-3:]), (1, 0, ["shape", "bar", "reset"]))
        with mock.patch.object(cc, "drawn_body", return_value=None):         # a bar that takes no colour: only whose it is
            self.assertEqual(self.app.studio.options()[-2], "bottom")
            self.assertNotIn("bar", self.open("n64", page=None).options())

    def test_a_program_s_plain_icon_has_none(self):
        st = self.open("ports", page=None)
        with mock.patch.object(shapes, "PLAIN", st.game.system.media):
            self.assertEqual(st.options(), ["shape", "reset"])
            self.assertEqual(st.bar_tile(), "")

    def test_not_in_a_locked_kiosk(self):
        with mock.patch.object(self.app.kiosk, "allows", side_effect=lambda f: f != "cart_studio"):
            self.app.mode = "home"
            self.app.enter_shelf([s.id for s in self.app.shelves].index("n64"))
            self.app.fx.items.clear()
            self.app.open_studio()
        self.assertIsNone(self.app.studio)

    def test_it_says_the_colour(self):
        st = self.open("n64")
        self.assertEqual(studio._sub(st, "bar"), "As drawn")
        self.pick(st, "Gold")
        self.assertEqual(studio._sub(st, "bar"), "Gold")


class Colour(Base):
    def test_it_is_the_console_s_own_setting(self):
        st = self.open("n64")
        self.pick(st, "Clear purple")
        self.assertEqual(cc.chosen(self.app.theme, "n64"), ((0x7a, 0x3f, 0xa6), "clear"))
        self.app.on_action("b")
        self.assertEqual(st.page, "list")
        again = self.open("n64")
        self.assertEqual(again.bar().colours()[again.bar().grid][0], "Clear purple")
        from cartshelf.theme import Theme
        self.assertEqual(Theme.load(self.data / "theme.json").console_systems["n64"]["colour"], "#7a3fa6")

    def test_the_real_bar_is_there_and_changes_at_once(self):
        st = self.open("n64")
        one = self.picture()
        self.pick(st, "Clear red")
        two = self.picture()
        self.assertNotEqual(self.bar_of(one, "n64"), self.bar_of(two, "n64"))
        want = self.app.canvas.copy()
        cart_bar.draw_bar(want, self.app.renderer, self.app, st, "n64")
        self.assertEqual(self.bar_of(two, "n64"), self.bar_of(want, "n64"))          # bars.py's own drawing
        self.app.on_action("b")
        self.assertNotEqual(self.bar_of(self.picture(), "n64"), self.bar_of(two, "n64"))      # not on the tiles' page

    def test_game_gear_shares_the_master_system_s(self):
        st = self.open("gamegear")
        self.assertEqual(st.bar().sid, "mastersystem")
        self.assertEqual(st.bar().scope("Master System"), "shared with Master System")
        self.pick(st, "Pink")
        self.assertEqual(set(self.app.theme.console_systems), {"mastersystem"})

    def test_a_port_in_a_cart_whose_bar_and_its_colour(self):
        st = self.open("ports", "n64")
        page = st.bar()
        self.assertEqual((page.sid, page.rows(), page.whose()), ("n64", ["which", "grid", "finish"], "Match shape (N64)"))
        self.assertEqual(page.scope("N64"), "for every N64 game")
        self.app.on_action("up")
        self.assertEqual(page.focus, "which")
        self.app.on_action("a")
        self.assertEqual(st.page, "bottom")
        ids = [sid for sid, _ in shapes.bottom_choices(st.pc)]
        for _ in range(ids.index("gba")):
            self.app.on_action("down")
        self.app.on_action("a")
        self.app.on_action("b")
        self.assertEqual((st.page, st.bar().sid, st.bar().whose()), ("bar", "gba", dict(shapes.bottom_choices(st.pc))["gba"]))
        self.assertEqual(st.bar().focus, "which")
        self.pick(st, "Orange")
        self.assertEqual(set(self.app.theme.console_systems), {"gba"})
        self.app.on_action("b")
        self.assertEqual(st.page, "list")

    def test_the_deck_s_bar_is_not_only_the_ports(self):
        self.app.theme.bar_mode = "all"
        st = self.open("ports")
        self.assertEqual(st.bar().sid, "ports")
        self.assertEqual(st.bar().scope(st.bar().title), "for every game with this bar")
        self.picture()

    def test_the_cart_is_drawn_again_only_when_it_follows_its_console(self):
        st = self.open("n64")
        was = st.version
        self.pick(st, "Gold")
        self.assertEqual(st.version, was)
        self.app.theme.cart_systems["n64"] = {"colour": "console"}
        self.pick(st, "Clear red")
        self.assertGreater(st.version, was)

    def test_one_colour_for_all_bars_is_said_and_ends_with_a_colour(self):
        self.app.theme.bar_style = "navy"
        st = self.open("n64")
        self.assertEqual(st.bar().note(), "Bar colour is Navy now. A colour here: all bars match their console.")
        self.picture()
        self.pick(st, cc.DRAWN)
        self.assertEqual(self.app.theme.bar_style, "navy")                           # nothing chosen
        self.pick(st, "Gold")
        self.assertEqual((self.app.theme.bar_style, st.bar().note()), ("system", ""))


class Buttons(Base):
    def test_the_grid_and_its_ends(self):
        st = self.open("n64")
        page = st.bar()
        n, cols = len(page.colours()), page.grid_cols
        self.assertEqual((n, cols, page.rows()), (10, 5, ["grid", "finish"]))
        self.app.on_action("up")
        self.app.on_action("left")
        self.assertEqual((page.focus, page.grid), ("grid", 0))                       # nothing above, nothing before
        self.app.on_action("right")
        self.app.on_action("down")
        self.assertEqual(page.grid, 6)
        self.app.on_action("down")
        self.assertEqual((page.focus, page.grid), ("grid", 6))                       # the finish comes after a colour
        self.app.on_action("a")
        self.assertEqual((page.focus, page.grid, page.picked), ("finish", 6, 6))
        self.app.on_action("up")
        self.assertEqual((page.focus, page.grid), ("grid", 6))
        self.app.on_action("a")
        self.app.on_action("a")
        self.assertEqual((st.page, page.picked), ("list", 6))

    def saved(self):
        import json
        p = self.data / "theme.json"
        return json.loads(p.read_text(encoding="utf-8")).get("console_systems") if p.is_file() else None

    def test_moving_only_shows(self):
        """The owner on a TV, 2026-11-24: the finish couldn't be reached without changing the colour."""
        st = self.open("n64")
        page = st.bar()
        self.pick(st, "Gold")
        gold, kept, disk = self.bar_of(self.picture(), "n64"), dict(self.app.theme.console_systems["n64"]), self.saved()
        seen = set()
        page.grid = 0
        for _ in range(len(page.colours()) - 2):
            self.assertEqual(self.app.theme.console_systems["n64"], kept)
            seen.add(self.bar_of(self.picture(), "n64"))
            self.app.on_action("right")
        page.back_to_picked()
        self.app.on_action("a")
        self.assertEqual((page.focus, page.it.name), ("finish", "Gold"))
        self.assertEqual(self.bar_of(self.picture(), "n64"), gold)                   # Gold again
        for finish, _ in cc.FINISHES[1:]:
            self.app.on_action("right")
            self.assertEqual(page.finish_shown(), finish)
            self.assertNotIn(self.bar_of(self.picture(), "n64"), seen)
            self.assertEqual(self.app.theme.console_systems["n64"], kept)
        self.app.on_action("a")
        self.assertEqual((st.page, page.it.colour, page.it.finish), ("list", kept["colour"], "clear"))
        self.assertNotEqual(self.saved(), disk)
        self.app.on_action("a")                                                      # opened again
        page = st.bar()
        clear = self.bar_of(self.picture(), "n64")
        self.assertEqual(page.it.name, cc.CUSTOM)                                    # (Gold in another plastic)
        self.app.on_action("a")                                                      # its sliders
        self.app.on_action("a")                                                      # its finish
        self.app.on_action("left")
        self.assertEqual((st.page, page.focus), ("bar", "finish"))
        self.assertNotEqual(self.bar_of(self.picture(), "n64"), clear)
        self.app.on_action("b")                                                      # a step back: not kept
        self.assertEqual((st.page, page.focus, page.it.finish), ("bar", "grid", "clear"))
        self.assertEqual(self.bar_of(self.picture(), "n64"), clear)
        self.app.on_action("b")
        self.assertEqual(st.page, "list")
        self.assertIs(bars.CHOSEN[0], self.app.theme)

    def test_every_step_shows_the_colour_it_would_keep(self):
        st = self.open("n64")
        page = st.bar()
        self.pick(st, "Gold")
        for i, (name, _, _) in enumerate(page.colours()):
            if name == cc.CUSTOM:
                continue
            page.grid = i
            shown = self.bar_of(self.picture(), "n64")
            before = dict(self.app.theme.console_systems)
            page.choose(i)
            self.assertEqual(self.bar_of(self.picture(), "n64"), shown, name)
            self.app.theme.console_systems = before
            page.back_to_picked()
            self.assertEqual(page.it.name, "Gold")

    def test_first_the_colour_then_its_finish(self):
        """The owner: "first select color and then select finish"."""
        st = self.open("n64")
        page = st.bar()
        self.app.on_action("right")
        self.assertEqual((cart_bar.hints(st), page.it.name), ([("B", "Back"), ("A", "Use it, then the finish")], cc.DRAWN))
        self.app.on_action("a")
        self.assertEqual((st.page, page.it.name, page.focus), ("bar", page.colours()[1][0], "finish"))
        self.assertEqual(cart_bar.hints(st), [("B", "Colours"), ("A", "Use it")])
        self.app.on_action("right")
        self.app.on_action("a")
        self.assertEqual((st.page, page.it.finish), ("list", cart_bar.FINISH[page.fin]))

    def test_a_preset_in_its_own_plastic_stays_so(self):
        st = self.open("n64")
        page = st.bar()
        page.grid = next(i for i, c in enumerate(page.colours()) if c[2] == cc.CLEAR)
        self.app.on_action("a")
        self.assertEqual((page.focus, cart_bar.FINISH[page.fin]), ("finish", "clear"))
        self.app.on_action("a")
        self.assertEqual((st.page, page.it.finish, page.it.name), ("list", "clear", page.colours()[page.grid][0]))

    def test_by_finger_as_before(self):
        """Taps keep at once; Done (b), the phone's Back and the chosen one tapped again close, also after a tap on a finish."""
        st = self.open("n64")
        with mock.patch("cartshelf.console_editor.by_finger", lambda app: True):
            from cartshelf import console_editor as ce
            page = st.bar()
            ce._tapped(page, 3)
            self.assertEqual((page.picked, page.shown()), (3, None))
            cart_bar._finish(page, "glossy")
            self.assertEqual((page.it.finish, page.shown()), ("glossy", None))
            self.app.on_action("b")
            self.assertEqual(st.page, "list")
            st.sel = st.options().index("bar")
            self.app.on_action("a")
            ce._tapped(st.bar(), 4)
            ce._tapped(st.bar(), 4)
            self.assertEqual((st.page, st.bar().picked), ("list", 4))
            self.app.on_action("a")
            ce._tapped(st.bar(), len(st.bar().colours()) - 1)
            self.assertEqual(st.page, "bar_custom")
            self.app.on_action("b")
            self.assertEqual((st.page, st.bar().focus), ("bar", "grid"))

    def test_a_click_keeps_wherever_the_ring_is(self):
        from cartshelf import console_editor as ce
        st = self.open("n64")
        page = st.bar()
        self.app.on_action("right")
        ce._tapped(page, 1)                              # where the ring is, only shown so far
        self.assertEqual((st.page, page.picked, page.focus), ("bar", 1, "grid"))
        self.app.on_action("right")
        ce._tapped(page, 1)                              # the kept one: back to it
        self.assertEqual((page.grid, page.picked, page.focus), (1, 1, "grid"))
        ce._tapped(page, 1)                              # again: done, as a finger's tap
        self.assertEqual((st.page, page.picked), ("list", 1))

    def test_a_click_on_the_kept_custom_opens_its_sliders(self):
        """PC's review: with the ring on another colour, that one was kept and the own colour lost."""
        from cartshelf import console_editor as ce
        st = self.open("n64")
        page = st.bar()
        page.it.set_hsv(0, 200)
        page.back_to_picked()
        kept = dict(self.app.theme.console_systems["n64"])
        for way in (["left"], ["left", "left"], []):
            for a in way:
                self.app.on_action(a)
            ce._tapped(page, len(page.colours()) - 1)
            self.assertEqual((st.page, self.app.theme.console_systems["n64"]), ("bar_custom", kept))
            self.app.on_action("b")

    def test_as_drawn_stays_as_drawn(self):
        st = self.open("n64")
        page = st.bar()
        self.pick(st, "Gold")
        page.grid = 0
        self.app.on_action("a")
        self.app.on_action("a")
        self.assertEqual((st.page, page.it.name), ("list", cc.DRAWN))

    def test_the_ring_is_where_you_are(self):
        st = self.open("n64")
        page = st.bar()
        self.pick(st, "Gold")
        with mock.patch.object(pygame.draw, "circle", wraps=pygame.draw.circle) as circle:
            def rings():
                circle.reset_mock()
                self.app.render()
                return sum(tuple(c.args[1]) == tuple(ml.CREAM) for c in circle.call_args_list)
            on = rings()
            self.app.on_action("a")
            self.assertEqual(rings(), on - 1)                                        # it is on the finish now
            page.focus = "grid"
            self.assertEqual(rings(), on)

    def test_back_keeps_nothing_that_only_showed(self):
        st = self.open("n64")
        before = self.app.theme.console_systems
        self.app.on_action("right")
        self.app.on_action("b")
        self.assertEqual((st.page, self.app.theme.console_systems), ("list", before))
        st.sel = st.options().index("bar")
        self.app.on_action("a")
        self.assertEqual(st.bar().grid, st.bar().picked)                             # opened again: on what is kept

    def test_x_keeps_what_shows_in_the_next_finish(self):
        st = self.open("n64")
        page = st.bar()
        page.grid = next(i for i, c in enumerate(page.colours()) if c[0] == "Gold")
        self.app.on_action("x")
        self.assertEqual((page.it.colour, page.it.finish), (next(c[1] for c in page.colours() if c[0] == "Gold"), "glossy"))
        self.assertEqual(page.grid, page.picked)

    def test_the_sliders_start_from_what_is_kept(self):
        st = self.open("n64")
        page = st.bar()
        self.pick(st, "Gold")
        kept, name = dict(self.app.theme.console_systems["n64"]), page.it.name
        while page.colours()[page.grid][0] != cc.CUSTOM:
            self.app.on_action("right")
        self.app.on_action("a")
        self.assertEqual((st.page, self.app.theme.console_systems["n64"]), ("bar_custom", kept))
        self.picture()
        self.app.on_action("b")                                                      # nothing moved: nothing changed
        self.assertEqual((page.it.name, page.grid, page.focus), (name, page.picked, "grid"))
        page.grid = len(page.colours()) - 1
        self.app.on_action("a")
        self.app.on_action("right")
        self.app.on_action("a")                                                      # on to its finish
        self.assertEqual((st.page, page.focus, page.it.name), ("bar", "finish", cc.CUSTOM))

    def test_one_colour_for_all_bars_stays_while_it_only_shows(self):
        st = self.open("n64")
        self.app.theme.bar_style = "navy"
        navy = self.bar_of(self.picture(), "n64")
        self.app.on_action("right")
        self.assertNotEqual(self.bar_of(self.picture(), "n64"), navy)
        self.assertEqual(self.app.theme.bar_style, "navy")
        self.app.on_action("left")
        self.assertEqual(self.bar_of(self.picture(), "n64"), navy)

    def test_whose_bar_is_reached_the_same_way(self):
        st = self.open("ports", "n64")
        page = st.bar()
        self.app.on_action("right")
        self.app.on_action("up")
        self.assertEqual((page.focus, page.grid, page.shown()), ("which", page.picked, None))

    def test_the_whole_page_by_remote(self):
        """Arrows, OK and Back only: every colour in every finish can be kept."""
        st = self.open("n64")
        page = st.bar()
        for i, (name, colour, _) in enumerate(page.colours()):
            if name in (cc.DRAWN, cc.CUSTOM):
                continue
            for finish, _ in cc.FINISHES:
                if st.page == "list":
                    self.app.on_action("a")
                for _ in range(40):
                    if st.bar().grid == i:
                        break
                    self.app.on_action("right" if st.bar().grid < i else "left")
                self.app.on_action("a")
                for _ in range(3):
                    if cart_bar.FINISH[st.bar().fin] != finish:
                        self.app.on_action("right" if cart_bar.FINISH.index(finish) > st.bar().fin else "left")
                self.app.on_action("a")
                self.assertEqual((st.page, st.bar().it.colour, st.bar().it.finish), ("list", colour, finish), name)

    def test_a_short_last_row_is_reached_from_any_column(self):
        st = self.open("psx")
        page = st.bar()
        n = len(page.colours())
        self.assertNotEqual(n % page.grid_cols, 0)
        for i in range(page.grid_cols):
            page.focus, page.grid = "grid", i
            self.app.on_action("down")
            if n > page.grid_cols:
                self.assertEqual((page.focus, page.grid), ("grid", min(n - 1, i + page.grid_cols)))

    def test_the_finish(self):
        st = self.open("n64")
        page = st.bar()
        self.pick(st, "Gold")
        self.app.on_action("x")
        self.assertEqual(cc.chosen(self.app.theme, "n64")[1], "glossy")
        self.assertEqual(page.colours()[page.grid][0], page.it.name if page.it.name != cc.CUSTOM else cc.CUSTOM)
        page.focus = "finish"
        self.app.on_action("right")
        self.assertEqual((page.it.finish, page.finish_shown()), ("glossy", "clear"))
        self.app.on_action("right")
        self.assertEqual(page.finish_shown(), "clear")                               # its end
        for _ in range(3):
            self.app.on_action("left")
        self.app.on_action("a")
        self.assertEqual(page.it.finish, "solid")
        self.assertEqual(page.it.name, "Gold")
        self.assertEqual(page.colours()[page.grid][0], "Gold")

    def test_the_sliders(self):
        st = self.open("n64")
        page = st.bar()
        page.grid = len(page.colours()) - 1
        self.assertEqual(cart_bar.hints(st)[1], ("A", "Sliders"))
        self.app.on_action("a")
        self.assertEqual(st.page, "bar_custom")
        was = list(page.it.hsv)
        self.app.on_action("down")
        self.app.on_action("down")
        self.app.on_action("right")
        self.assertEqual(page.it.hsv[2], min(100, (round(was[2] / 5) + 1) * 5) if was[2] % 5 == 0 else page.it.hsv[2])
        self.assertNotEqual(page.it.hsv, was)
        self.picture()
        self.app.on_action("b")
        self.assertEqual((st.page, page.colours()[page.grid][0]), ("bar", cc.CUSTOM))
        self.app.on_action("start")
        self.assertEqual(st.page, "bar")                                             # as on the other pages
        self.app.on_action("b")
        self.app.on_action("b")
        self.assertIsNone(self.app.studio)


class Drawn(Base):
    def test_every_bar_with_a_colour_fits(self):
        """Every console's page, each focus: what can be pressed lies in the panel, above the bar, and not on one another."""
        app = self.app
        pointer.enable(True)
        self.addCleanup(pointer.enable, False)
        st = self.open("ports", "n64")
        for sid in [s for s, _ in shapes.bottom_choices(True) if s]:
            for style in ("system", "navy"):
                st.set_bottom(sid)
                app.theme.bar_style = style
                for page in cart_bar.PAGES:
                    st.page = page
                    for focus in st.bar().rows():
                        st.bar().focus = focus
                        self.picture()
                    panel = pygame.Rect(P(studio.PANEL_X) + studio._off(app.canvas), 0, P(720 - studio.PANEL_X),
                                        app.canvas.get_height() - bars.bar_height(app.theme, sid))
                    got = [pygame.Rect(r) for r, k, _ in pointer._hits if k in ("press", "slider")]
                    self.assertTrue(got)
                    for i, r in enumerate(got):
                        self.assertTrue(panel.contains(r), (sid, style, page, r, panel))
                        for q in got[:i]:
                            self.assertFalse(r.colliderect(q), (sid, style, page, r, q))

    def test_a_click_on_a_chip_and_a_finish(self):
        pointer.enable(True)
        self.addCleanup(pointer.enable, False)
        st = self.open("n64")
        self.picture()
        press = [x for r, k, x in pointer._hits if k == "press"]
        self.assertEqual(len(press), 10 + 3)
        press[3]()
        self.assertEqual(st.bar().it.name, "Clear red")
        press[-2]()
        self.assertEqual((st.bar().it.finish, st.bar().focus), ("glossy", "finish"))
        press[9]()                                                                  # Custom: its sliders
        self.assertEqual(st.page, "bar_custom")


class DrawnPc(Drawn):
    profile = "pc"

    def open(self, sid, shape=None, page="bar"):
        if sid != "ports":
            return super().open(sid, shape, page)
        with mock.patch.object(shapes, "flexible", return_value=True):              # (this PC has no Ports)
            st = super().open("n64", None, page)
        p = mock.patch.object(shapes, "flexible", return_value=True)
        p.start()
        self.addCleanup(p.stop)
        return st


class ConsoleEditorAsEver(unittest.TestCase):
    def test_its_grid(self):
        from cartshelf import console_editor as ce
        self.assertEqual((ce.ConsoleEditor.grid_cols, ce.ConsoleEditor.chip), (4, 60))


if __name__ == "__main__":
    unittest.main()
