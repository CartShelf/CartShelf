"""Small motions (motion.py; owner's animation batch 1, 2026-11-23): the Full / Calm / Off setting, #4 #7 #3."""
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

from cartshelf import menu_look, menus, motion, studio  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config, save_setting  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared

ALL = ("toast", "dots", "values")
LATER = ("glide", "wave", "paint", "page", "logo", "sort", "seal", "time", "star", "tab", "desk", "lamp", "wake", "bin", "door")


def pixels(s):
    return pygame.image.tobytes(s, "RGBA")


class Base(unittest.TestCase):
    MOVES = {"lite": ALL, "pc": ALL, "android": ALL}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for sid in ("gba", "nes", "snes", "nds"):
            d = self.base / "roms" / sid
            d.mkdir(parents=True)
            (d / f"Cart.{'sfc' if sid == 'snes' else sid}").write_bytes(b"x")
        p = mock.patch.object(motion, "MOVES", self.MOVES)
        p.start()
        self.addCleanup(p.stop)
        self.clock = 1000.0
        p = mock.patch.object(motion, "now", lambda: self.clock)
        p.start()
        self.addCleanup(p.stop)
        self.app = App(self.config(), headless=True)
        self.addCleanup(pygame.quit)
        self.app.cfg.motion = "full"

    def config(self):
        return load_config(str(self.base / "roms"), str(self.base / "data"), dry_run=True, windowed=True, scale=1)

    def saved(self):
        return json.loads((self.base / "data" / "config.json").read_text())


class SettingTests(Base):
    def test_each_build_starts_on_its_own(self):
        for build, want in (("lite", "calm"), ("pc", "full"), ("android", "full")):
            with mock.patch.object(motion, "build", return_value=build):
                for bad in ("", "x", None, 3):
                    self.assertEqual(motion.level(SimpleNamespace(animations=True, motion=bad)), want)
                self.assertEqual(motion.level(SimpleNamespace(animations=False, motion="full")), "off")

    def test_the_real_profiles(self):
        from cartshelf.profiles import PROFILES
        self.assertEqual({motion.build(SimpleNamespace(profile=n)) for n in PROFILES}, {"lite", "pc", "android"})

    def test_old_configs_and_back(self):
        (self.base / "data").mkdir(exist_ok=True)
        for old, want in ((True, "calm"), (False, "off")):
            (self.base / "data" / "config.json").write_text(json.dumps({"animations": old}))
            self.assertEqual(motion.level(self.config()), want)
        cfg = self.app.cfg
        item = menus._animations_item(cfg)
        item.load()
        for v, flag in (("calm", True), ("off", False), ("full", True), ("off", False)):
            item.change(v)
            self.assertEqual(motion.level(cfg), v)
            self.assertIs(self.saved()["animations"], flag)      # what an older CartShelf reads
            self.assertEqual(item.help, motion.HELP[v])
            self.assertEqual(motion.level(self.config()), v)
        self.assertEqual(self.saved()["motion"], "full")         # Off remembers nothing wrong
        save_setting(cfg, "animations", True)                    # switched on again by an older one
        self.assertEqual(motion.level(cfg), "full")

    def test_a_build_without_motions_keeps_on_and_off(self):
        with mock.patch.object(motion, "MOVES", {"lite": ()}):
            item = menus._animations_item(self.app.cfg)
            self.assertEqual(item.kind, "toggle")
            item.load()
            item.cycle(1)
            self.assertFalse(self.app.cfg.animations)
            self.assertNotIn("motion", self.saved())
            for what in ALL:
                self.assertEqual(motion.on(self.app.cfg, what), "")
        self.assertIn("Animations", [i.label for i in menus.advanced(self.app).items])

    def test_one_motion_can_be_off_on_one_build(self):
        with mock.patch.object(motion, "MOVES", {"lite": ("toast",)}):
            self.assertEqual(motion.on(self.app.cfg, "toast"), "full")
            self.assertEqual(motion.on(self.app.cfg, "dots"), "")


class OffTests(Base):
    MOVES = motion.MOVES

    def test_which_builds_show_it(self):
        self.assertEqual(motion.MOVES["lite"], ("toast", "glide", "values", "dots", "wave", "sort", "seal", "time", "star", "tab", "wake", "door"))      # the SP: after a bench the owner OKs
        for build, more in (("pc", ("bottom",)), ("android", ())):                       # only what the owner has seen run
            self.assertEqual(motion.MOVES[build], ("toast", "dots", "values", "glide", "page", "paint", "wave", "logo", "empty", "sort", "seal", "time", "star", "tab", "desk", "lamp", "wake", "bin", "door", *more))

    def test_old_settings_on_the_pc_and_the_phone(self):
        for build in ("pc", "android"):
            for old, want in ((True, "full"), (False, "off")):
                cfg = SimpleNamespace(animations=old, motion="", profile=build)
                self.assertEqual(motion.level(cfg), want)
                self.assertEqual(bool(motion.on(cfg, "toast")), old)
            self.assertTrue(motion.choice(cfg))


class ToastTests(Base):
    def card(self):
        c = pygame.Surface((720, 480))
        c.fill((90, 20, 20))
        with mock.patch("cartshelf.ui.time.monotonic", lambda: self.app.toast[1] - 2):
            self.app.renderer._toast(c, self.app)
        return c

    def extent(self, c):
        x0, y0 = self.app.renderer.TOAST_AT
        y = y0 + 4
        return next((x for x in range(719, 0, -1) if c.get_at((x, y))[:3] != (90, 20, 20)), 0) - x0

    def test_unrolls_and_ends_as_the_still_card(self):
        for words in ("Sort: Release year", "Added to Favorites"):
            for lv in ("full", "calm"):
                self.app.cfg.motion, self.app.toast = lv, None
                self.app.notify(words)
                at = []
                for t in (0, 0.04, 0.09, 0.15, 0.2):
                    self.clock += t - (at[-1][0] if at else 0)
                    at.append((t, self.extent(self.card())))
                widths = [w for _, w in at]
                self.assertEqual(widths, sorted(widths))
                self.assertLess(widths[0], 30)
                self.assertLess(widths[1], widths[-1])
                done = self.card()
                self.app.toast_in = None
                self.assertEqual(pixels(done), pixels(self.card()))

    def test_round_at_its_end_all_the_way(self):
        self.app.notify("Sort: Release year")
        self.card()
        self.clock += 0.06
        c = self.card()
        x0, y0 = self.app.renderer.TOAST_AT
        right = x0 + self.app.toast_in.width - 1
        self.assertEqual(c.get_at((right, y0))[:3], (90, 20, 20))            # the corner is cut
        self.assertNotEqual(c.get_at((right, y0 + 20))[:3], (90, 20, 20))

    def test_the_same_words_stay_and_new_ones_ease_from_the_old(self):
        app = self.app
        app.notify("Short")
        self.card()
        self.clock += 1
        self.card()
        m = app.toast_in
        app.notify("Short")
        self.assertIs(app.toast_in, m)
        app.notify("A much longer message than that")
        first = self.extent(self.card())
        self.assertAlmostEqual(app.toast_in.width, m.width, delta=1)
        self.clock += 0.05
        self.assertGreater(self.extent(self.card()), first)
        self.clock += 1
        self.card()
        app.notify("Hm")                                                     # and back to a short one
        self.card()
        self.clock += 0.04
        wide = self.card()
        self.assertGreater(self.extent(wide), app.renderer._toast_card("Hm").get_width())
        app.toast = None
        app.notify("Later")
        self.assertEqual(app.toast_in.was, 0)

    def test_a_whole_note_is_open_from_its_first_frame(self):
        """busy() and "Shuffling...": that frame stays up a while, and a note's first frame is only its coloured bar (2026-12-02 render:
        an empty pill). The next note grows from its width."""
        for lv in ("full", "calm"):
            self.app.cfg.motion, self.app.toast = lv, None
            self.app.notify("Shuffling...", 30, whole=True)
            first = self.card()
            m, self.app.toast_in = self.app.toast_in, None
            self.assertEqual(pixels(first), pixels(self.card()))
            self.app.toast_in = m
            self.app.notify("44 Ports games shuffled")
            self.assertEqual(self.app.toast_in.was, self.app.renderer._toast_card("Shuffling...").get_width())
        self.app.toast = None
        self.app.busy("Working...")
        self.assertFalse(self.app.toast_in.running(motion.now()))

    def test_off(self):
        self.app.cfg.animations = False
        self.app.notify("Sort: Release year")
        self.assertIsNone(self.app.toast_in)

    def test_the_message_goes_as_before(self):
        self.app.notify("Bye", 1)
        self.app.update(1 / 60, self.app.toast[1] + 0.01)
        self.assertIsNone(self.app.toast)


class DotsTests(Base):
    def setUp(self):
        super().setUp()
        self.app.cfg.shelf_name = "top"
        self.app.enter_shelf(0)
        self.n = len(self.app.shelves)

    def draw(self):
        c = pygame.Surface((720, 480))
        self.app.renderer._dots(c, self.app)
        return c

    def still(self):
        m, self.app.renderer.dots_move = self.app.renderer.dots_move, None
        c = self.draw()
        self.app.renderer.dots_move = m
        return c

    def test_stretches_then_is_the_still_picture(self):
        app, r = self.app, self.app.renderer
        app.switch_shelf(1)
        self.assertFalse(motion.dots_running(r.dots_move, app.t))            # its dots aren't drawn yet
        self.draw()
        self.assertTrue(app.animating)
        app.t += 0.08
        mid = self.draw()
        self.assertNotEqual(pixels(mid), pixels(self.still()))
        app.t += 0.09
        self.assertEqual(pixels(self.draw()), pixels(self.still()))
        self.assertIsNone(r.dots_move)

    def test_the_carts_stay_sharp_while_the_dots_move(self):
        from cartshelf import art
        app, r = self.app, self.app.renderer
        app.switch_shelf(1)
        for _ in range(400):                                             # the name has gone, all is at rest
            app.update(1 / 60, 0)
        c = pygame.Surface((720, 480))
        r.dots_move = motion.Dots(motion.DOTS, app.t, ids=tuple(x.id for x in app.shelves[:-1]), old=0, new=1)
        self.assertFalse(app.carts_moving)
        r.draw(c, app)
        r.draw(c, app)
        self.assertTrue(app.animating)                                   # at full speed ...
        self.assertFalse(art.DRAFT[0])                                   # ... but not coarser

    def test_front_goes_first_both_ways(self):
        for a, b in ((100, 116), (116, 100)):
            self.assertEqual(motion.ends(0, a, b, 9), (a - 9, a + 9))
            self.assertEqual(motion.ends(1, a, b, 9), (b - 9, b + 9))
            left, right = motion.ends(0.3, a, b, 9)
            self.assertGreater(right - left, 18)
            self.assertEqual((left, right)[0 if b > a else 1], a + (-9 if b > a else 9))   # the back still waits

    def test_round_the_ends_and_off_are_just_there(self):
        app = self.app
        ids = tuple(range(5))
        for a, b in ((0, 4), (4, 0)):
            self.assertIsNone(motion.dots(app.cfg, None, ids, a, b, 0))
        self.assertIsNotNone(motion.dots(app.cfg, None, (1, 2), 0, 1, 0))
        app.cfg.animations = False
        app.switch_shelf(1)
        self.assertIsNone(app.renderer.dots_move)

    def test_several_quickly_are_one_stretch(self):
        app = self.app
        app.switch_shelf(1)
        app.switch_shelf(1)
        m = app.renderer.dots_move
        self.assertEqual((m.old, m.new), (0, 2))
        app.switch_shelf(-1)
        app.switch_shelf(-1)
        self.assertIsNone(app.renderer.dots_move)

    def test_a_press_skips_and_a_new_visit_forgets(self):
        app = self.app
        app.switch_shelf(1)
        self.draw()
        app.t += 0.05
        app.on_action("x")
        self.assertIsNone(app.renderer.dots_move)
        app.menu = None
        app.switch_shelf(1)
        app.enter_shelf(0)
        self.assertIsNone(app.renderer.dots_move)

    def test_a_changed_library_drops_it(self):
        app = self.app
        app.switch_shelf(1)
        app.shelves = app.shelves[:-2]                                   # (the last is the "+" bay: no dot)
        self.assertEqual(pixels(self.draw()), pixels(self.still()))
        self.assertIsNone(app.renderer.dots_move)

    def test_never_keeps_the_screen_busy(self):
        app = self.app
        app.switch_shelf(1)                                                  # dots hidden: it only waits
        app.t += 60
        app.shelf_t, app.cam = 1.0, float(app.index)
        app.fx.prune(app.t)
        self.assertFalse(app._small_motion)


class RollTests(Base):
    def setUp(self):
        super().setUp()
        self.value = "a"
        self.items = [menus.Item("Size", "choice", options=[("a", "Normal"), ("b", "Largest of all"), ("c", "x")],
                                 get=lambda: self.value, set=lambda v: setattr(self, "value", v)),
                      menus.Item("Clock", "toggle", value=True), menus.Item("Sound", "slider", value=50)]
        self.menu = menus.Menu("Test", self.items).load()
        self.app.menu = self.menu

    def draw(self):
        c = pygame.Surface((720, 480))
        menu_look.draw(c, self.menu)
        return c

    def still(self):
        m, self.menu.roll = self.menu.roll, None
        c = self.draw()
        self.menu.roll = m
        return c

    def test_rolls_and_ends_as_the_still_row(self):
        for lv in ("full", "calm"):
            for a, way in (("right", 1), ("a", 1), ("left", -1)):
                self.app.cfg.motion, self.value, self.menu.sel = lv, "a", 0
                self.menu.load()
                before = pixels(self.draw())
                self.app.menu_action(a)
                self.assertEqual(self.value, "b" if way == 1 else "c")       # at once
                self.assertEqual(self.menu.roll.way, way)
                self.assertTrue(self.app.animating)
                if lv == "full":
                    self.assertEqual(pixels(self.draw()), before)            # from exactly the old picture
                else:
                    self.draw()
                self.clock += 0.04
                mid = pixels(self.draw())
                self.assertNotIn(mid, (before, pixels(self.still())))
                self.clock += 0.1
                self.assertEqual(pixels(self.draw()), pixels(self.still()))
                self.assertFalse(self.app._small_motion)

    def test_up_for_right_down_for_left(self):
        for way in (1, -1):
            m = motion.Roll(motion.VALUE, self.clock, item=self.items[0], old="Old", new="New", way=way)
            got = []
            real = pygame.Surface
            c = real((720, 480))
            m.part(self.clock)
            self.clock += 0.02
            menu_look._roll(c, m, 0, 600, 200)
            ink = [y for y in range(187, 213) if any(c.get_at((x, y))[:3] == menu_look.INK for x in range(500, 600))]
            got = sum(ink) / len(ink)
            (self.assertLess if way == 1 else self.assertGreater)(got, 200 + way * 2)

    def test_toggles_roll_sliders_dont(self):
        self.menu.sel = 1
        self.app.menu_action("a")
        self.assertEqual((self.menu.roll.old, self.menu.roll.new, self.menu.roll.was), ("On", "Off", True))
        self.menu.sel = 2
        self.app.menu_action("right")
        self.assertIsNone(self.menu.roll)

    def test_not_when_off_or_on_another_row(self):
        self.app.cfg.animations = False
        self.app.menu_action("right")
        self.assertIsNone(self.menu.roll)
        self.app.cfg.animations = True
        self.app.menu_action("right")
        self.menu.sel = 1
        self.assertEqual(pixels(self.draw()), pixels(self.still()))

    def test_a_page_that_rebuilds_its_rows_doesnt_roll(self):
        self.app.menu_action("right")
        self.menu.items = [menus.Item(i.label, i.kind, options=i.options, value=i.value) for i in self.items]
        self.assertEqual(pixels(self.draw()), pixels(self.still()))

    def test_presses_in_a_row_start_from_the_word_shown(self):
        self.app.menu_action("right")
        self.draw()
        self.clock += 0.03
        self.app.menu_action("right")
        self.assertEqual((self.menu.roll.old, self.menu.roll.new), ("Largest of all", "x"))

    def test_frames_dont_fill_the_row_cache(self):
        self.app.menu_action("right")
        self.draw()
        n = len(menu_look._cache)
        for _ in range(30):
            self.clock += 0.003
            self.draw()
        self.assertEqual(len(menu_look._cache), n)

    def test_unseen_it_ends(self):
        self.app.menu_action("right")
        self.assertTrue(self.app._small_motion)
        self.clock += 1.1
        self.assertFalse(self.app._small_motion)
        self.app.menu = None
        self.assertFalse(self.app._small_motion)


class GlideTests(Base):
    MOVES = {"lite": ALL + LATER, "pc": ALL + LATER, "android": ALL + LATER}

    def setUp(self):
        super().setUp()
        self.page(False, 5)

    def page(self, tiles, n):
        kinds = ("choice", "toggle", "slider", "submenu", "action")
        items = [menus.Item(f"Row {i}", kinds[i % 5], value=50 if i % 5 == 2 else True,
                            options=[(True, "Yes"), (False, "No")]) for i in range(n)]
        self.menu = menus.Menu("Test", items, tiles=tiles).load()
        self.app.menu = self.menu
        self.draw()

    def draw(self):
        c = pygame.Surface((720, 480))
        c.fill((8, 8, 12))
        menu_look.draw(c, self.menu)
        return c

    def still(self):
        m, self.menu.glide = self.menu.glide, None
        c = self.draw()
        self.menu.glide = m
        return c

    def test_glides_and_ends_as_the_still_page(self):
        for tiles, presses in ((False, ("down", "down", "up", "r", "l")), (True, ("right", "down", "left", "up"))):
            for lv in ("full", "calm"):
                self.app.cfg.motion = lv
                self.page(tiles, 8)
                for a in presses:
                    before = pixels(self.still())
                    was = self.menu.sel
                    self.app.menu_action(a)
                    self.assertNotEqual(self.menu.sel, was)              # at once
                    self.assertTrue(self.app._small_motion)
                    self.draw()
                    self.clock += 0.05
                    mid = pixels(self.draw())
                    self.assertNotIn(mid, (before, pixels(self.still())))
                    self.clock += 0.08
                    self.assertEqual(pixels(self.draw()), pixels(self.still()))
                    self.assertFalse(self.app._small_motion)

    def test_tiles_start_from_exactly_the_old_square(self):
        for lv in ("full", "calm"):
            self.app.cfg.motion = lv
            self.page(True, 8)
            before = self.still()
            self.app.menu_action("right")
            first = self.draw()
            r, r2 = menu_look.tile_rect(0, 0), menu_look.tile_rect(1, 0)
            self.assertEqual(pixels(first.subsurface(r)), pixels(before.subsurface(r)))
            self.assertEqual(pixels(first.subsurface(r2)), pixels(before.subsurface(r2)))
            self.clock += 0.05
            gap = pygame.Rect(r.right, r.y, r2.x - r.right, r.h)
            self.assertEqual(self.draw().get_at(gap.center)[:3] == menu_look.CREAM, lv == "full")    # it crosses the gap

    def test_the_ink_shows_only_inside_the_square(self):
        self.page(True, 8)
        self.app.menu_action("right")
        self.draw()
        self.clock += 0.02
        c = self.draw()
        inked = [x for x in range(720) for y in range(150, 180) if c.get_at((x, y))[:3] == menu_look.INK]
        (col, _), w = self.menu.glide.at, menu_look.TILE_W
        left = menu_look.tile_rect(0, 0).x + round(col * (w + menu_look.GAP_X))
        self.assertTrue(inked)
        self.assertGreaterEqual(min(inked), left)
        self.assertLess(max(inked), left + w)

    def test_a_rows_bar_leaves_from_the_old_row(self):
        for lv in ("full", "calm"):
            self.app.cfg.motion = lv
            self.page(False, 5)
            self.app.menu_action("down")
            c = self.draw()
            bar = [c.get_at((44, menu_look.ROW_TOP + k * menu_look.ROW_PITCH))[:3] for k in (0, 1)]
            self.assertEqual(bar, [tuple(menu_look.colour(0)), (8, 8, 12)])

    def test_held_it_chases_from_where_it_is(self):
        self.app.menu_action("down")
        self.draw()
        self.clock += 0.04
        self.draw()
        at = self.menu.glide.at
        self.assertTrue(0 < at[1] < 1)
        col = self.menu.glide.col
        self.app.menu_action("down")
        self.assertEqual(self.menu.glide.start_at, at)
        self.assertEqual(self.menu.glide.start_col, col)
        self.draw()
        self.assertEqual(self.menu.glide.at, at)
        self.clock += 1
        self.app.menu_action("down")
        self.assertEqual(self.menu.glide.start_at, (0, 2))

    def test_round_the_ends_scrolling_mouse_and_off_are_just_there(self):
        self.app.menu_action("up")
        self.assertEqual(self.menu.sel, 4)
        self.assertIsNone(self.menu.glide)
        self.app.menu_action("down")
        self.assertIsNone(self.menu.glide)
        self.page(False, 20)
        for _ in range(8):                                               # the eighth scrolls
            self.app.menu_action("down")
            self.clock += 0.01
            c = self.draw()
        self.assertEqual(self.menu.top, 1)
        self.assertEqual(pixels(c), pixels(self.still()))
        self.page(False, 5)
        self.app.menu_action("down")
        self.menu.sel = 3                                                # a mouse
        self.assertEqual(pixels(self.draw()), pixels(self.still()))
        self.app.menu_action("down")
        self.assertIsNotNone(self.menu.glide)
        self.app.menu_action("a")
        self.assertIsNone(self.menu.glide)
        self.app.cfg.animations = False
        self.app.menu_action("up")
        self.assertIsNone(self.menu.glide)

    def test_two_rows_glide_both_ways(self):
        self.page(False, 2)
        for a in ("down", "up"):
            self.app.menu_action(a)
            self.assertIsNotNone(self.menu.glide)

    def test_a_value_rolls_on_a_row_still_glided_to(self):
        for lv in ("full", "calm"):
            self.app.cfg.motion = lv
            self.page(False, 5)
            self.app.menu_action("down")
            self.draw()
            self.clock += 0.03
            self.app.menu_action("right")
            self.assertIsNotNone(self.menu.roll)
            self.draw()
            self.clock += 0.5
            self.assertEqual(pixels(self.draw()), pixels(self.still()))


class StepTests(Base):
    MOVES = GlideTests.MOVES

    def setUp(self):
        super().setUp()
        p = mock.patch.object(motion, "STEP_SLOW", 9)
        p.start()
        self.addCleanup(p.stop)
        self.app.menu = menus.main_menu(self.app).load()
        self.main = self.app.menu
        self.main.sel = next(i for i, it in enumerate(self.main.items) if it.label == "Look")

    def draw(self):
        c = pygame.Surface((720, 480))
        menu_look.draw(c, self.app.menu)
        return c

    def still(self):
        m, self.app.menu.step = self.app.menu.step, None
        c = self.draw()
        self.app.menu.step = m
        return c

    def test_open_from_the_right_back_from_the_left_then_still(self):
        for lv, secs in (("full", 0.16), ("calm", 0.12)):
            self.app.cfg.motion = lv
            for a, way in (("a", 1), ("b", -1)):
                self.app.menu_action(a)
                m = self.app.menu.step
                self.assertEqual((m.way, m.level, m.seconds), (way, lv, secs))
                self.assertTrue(self.app._small_motion)
                self.draw()
                self.clock += 0.06
                self.assertNotEqual(pixels(self.draw()), pixels(self.still()))
                self.clock += secs - 0.05
                self.assertEqual(pixels(self.draw()), pixels(self.still()))
                self.assertFalse(self.app._small_motion)
            self.assertIs(self.app.menu, self.main)

    def test_where_the_rows_are(self):
        m = motion.Step(motion.STEP, 0, way=1, start=0.0)
        for n in (1, 2, 8, 12):
            self.assertEqual([motion.step_at(m, k, n, 0) for k in range(n)], [(1, 0)] * n)
            self.assertEqual([motion.step_at(m, k, n, motion.STEP) for k in range(n)], [(0, 1)] * n)
            mid = [motion.step_at(m, k, n, 0.08)[1] for k in range(n)]
            self.assertEqual(mid, sorted(mid, reverse=True))
        self.assertLess(motion.step_at(m, 7, 8, 0.08)[1], motion.step_at(m, 0, 8, 0.08)[1])
        self.assertEqual(motion.step_at(m, 7, 8, 0.06)[1], 0)            # the last waits for the ones above
        m.level = "calm"
        self.assertEqual([motion.step_at(m, k, 8, 0.08) for k in (0, 7)], [(0, 0.5)] * 2)

    def test_the_pixels_come_from_that_side(self):
        s = pygame.Surface((10, 10))
        s.fill((255, 255, 255))
        for way in (1, -1):
            c = pygame.Surface((200, 20))
            m = motion.Step(motion.STEP, self.clock, way=way, start=self.clock - 0.04)
            menu_look._stepped(c, m, s, (100, 5), 0, 1)
            lit = [x for x in range(200) if c.get_at((x, 8))[0]]
            self.assertTrue(min(lit) > 100 if way == 1 else min(lit) < 100)

    def test_a_press_ends_it_and_works(self):
        self.app.menu_action("a")
        page = self.app.menu
        self.draw()
        self.clock += 0.02
        self.app.menu_action("down")
        self.assertIsNone(page.step)
        self.assertEqual(page.sel, 1)

    def test_not_for_closing_the_same_page_or_off(self):
        self.app.menu_action("b")
        self.assertIsNone(self.app.menu)
        again = menus.main_menu(self.app).load()
        self.assertIsNone(motion.step(self.app.cfg, self.main, again, 1, 0))
        self.app.open_menu()
        self.assertIsNone(self.app.menu.step)
        self.app.cfg.animations = False
        self.assertIsNone(motion.step(self.app.cfg, self.main, menus.Menu("Other", []), 1, 0))

    def test_too_slow_here_it_just_is_there(self):
        self.app.menu_action("a")
        with mock.patch.object(motion, "STEP_SLOW", -1):
            self.draw()
        self.assertIsNone(self.app.menu.step)


class LogoTests(Base):
    MOVES = GlideTests.MOVES

    def ready(self, build="pc"):
        from cartshelf import logo_shelf
        app = self.app
        app.splash()
        app._boot_step(1.0, "Ready")
        with mock.patch.object(motion, "build", return_value=build):
            app.opening = logo_shelf.start(app)
        app._splash_bg = None
        return app.opening

    def frame(self):
        self.app.render()
        return self.app.canvas.copy()

    def still(self):
        m, self.app.opening = self.app.opening, None
        c = self.frame()
        self.app.opening = m
        return c

    def test_from_the_start_up_picture_to_the_page(self):
        for build, lv, secs in (("pc", "full", 0.55), ("lite", "full", 0.55), ("pc", "calm", 0.2)):
            self.app.cfg.motion = lv
            m = self.ready(build)
            self.assertEqual((m.seconds, m.lite), (secs, build == "lite"))
            splash = m.splash.copy()
            first = self.frame()
            worst = max(abs(a - b) for a, b in zip(pygame.image.tobytes(first, "RGB"), pygame.image.tobytes(splash, "RGB")))
            near = sum(abs(a - b) > 40 for a, b in zip(pygame.image.tobytes(first, "RGB"), pygame.image.tobytes(splash, "RGB")))
            self.assertLess(near, 720 * 480 * 3 * 0.002, (build, lv, worst))         # starts as what was on screen
            self.assertTrue(self.app._small_motion)
            seen = {pixels(first)}
            for _ in range(5):
                self.clock += secs / 6
                seen.add(pixels(self.frame()))
            self.assertEqual(len(seen), 6)
            self.clock += secs / 5
            self.assertEqual(pixels(self.frame()), pixels(self.still()))
            self.assertIsNone(self.app.opening)
            self.assertFalse(self.app._small_motion)

    def test_the_shared_backdrop_stays_as_it_was(self):
        from cartshelf import scene
        back = scene.backdrop(720, 480, self.app.cfg.backdrop)
        before = pixels(back)
        self.ready()
        for _ in range(6):
            self.frame()
            self.clock += 0.1
        self.assertIs(scene.backdrop(720, 480, self.app.cfg.backdrop), back)
        self.assertEqual((pixels(back), back.get_alpha()), (before, None if back.get_alpha() is None else 255))

    def test_a_press_ends_it_and_works(self):
        self.ready()
        self.frame()
        self.app.mode, self.app.home_i = "home", 0
        self.app.on_action("right")
        self.assertIsNone(self.app.opening)
        self.assertEqual(self.app.home_i, 1)

    def test_not_then(self):
        from cartshelf import logo_shelf
        app = self.app
        self.assertIsNone(logo_shelf.start(app))                         # no start-up picture on screen
        self.ready()
        self.assertIsNotNone(app.opening)
        app.cfg.motion = "calm"
        self.assertIsNone(self.ready("lite"))                            # SP, Calm: a cut
        app.cfg.motion, app.cfg.animations = "full", False
        self.assertIsNone(self.ready())
        app.cfg.animations = True
        pygame.image.save(pygame.Surface((8, 8)), str(app.cfg.data_dir / "splash.png"))
        del app._splash_bar_y
        self.assertIsNone(self.ready())                                  # the owner's own picture

    def test_the_sps_page_opens_from_the_plank(self):
        from cartshelf import logo_shelf, scene
        self.ready("lite")
        self.frame()
        self.clock += 0.55 * 0.78
        c = self.frame()
        back, page, top = scene.backdrop(720, 480, self.app.cfg.backdrop), self.still(), logo_shelf.plank_y(self.app)
        strip = pygame.Rect(0, 0, 720, 20)
        self.assertEqual(pixels(c.subsurface(strip)), pixels(back.subsurface(strip)))             # not there yet
        strip = pygame.Rect(0, top + 24, 720, 8)
        self.assertEqual(pixels(c.subsurface(strip)), pixels(page.subsurface(strip)))             # wholly there

    def test_the_screen_changed_size(self):
        m = self.ready()
        m.splash = pygame.Surface((100, 100))
        self.assertEqual(pixels(self.frame()), pixels(self.still()))
        self.assertIsNone(self.app.opening)

    def test_cases_end_along_the_width_and_the_line_in_the_plank(self):
        from cartshelf import logo_shelf
        m = self.ready()
        self.assertEqual(len(m.cases), 9)
        self.frame()
        self.clock += 0.55 * logo_shelf.SPREAD
        c = self.frame()
        top = logo_shelf.plank_y(self.app)
        for k, col in ((0, (224, 98, 80)), (1, (240, 186, 80))):
            x = round(720 * (logo_shelf.EDGE + (1 - 2 * logo_shelf.EDGE) * k / 8))
            got = c.get_at((x, top - 40))[:3]
            self.assertTrue(all(abs(a - b) < 40 for a, b in zip(got, col)), (k, got))


class WaveTests(Base):
    MOVES = GlideTests.MOVES

    def test_one_after_another_and_back_down(self):
        self.assertEqual(motion.hop(0, 10, 0.0), 0)
        self.assertGreater(motion.hop(0, 10, 0.1), 0.99)
        self.assertEqual(motion.hop(9, 10, 0.25), 0)
        self.assertGreater(motion.hop(9, 10, 0.35), 0.99)
        for i in range(10):
            self.assertAlmostEqual(motion.hop(i, 10, motion.WAVE), 0, places=6)
            self.assertEqual(motion.hop(i, 10, -1), 0)
        self.assertGreater(motion.hop(0, 1, 0.1), 0.99)
        from cartshelf.app import ScanProgress
        self.assertLessEqual(motion.WAVE, ScanProgress.HOLD)             # no rescan gets slower

    def picture(self, p):
        c = pygame.Surface((720, 480))
        self.app.scanning = p
        self.app.renderer.draw(c, self.app)
        self.app.scanning = None
        return pixels(c)

    def test_only_full_and_only_after_a_good_scan(self):
        from cartshelf.app import ScanProgress
        p = ScanProgress()
        p.done = p.total = 4
        p.ids = ["gba", "nes", "snes", "nds"]
        p.finished, p.finished_at, p.result = True, self.clock - 5, {}
        still = self.picture(p)
        for lv, result, moves in (("full", {}, True), ("calm", {}, False), ("full", None, False)):
            self.app.cfg.motion = lv
            p.result, p.finished_at = result, self.clock - 0.15
            self.assertEqual(self.picture(p) != still, moves, (lv, result))
        self.app.cfg.motion, self.app.cfg.animations = "full", False
        p.result = {}
        self.assertEqual(self.picture(p), still)


class PaintTests(Base):
    MOVES = GlideTests.MOVES

    def setUp(self):
        super().setUp()
        self.app.enter_shelf(next(i for i, s in enumerate(self.app.shelves) if s.id == "gba"))
        self.app.t += 5                                                  # the carts have come in
        self.app.open_studio()
        self.st = self.app.studio
        self.st.page = "shell"
        self.st.grid = 8                                                 # Clear Black
        self.st._set(colour="#1c1c20")
        self.draw()

    def draw(self):
        c = pygame.Surface((720, 480))
        self.app.renderer.draw(c, self.app)
        return c

    def test_rises_and_ends_as_the_still_cart(self):
        for lv in ("full", "calm"):
            self.app.cfg.motion = lv
            self.app.renderer._studio_cart.clear()
            self.app.studio.action("right")
            self.assertEqual(studio.shells.resolve(self.st.theme, self.st.game)[0], studio.SHELL_COLOURS[self.st.grid][1])      # shown at once
            self.assertFalse(self.st.busy)                               # buttons go on working
            self.assertTrue(self.app._small_motion)
            first = self.draw()
            self.clock += 0.15
            mid = self.draw()
            m = self.st.paint
            W, H = m.new.get_size()
            self.assertEqual(m.shown.get_at((W // 2, H - 4)), m.new.get_at((W // 2, H - 4)))       # new below
            self.assertEqual(m.shown.get_at((W // 2, 12)), m.old.get_at((W // 2, 12)))             # old above
            self.clock += 0.2
            done = self.draw()
            self.assertNotIn(pixels(mid), (pixels(first), pixels(done)))
            self.assertIsNone(self.st.paint)
            self.assertFalse(self.app._small_motion)
            self.app.renderer._studio_cart.clear()
            self.assertEqual(pixels(done), pixels(self.draw()))

    def test_the_label_stays_untouched(self):
        self.app.studio.action("right")
        self.draw()
        self.clock += 0.15
        self.draw()
        m = self.st.paint
        r = studio.label_rect("gba", *m.new.get_size()).inflate(-16, -16)
        self.assertEqual(pixels(m.shown.subsurface(r)), pixels(m.old.subsurface(r)))

    def test_quick_presses_start_from_what_shows(self):
        self.app.studio.action("right")
        self.draw()
        self.clock += 0.15
        self.draw()
        shown = self.st.paint.shown
        self.app.studio.action("right")
        self.assertIs(self.st.paint.old, shown)
        self.draw()
        self.assertEqual(pixels(self.st.paint.shown), pixels(shown))

    def test_finish_too_off_and_nothing_to_see(self):
        self.st._cycle_finish(1)
        self.assertIsNotNone(self.st.paint)
        self.st.paint = None
        self.st._repaint(colour=self.st._own()["colour"])                # the same again
        self.draw()
        self.assertIsNone(self.st.paint)
        self.app.cfg.animations = False
        self.app.studio.action("right")
        self.assertIsNone(self.st.paint)


if __name__ == "__main__":
    unittest.main()
