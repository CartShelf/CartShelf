"""#27 step 3: the Console Editor (console_editor.py)."""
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

from cartshelf import bars, compact_look, console_editor as ce, menus, motion, pointer  # noqa: E402
from cartshelf import console_colours as cc  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared


def pixels(s):
    return pygame.image.tobytes(s, "RGB")


class Base(unittest.TestCase):
    SIZE = (720, 480)
    MOVES = ()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        for sid, ext in (("n64", "z64"), ("gba", "gba"), ("gamegear", "gg")):
            (base / "roms" / sid).mkdir(parents=True)
            (base / "roms" / sid / f"A.{ext}").write_bytes(b"x")
        self.clock = 1000.0
        for name, value in (("MOVES", {"lite": self.MOVES, "pc": self.MOVES, "android": ()}), ("now", lambda: self.clock)):
            p = mock.patch.object(motion, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.app = a = App(load_config(str(base / "roms"), str(base / "data"), dry_run=True, windowed=True, scale=1), headless=True)
        self.addCleanup(pygame.quit)
        a.cfg.motion = "full"
        if self.SIZE != (720, 480):
            a.canvas = pygame.Surface(self.SIZE)
            a.cfg.width, a.cfg.height = self.SIZE
            a.renderer = type(a.renderer)(a.cfg, a.theme)
        self.file = base / "data" / "theme.json"
        a.toast = None
        a.mode = "home"
        a.home_i = [s.id for s in a.shelves].index("n64")
        a.home_cam = float(a.home_i)

        def clean():
            bars.CHOSEN[0] = None
            for d in (bars._console_bars, bars._bases, bars._inks):
                d.clear()
            pointer._hits.clear()
            pointer._shown.clear()
        self.addCleanup(clean)

    def open(self):
        self.app.on_action("y")
        self.assertIsInstance(self.app.studio, ce.ConsoleEditor)
        return self.app.studio

    def frame(self):
        self.app.toast = None
        self.app.renderer.draw(self.app.canvas, self.app)
        return pixels(self.app.canvas)

    def saved(self):
        return json.loads(self.file.read_text(encoding="utf-8")).get("console_systems")

    def press(self, *acts):
        for a in acts:
            self.app.on_action(a)


class EditorTests(Base):
    def test_y_on_the_systems_page_and_back(self):
        for _ in range(12):
            before = self.frame()                                     # (the consoles' exact pictures come one by one)
        e = self.open()
        self.assertEqual((e.sid, e.title, [t[1] for t in e.tiles()]), ("n64", "Nintendo 64", ["Colour", "Finish", "Custom", "Systems page"]))
        self.assertNotEqual(self.frame(), before)
        self.press("b")
        self.assertIsNone(self.app.studio)
        self.assertEqual(self.app.mode, "home")
        for _ in range(12):
            after = self.frame()
        self.assertEqual(after, before)
        for a in ("y", "start"):
            self.open()
            self.press(a)
            self.assertIsNone(self.app.studio)

    def test_the_colours_first_show_then_are_kept(self):
        e = self.open()
        as_drawn = self.frame()
        self.press("a")
        self.assertEqual((e.page, e.grid), ("colour", 0))
        seen = {self.frame()}
        for _ in range(2):
            self.press("right")
            seen.add(self.frame())
        self.assertEqual(len(seen), 3)
        self.assertFalse(self.file.exists())                          # nothing is kept yet
        self.press("down")
        self.assertEqual((e.grid, e.picked), (6, 0))
        self.press("a")
        self.assertEqual(self.saved()["n64"], {"colour": cc.palette("n64")[5][1], "finish": cc.palette("n64")[5][2]})
        self.assertEqual((e.page, e.tiles()[e.sel][0]), ("list", "finish"))          # on to its finish (owner, 2026-11-24)
        self.assertNotEqual(self.frame(), as_drawn)
        e.sel = 0
        self.press("a")
        self.assertEqual(e.grid, 6)                                   # opens on the chosen one

    def test_back_forgets_what_only_showed(self):
        e = self.open()
        e.change(lambda: e.it.pick("Gold"))
        gold = self.frame()
        kept = self.saved()
        self.press("a", "right")
        self.assertNotEqual(self.frame(), gold)
        self.press("b")
        self.assertEqual((e.page, e.sel, self.saved(), self.frame() == gold), ("list", 0, kept, True))

    def test_what_shows_is_what_a_keeps(self):
        e = self.open()
        for name in ("Gold", cc.DRAWN):
            e.change(lambda: e.it.pick(name) if name != cc.DRAWN else e.it.reset())
            for follow in (True, False):
                if name == "Gold":
                    e.change(lambda: e.it.set_follows(follow))
                for i, (what, _, _) in enumerate(e.colours()):
                    if what == cc.CUSTOM:
                        continue
                    before = {k: dict(v) for k, v in self.app.theme.console_systems.items()}
                    style = self.app.theme.bar_style
                    e.page, e.grid = "colour", i
                    r = self.app.renderer
                    looked = pixels(ce.stage(r, e, 300, 400))
                    self.assertEqual((self.app.theme.console_systems, self.app.theme.bar_style), (before, style))
                    e.it.pick(what)
                    self.assertEqual(pixels(ce.stage(r, e, 300, 400)), looked, (name, follow, what))
                    self.app.theme.console_systems, self.app.theme.bar_style = before, style
                    r.consoles.forget("n64")

    def test_nothing_of_it_stays_in_the_systems_page_s_pictures(self):
        e = self.open()
        self.frame()
        r = self.app.renderer
        base, store = pixels(r.consoles._base("n64")), dict(r.console_store.made) if "console_store" in r.__dict__ else {}
        e.page, e.grid = "colour", 4
        e.version += 1
        self.frame()
        self.assertEqual(pixels(r.consoles._base("n64")), base)
        self.assertEqual(dict(r.console_store.made) if "console_store" in r.__dict__ else {}, store)
        self.assertIs(bars.CHOSEN[0], self.app.theme)

    def test_the_sliders_start_from_what_is_kept(self):
        e = self.open()
        e.change(lambda: e.it.pick("Gold"))
        gold = list(e.it.hsv)
        self.press("a")
        while e.colours()[e.grid][0] != cc.CUSTOM:
            self.press("right")
        self.press("a")
        self.assertEqual((e.page, e.it.hsv, e.it.name), ("custom", gold, "Gold"))
        self.press("b")
        self.assertEqual((e.page, e.it.name), ("list", "Gold"))

    def test_x_is_as_drawn_again_at_once(self):
        e = self.open()
        as_drawn = self.frame()
        e.it.pick("Gold")
        e.version += 1
        self.assertNotEqual(self.frame(), as_drawn)
        self.press("x")
        self.assertEqual(self.app.toast[0], "As drawn again")
        self.assertEqual(self.saved(), {})
        self.assertEqual(self.frame(), as_drawn)

    def test_finish_and_the_systems_page(self):
        e = self.open()
        self.press("right", "a")
        self.assertEqual((e.it.finish, e.tiles()[1][3]), (cc.GLOSSY, "Glossy"))
        self.press("a")
        self.assertEqual((e.it.finish, e.tiles()[1][3]), (cc.CLEAR, "Clear"))
        self.press("a")
        self.assertEqual(e.it.finish, cc.SOLID)
        self.press("down", "a")
        self.assertEqual((e.tiles()[3][3], self.saved()["n64"]["page"]), ("As drawn", False))
        self.press("a")
        self.assertEqual(e.tiles()[3][3], "Follows")

    def test_the_sliders(self):
        e = self.open()
        self.press("down", "a")
        self.assertEqual(e.page, "custom")
        before = e.it.hsv
        self.press("down", "right", "right")
        self.assertEqual(e.it.hsv[1], (before[1] // 5 + 2) * 5 if before[1] % 5 == 0 else e.it.hsv[1])
        self.assertGreater(e.it.hsv[1], before[1])
        self.assertEqual(e.it.name, cc.CUSTOM)
        for _ in range(60):
            self.press("right")
        self.assertEqual(e.it.hsv[1], 100)
        for _ in range(60):
            self.press("left")
        self.assertEqual(e.it.hsv[1], 0)
        self.frame()
        self.press("b")
        self.assertEqual(e.page, "list")

    def test_custom_in_the_grid_opens_the_sliders(self):
        e = self.open()
        self.press("a")
        e.grid = len(e.colours()) - 1
        self.press("a")
        self.assertEqual(e.page, "custom")

    def test_from_the_menu_on_a_shelf(self):
        self.app.mode = "home"
        self.app.enter_shelf(self.app.home_i)
        two = menus.system_colours(self.app, "n64")
        self.app.menu = two.load()
        self.app.menu.sel = 2
        self.press("a")
        self.assertIsNone(self.app.menu)
        self.assertEqual(self.app.studio.sid, "n64")
        self.frame()
        self.press("b")
        self.assertEqual((self.app.studio, self.app.mode), (None, "shelf"))

    def test_no_console_no_editor(self):
        for sid in ("all", "add"):
            ids = [s.id for s in self.app.shelves]
            if sid in ids:
                self.app.home_i = ids.index(sid)
                self.press("y")
                self.assertIsNone(self.app.studio)
                self.assertEqual(self.app.toast[0], "No console colours here")

    def test_a_console_without_a_bar_of_its_own(self):
        self.app.home_i = [s.id for s in self.app.shelves].index("gamegear")
        e = self.open()
        self.assertEqual([t[0] for t in e.tiles()], ["colour", "finish", "custom"])
        self.frame()
        self.press("left", "left", "left", "down", "up", "a")
        self.frame()

    def test_a_locked_kiosk(self):
        with mock.patch.object(type(self.app.kiosk), "allows", lambda self, what: what != "cart_studio"):
            self.press("y")
        self.assertIsNone(self.app.studio)

    def test_every_console_fits(self):
        from cartshelf.console_shapes import SHAPES
        for sid in SHAPES:
            self.app.open_console_editor(sid)
            e = self.app.studio
            for page in ("list", "colour", "custom"):
                e.page = page
                self.frame()
            b = ce.Box(self.app.renderer, self.app)
            s = ce.stage(self.app.renderer, e, *b.stage.size)
            box = s.get_bounding_rect(min_alpha=40)
            self.assertTrue(s.get_rect().contains(box), sid)
            self.assertGreater(box.w, 30)
            self.app.close_studio()


class WideTests(EditorTests):
    SIZE = (852, 480)


class UprightTests(EditorTests):
    SIZE = (480, 900)


    def test_the_bar_is_at_the_panel_s_top_over_the_whole_width(self):
        e = self.open()
        self.frame()
        h = ce.bar_height("n64")
        b = ce.Box(self.app.renderer, self.app, h)
        self.assertEqual((b.bar.x, b.bar.w, b.bar.bottom), (0, self.app.canvas.get_width(), b.panel.y))
        got = self.app.canvas.subsurface(b.bar).copy()
        want = got.copy()
        ce.draw_bar(want, e, want.get_rect(), max(want.get_width(), ce.bar_least()))
        self.assertEqual(pygame.image.tobytes(got, "RGB"), pygame.image.tobytes(want, "RGB"))
        plain = ce.Box(self.app.renderer, self.app)
        self.assertEqual((plain.panel, plain.foot, plain.area), (b.panel, b.foot, b.area))       # nothing else moved


class CoverTests(EditorTests):
    SIZE = (480, 520)


class HintTests(Base):

    def test_the_hint_on_the_systems_page(self):
        from cartshelf import ui
        a = self.app
        a.cfg.show_hints = True

        def row():
            with mock.patch.object(type(a.renderer), "_hints", autospec=True) as f:
                self.frame()
            return [call.args[2] for call in f.call_args_list if call.args[2] in (ui.HOME_HINTS, ui.HOME_COLOUR_HINTS)]
        self.assertEqual(row(), [ui.HOME_COLOUR_HINTS])
        self.assertIn(("Y", "Colours"), ui.HOME_COLOUR_HINTS)
        with mock.patch.object(type(a.kiosk), "allows", lambda self, what: what != "cart_studio"):
            self.assertEqual(row(), [ui.HOME_HINTS])
        with mock.patch.object(ce, "offered", lambda sid: False):
            self.assertEqual(row(), [ui.HOME_HINTS])
        a.cfg.show_hints = False
        self.assertEqual(row(), [])

    def test_the_row_fits_between_the_clock_and_the_battery(self):
        from cartshelf import ui
        r = self.app.renderer
        with mock.patch.object(ui.Renderer, "battery", lambda self: 100):
            boxes = r._hints(pygame.Surface((r.w, r.h)), ui.HOME_COLOUR_HINTS)
            left, right = r._status_edges()
        self.assertGreater(boxes[0][0].left, left)
        self.assertLess(boxes[-1][0].right, right)


class WideHintTests(HintTests):
    SIZE = (852, 480)


class FingerTests(Base):
    """Taps: what is hit, and that everything has room (upright: 1 canvas pixel = w / 393 dp without Android)."""
    SIZES = ((480, 900), (480, 1040), (480, 520), (480, 480), (720, 480), (852, 480))

    def test_taps(self):
        with mock.patch.object(pointer, "ACTIVE", [True]):
            e = self.open()
            pointer._hits.clear()
            self.frame()
            tiles = [a for _, k, a in pointer._hits if k == "press"]
            self.assertEqual(len(tiles), 4)
            tiles[1]()
            self.assertEqual((e.sel, e.it.finish), (1, cc.GLOSSY))
            tiles[0]()
            self.assertEqual(e.page, "colour")
            pointer._hits.clear()
            self.frame()
            dots = [a for _, k, a in pointer._hits if k == "press"]
            self.assertEqual(len(dots), len(e.colours()))
            dots[3]()
            self.assertEqual((e.grid, e.it.name), (3, cc.palette("n64")[2][0]))
            dots[3]()                                                  # the chosen one again: done
            self.assertEqual(e.page, "list")
            e.open("colour")
            dots[-1]()
            self.assertEqual((e.page, e.it.name), ("custom", cc.CUSTOM))
            pointer._hits.clear()
            self.frame()
            bars_ = [(r, a) for r, k, a in pointer._hits if k == "slider"]
            self.assertEqual(len(bars_), 3)
            for (r, set_), hi, want in zip(bars_, (355, 100, 100), (180, 50, 100)):
                p = pointer.Pointer()
                p._slider(self.app, (r, "slider", set_), (r.x + r.w * want / hi, r.centery))
            self.assertEqual(e.it.hsv, [180, 50, 100])

    def test_nothing_lies_on_anything_else(self):
        for size in self.SIZES:
            for ts in ((1.0, 1.3, 2.0) if size[0] * 2 < size[1] * 3 else (1.0,)):
                self.app.canvas = pygame.Surface(size)
                self.app.cfg.width, self.app.cfg.height = size
                self.app.renderer = type(self.app.renderer)(self.app.cfg, self.app.theme)
                real = compact_look.metrics
                with mock.patch.object(pointer, "ACTIVE", [True]), \
                        mock.patch.object(compact_look, "metrics", lambda app, w: (*real(app, w)[:2], ts)):
                    self.app.studio = None
                    self.app.open_console_editor("gba")
                    e = self.app.studio
                    for page in ("list", "colour", "custom"):
                        e.page = page
                        pointer._hits.clear()
                        self.frame()
                        rects = [pygame.Rect(r) for r, k, a in pointer._hits if k in ("press", "action", "hint")]
                        box = self.app.canvas.get_rect()
                        for i, r in enumerate(rects):
                            self.assertTrue(box.contains(r), (size, ts, page, r))
                            self.assertGreater(min(r.w, r.h), 0)
                            for q in rects[:i]:
                                self.assertFalse(r.inflate(-2, -2).colliderect(q.inflate(-2, -2)), (size, ts, page, r, q))
                    pointer._hits.clear()


class SidewaysTests(Base):
    """A phone held sideways (Android's report, 2026-11-23): under a finger the dp layout, inside the safe area; a pad has the hints."""
    SIZE = (1640, 720)

    def finger(self, d=2.0, ins=(64, 0, 64, 40), ts=1.0):
        a = self.app
        a.build = "android"
        for p in (mock.patch.object(compact_look, "metrics", lambda app, w: (d, ins, ts)), mock.patch.object(pointer, "ACTIVE", [True])):
            p.start()
            self.addCleanup(p.stop)
        a.pointer, a.input.remote, a.input.last_device = pointer.Pointer(), True, "touch"
        self.safe = pygame.Rect(ins[0], ins[1], self.SIZE[0] - ins[0] - ins[2], self.SIZE[1] - ins[1] - ins[3])

    def hits(self):
        pointer._hits.clear()
        self.frame()
        return [(pygame.Rect(r), k, a) for r, k, a in pointer._hits]

    def test_every_place_is_for_a_finger(self):
        for d, ins, ts in ((2.0, (64, 0, 64, 40), 1.0), (2.0, (0, 0, 0, 0), 1.3), (2.0, (64, 0, 64, 40), 1.3), (2.0, (64, 0, 64, 40), 2.0)):
            self.finger(d, ins, ts)
            for sid in ("gba", "n64", "gamegear"):
                self.app.open_console_editor(sid)
                e = self.app.studio
                for page in ("list", "colour", "custom"):
                    e.page = page
                    got = self.hits()
                    places = [r for r, k, a in got if k in ("press", "action")]
                    self.assertFalse([1 for _, k, _ in got if k == "hint"])
                    self.assertIn("b", [a for _, k, a in got if k == "action"])
                    self.assertEqual("x" in [a for _, k, a in got if k == "action"], page == "list")
                    for i, r in enumerate(places):
                        where = (d, ins, ts, sid, page, tuple(r))
                        self.assertTrue(self.safe.inflate(2, 2).contains(r), where)
                        self.assertGreaterEqual(min(r.w, r.h), 48 * d - 2, where)
                        for q in places[:i]:
                            self.assertFalse(r.inflate(-2, -2).colliderect(q.inflate(-2, -2)), where + (tuple(q),))
                self.app.close_studio()

    def test_the_bar_is_over_the_whole_screen_and_free(self):
        """Owner, 2026-11-24."""
        for d, ins, ts in ((2.0, (64, 0, 64, 40), 1.0), (2.0, (64, 0, 64, 40), 2.0), (2.0, (0, 0, 0, 0), 1.3)):
            self.finger(d, ins, ts)
            for sid in ("n64", "psx", "gba"):
                self.app.open_console_editor(sid)
                e = self.app.studio
                b = ce.Box(self.app.renderer, self.app, ce.bar_height(sid))
                w, h = self.app.canvas.get_size()
                self.assertEqual(b.bar, pygame.Rect(0, h - ce.bar_height(sid), w, ce.bar_height(sid)))
                for page in ("list", "colour", "custom"):
                    e.page = page
                    for r, k, a in self.hits():
                        self.assertFalse(r.colliderect(b.bar), (sid, page, k, r, b.bar))
                got = self.app.canvas.subsurface(b.bar).copy()
                want = got.copy()
                ce.draw_bar(want, e, want.get_rect(), w)
                self.assertEqual(pygame.image.tobytes(got, "RGB"), pygame.image.tobytes(want, "RGB"), sid)
                e.page = "list"
                e.change(lambda: e.it.pick(cc.palette(sid)[1][0]))
                self.hits()
                self.assertNotEqual(pygame.image.tobytes(self.app.canvas.subsurface(b.bar), "RGB"), pygame.image.tobytes(got, "RGB"), sid)
                e.it.reset()
                self.app.close_studio()

    def test_no_bar_no_room_taken(self):
        self.finger()
        self.assertEqual(ce.bar_height("gamegear"), 0)
        self.app.open_console_editor("gamegear")
        self.hits()
        b = ce.Box(self.app.renderer, self.app, 0)
        self.assertIsNone(b.bar)
        self.assertEqual(b.panel.bottom, self.app.canvas.get_height())

    def test_up_and_down_go_by_its_own_columns(self):
        self.finger(ins=(64, 100, 64, 100), ts=2.0)
        self.app.open_console_editor("gba")
        e = self.app.studio
        e.open("colour")
        self.frame()
        self.assertGreater(e.cols, ce.COLS)
        e.grid = 0
        self.press("down")
        self.assertEqual(e.grid, e.cols)

    def test_a_pad_has_the_strip(self):
        self.finger()
        self.app.input.last_device = "pad"
        self.app.open_console_editor("n64")
        b = ce.Box(self.app.renderer, self.app, ce.bar_height("n64"))
        self.assertIsNone(b.bar)
        with mock.patch.object(ce, "_stage", wraps=ce._stage) as got:
            self.frame()
        self.assertEqual(got.call_args.args[-1], ce.STRIP)

    def test_a_pad_has_the_hints(self):
        self.finger()
        self.app.input.last_device = "pad"
        self.app.open_console_editor("n64")
        self.hits()
        self.assertFalse(ce.Box(self.app.renderer, self.app).upright)
        self.assertEqual(self.app.studio.cols, ce.COLS)

    def test_other_builds_never(self):
        self.finger()
        self.app.build = "pc"
        self.assertFalse(ce.Box(self.app.renderer, self.app).upright)


class ClickTests(Base):
    def test_a_click_keeps_wherever_the_ring_is(self):
        e = self.open()
        self.press("a", "right")
        ce._tapped(e, 1)
        self.assertEqual((e.page, e.picked, e.shown()), ("colour", 1, None))
        self.press("right")
        ce._tapped(e, 1)
        self.assertEqual((e.page, e.grid), ("colour", 1))
        ce._tapped(e, 1)                                              # done, as a finger's tap
        self.assertEqual((e.page, e.sel, e.picked), ("list", 0, 1))

    def test_a_click_on_the_kept_custom_opens_its_sliders(self):
        e = self.open()
        e.change(lambda: e.it.set_hsv(0, 200))
        kept = self.saved()
        e.sel = 0
        self.press("a", "left", "left")
        ce._tapped(e, len(e.colours()) - 1)
        self.assertEqual((e.page, self.saved()), ("custom", kept))


class UprightPadTests(Base):
    SIZE = (480, 1040)

    def test_the_foot_says_back_while_it_only_shows(self):
        e = self.open()
        self.press("a")
        seen = []
        real = ce._fit
        with mock.patch.object(ce, "_fit", lambda words, *a: seen.append(words) or real(words, *a)):
            for act, want in (("right", "Back"), ("left", "Done")):
                self.press(act)
                seen.clear()
                self.frame()
                self.assertEqual([w for w in seen if w in ("Back", "Done")], [want])


class FingerAfterPadTests(Base):
    def test_a_finger_s_screen_never_only_shows(self):
        e = self.open()
        self.press("a", "right")
        self.assertIsNotNone(e.shown())
        with mock.patch.object(ce, "by_finger", lambda app: True):
            self.frame()
            self.assertEqual((e.grid, e.shown()), (e.picked, None))
            self.press("a")                                           # the chosen one tapped again: done, as before
        self.assertEqual((e.page, e.sel), ("list", 0))


class PaintTests(Base):
    MOVES = ("paint",)

    def test_the_new_paint_rises(self):
        e = self.open()
        self.frame()
        self.press("a", "right", "right")
        self.assertIsNotNone(e.paint)
        self.assertTrue(self.app.animating)
        seen = []
        for _ in range(5):
            seen.append(self.frame())
            self.clock += 0.06
        self.assertGreaterEqual(len(set(seen)), 4)                    # (the first is the old one; the second reaches the words only)
        self.clock += 0.1
        last = self.frame()
        self.assertIsNone(e.paint)
        self.assertEqual(last, self.frame())

    def test_a_slider_has_none(self):
        e = self.open()
        self.frame()
        self.press("down", "a", "right")
        self.assertIsNone(e.paint)

    def test_again_while_it_rises(self):
        e = self.open()
        self.frame()
        self.press("a", "right")
        self.clock += 0.1
        self.frame()
        self.press("right")
        for _ in range(8):
            self.frame()
            self.clock += 0.06
        self.assertIsNone(e.paint)


if __name__ == "__main__":
    unittest.main()
