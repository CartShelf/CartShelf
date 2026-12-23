"""Scene "House wall" (owner, 2026-11-25): a real shelf on a painted wall, brackets fixed to the wall, the board slides with
the games, soft shadows from one light."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import room  # noqa: E402
from cartshelf import wall_scene as ws  # noqa: E402
from cartshelf.scale import px as P  # noqa: E402
from cartshelf.theme import SCENE_NAMES, Theme  # noqa: E402


def dark(c, x, y):
    return sum(c.get_at((int(x), int(y)))[:3])


class PictureTests(unittest.TestCase):
    """Sizes in these tests are the handheld's (1x): an earlier test in the same run may have left another scale set."""

    def setUp(self):
        from cartshelf import scale
        self._scale = (scale.S, scale.ART)
        scale.set_scale(1.0)
        ws.forget()

    def tearDown(self):
        from cartshelf import scale
        scale.set_scale(*self._scale)
        ws.forget()

    def test_every_paint_draws_the_same_twice_and_differs(self):
        seen = set()
        for key, _ in ws.PAINTS:
            a, b = ws.wall(240, 160, key), ws.wall(240, 160, key)
            self.assertEqual(pygame.image.tobytes(a, "RGB"), pygame.image.tobytes(b, "RGB"), key)
            seen.add(a.get_at((120, 60))[:3])
        self.assertEqual(len(seen), len(ws.PAINTS))
        self.assertEqual(ws.wall(240, 160, "no such").get_at((120, 60)), ws.wall(240, 160, "cream").get_at((120, 60)))

    def test_lower_wall_is_darker_and_brackets_are_on_it(self):
        w = ws.wall(720, 480, "cream")
        self.assertLess(dark(w, 360, P(ws.DADO) + P(40)), dark(w, 360, 200) * .6)
        for f in ws.BRACKETS:
            self.assertLess(dark(w, int(720 * f), P(ws.FRONT + 20)), 200)       # iron

    def test_board_covers_both_brackets_and_slides(self):
        back = ws.wall(720, 480, "cream")
        wood = (158, 108, 66)
        places = ws.Places(10, lambda i: 120)
        for cam in (0, 4.5, 9):
            c = back.copy()
            ws.draw_board(c, back, wood, places, 360, cam)
            left, right, _ = places.ends(720, 360, cam)
            for f in ws.BRACKETS:                                                 # the board always over both brackets
                self.assertLess(left, 720 * f - P(ws.COVER) + 1)
                self.assertGreater(right, 720 * f + P(ws.COVER) - 1)
            self.assertNotEqual(c.get_at((360, P(ws.EDGE) + P(10))), back.get_at((360, P(ws.EDGE) + P(10))))
        first, last = places.ends(720, 360, 0), places.ends(720, 360, 9)
        self.assertGreater(first[0], 0)                                           # the first game: its end in view
        self.assertLess(last[1], 720)                                             # the last: the other end
        self.assertAlmostEqual(first[2] - last[2], places.at[-1])                 # rigid: moved by the whole length

    def test_grain_repeats_without_a_seam(self):
        p = ws._pieces(720, (158, 108, 66))["strip"]
        a = pygame.image.tobytes(p.subsurface((0, 0, 1, p.get_height())), "RGB")
        b = pygame.image.tobytes(p.subsurface((719, 0, 1, p.get_height())), "RGB")
        diff = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
        self.assertLess(diff, 12)

    def test_the_light_stands_still_while_the_board_slides(self):
        """The 3D look's board: its strip repeats without the varnish's light, which is laid over it where it always is."""
        p = ws._pieces(720, (158, 108, 66))
        self.assertEqual(p["th"] + p["fh"], P(ws.FRONT) - P(ws.TOP))
        g = p["glow"]
        self.assertGreater(max(g.get_at((x, g.get_height() // 2))[3] for x in range(0, 360, 10)), 10)   # left of the middle ...
        self.assertEqual(g.get_at((700, g.get_height() // 2))[3], 0)                                     # ... only



class ProgramTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, names in (("gba", ("A.gba", "B.gba", "C.gba", "D.gba")), ("psx", ("Disc.chd",)), ("nes", ("N.nes",))):
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / n).write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True, scale=1)
        cfg.start_on = "home"
        self.app = App(cfg, headless=True)
        self.app.cfg.animations = False
        self.ids = [s.id for s in self.app.shelves]

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def frames(self, n=40):
        for _ in range(n):
            self.app.update(1 / 60, 0)
            self.app.render()

    def items(self):
        from cartshelf import menus
        return menus.theme_items(self.app, menus.Menu("Theme", [], preview=True))

    def test_menu_switches_to_the_house_wall(self):
        self.assertIn("wall", dict(SCENE_NAMES))
        app = self.app
        self.items()["Wall paint"].set("sage")
        self.assertEqual((app.theme.scene, app.theme.wall_paint), ("wall", "sage"))
        self.assertEqual(app.theme.real_shelf(), "off" if app.build == "lite" else "sliding")   # the wall's default (handheld: Off, too slow)
        app.theme.scene = "shelf"
        self.items()["Real shelf"].set("stationary")
        self.assertEqual((app.theme.scene, app.theme.wall_shelf, app.theme.real_shelf()), ("wall", "stationary", "stationary"))
        bg = app.renderer.background(None)                                      # the brackets come with the board, never in the background
        self.assertEqual(pygame.image.tobytes(bg, "RGB"), pygame.image.tobytes(ws.wall(app.renderer.w, app.renderer.h, "sage", with_brackets=False), "RGB"))
        self.items()["Real shelf"].set("off")                                   # the house wall with the flat plank: no brackets
        app.renderer.reset_theme()
        bg = app.renderer.background(None)
        self.assertEqual(pygame.image.tobytes(bg, "RGB"), pygame.image.tobytes(ws.wall(app.renderer.w, app.renderer.h, "sage", with_brackets=False), "RGB"))

    def test_desk_real_shelf_is_off_until_chosen(self):
        app, r = self.app, self.app.renderer
        app.theme.scene = "desk"
        self.assertEqual(app.theme.real_shelf(), "off")
        r.reset_theme()                                                          # (the desk, not the scene before)
        plain = pygame.image.tobytes(r.background(None), "RGB")
        self.items()["Real shelf"].set("sliding")
        self.assertEqual((app.theme.scene, app.theme.desk_shelf), ("desk", "sliding"))
        self.assertEqual(app.theme.wall_shelf, "off" if app.build == "lite" else "sliding")          # the wall's own, untouched
        r.reset_theme()
        self.assertEqual(pygame.image.tobytes(r.background(None), "RGB"), plain)       # no brackets baked in (they come with the board)
        self.frames(20)
        app.enter_shelf(self.ids.index("gba"))
        self.frames(40)

    def test_odd_values_in_theme_json_do_not_crash(self):
        """A hand-edited theme.json (UI's review of wall-1): lists, numbers or unknown names draw the defaults."""
        app, r = self.app, self.app.renderer
        for scene in ("wall", "desk", [], 7):
            for odd in ([], {}, 3, None, "velvet"):
                app.theme.scene, app.theme.wall_paint, app.theme.wall_shelf, app.theme.desk_shelf = scene, odd, odd, odd
                self.assertEqual(app.theme.real_shelf(), "off")
                r.reset_theme()
                app.mode = "home"
                self.frames(2)
                app.enter_shelf(self.ids.index("gba"))
                self.frames(2)

    def test_old_theme_file_keeps_its_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "theme.json"
            path.write_text('{"scene": "shelf"}', encoding="utf-8")
            t = Theme.load(path)
            self.assertEqual((t.scene, t.wall_paint, t.wall_shelf, t.desk_shelf, t.real_shelf()), ("shelf", "cream", "sliding", "off", "off"))

    def test_shelf_systems_page_and_empty_shelf_draw(self):
        app, r = self.app, self.app.renderer
        app.theme.scene = "wall"
        r.reset_theme()
        self.frames()                                       # the Systems page: board + console shadows
        c = app.canvas
        self.assertNotEqual(c.get_at((r.w // 2, P(ws.EDGE) + P(12)))[:3], r.background(None).get_at((r.w // 2, P(ws.EDGE) + P(12)))[:3])
        app.enter_shelf(self.ids.index("gba"))
        for k in range(4):
            self.frames(30)
            app.on_action("right")
        self.frames(60)
        self.assertNotEqual(app.canvas.get_at((r.w // 2, P(ws.EDGE) + P(12)))[:3], r.background(app.shelf).get_at((r.w // 2, P(ws.EDGE) + P(12)))[:3])
        app.shelf.games.clear()                             # an empty shelf still has its board
        self.frames(5)

    def test_stationary_keeps_games_between_the_ends(self):
        app, r = self.app, self.app.renderer
        app.theme.scene, app.theme.wall_shelf = "wall", "stationary"
        r.reset_theme()
        app.enter_shelf(self.ids.index("gba"))
        from cartshelf import shelf_fx
        seen = []
        orig = shelf_fx._draw_item

        def spy(r_, c, g, kind, st, floor):
            if st["alpha"] > .01:
                w = r_.art.get(g, st["h"] * st["zoom"], dim=st["dim"]).get_width()
                seen.append((st["x"] - w / 2, st["x"] + w / 2))
            return orig(r_, c, g, kind, st, floor)
        shelf_fx._draw_item = spy
        try:
            for k in range(4):
                self.frames(30)
                app.on_action("right")
            self.frames(40)
        finally:
            shelf_fx._draw_item = orig
        self.assertTrue(seen)
        self.assertGreaterEqual(min(a for a, _ in seen), P(ws.END) + P(6) - 1)
        self.assertLessEqual(max(b for _, b in seen), r.w - P(ws.END) - P(6) + 1)
        app.mode = "home"                                   # the Systems page too
        self.frames(30)

    def test_the_plain_shelf_is_unchanged(self):
        """Scene Shelf: no board, no wall shadows (the old plank)."""
        app = self.app
        called = []
        orig = ws.board
        ws.board = lambda *a, **k: called.append(1)
        try:
            app.enter_shelf(self.ids.index("gba"))
            self.frames(20)
            app.mode = "home"
            self.frames(20)
        finally:
            ws.board = orig
        self.assertEqual(called, [])



class OneBoardTests(unittest.TestCase):
    """Owner 2026-11-26 (PC, house wall, Systems page on the last "+" tile): a second piece of board went on past the board's end.
    The Systems page draws one board, as does a shelf at its last game; past its end there is plain wall."""

    def make(self, profile):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, names in (("gba", ("A.gba", "B.gba")), ("nes", ("N.nes",)), ("snes", ("S.sfc",))):
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / n).write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True, profile=profile), headless=True)
        app.cfg.animations = True        # the SLIDING board (Animations Off shows it as Stationary, owner 2026-12-02); `boards` lets
        app.theme.scene, app.theme.wall_shelf = "wall", "sliding"     # it settle and reads the last frame
        app.renderer.reset_theme()
        return app

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def boards(self, app, n=40):
        calls = []
        orig = ws.board
        ws.board = lambda c, back, wood, left, right, off, dy=0: (calls.append((left, right)), orig(c, back, wood, left, right, off, dy))
        try:
            for _ in range(n):
                calls.clear()
                app.update(1 / 60, 0)
                app.render()
        finally:
            ws.board = orig
        return calls

    def past_the_end_is_wall(self, app, right):
        c, back = app.canvas, app.renderer.background(app.shelf if app.mode != "home" else None)
        y = P(ws.EDGE) + P(14)
        for x in range(int(right) + P(70), c.get_width() - P(4), P(10)):
            self.assertEqual(c.get_at((x, y))[:3], back.get_at((x, y))[:3], (x, y))

    def test_systems_page_last_tile_one_board(self):
        app = self.make("pc")
        ids = [s.id for s in app.shelves]
        self.assertEqual(ids[-1], "add")                                     # the "+" bay: an empty shelf, last
        for w in (1280, 1600):                                               # 16:9 and a wider canvas
            app.resize_canvas(w, 720)
            app.theme.scene, app.theme.wall_shelf = "wall", "sliding"
            app.renderer.reset_theme()
            app.mode = "home"
            app.home_i = len(ids) - 1
            app.home_cam = float(app.home_i)
            calls = self.boards(app)
            self.assertEqual(len(calls), 1, calls)
            right = calls[0][1]
            self.assertIsNotNone(right)
            self.assertLess(right, w - P(40))                                # its end is in view ...
            self.past_the_end_is_wall(app, right)                            # ... and nothing after it

    def test_last_game_one_board(self):
        app = self.make("pc")
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        app.on_action("right")
        calls = self.boards(app, 80)
        self.assertEqual(len(calls), 1, calls)
        self.assertIsNotNone(calls[0][1])
        self.past_the_end_is_wall(app, calls[0][1])

    def test_an_empty_shelf_page_still_has_its_board(self):
        app = self.make("pc")
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        app.shelf.games.clear()
        calls = self.boards(app, 5)
        self.assertEqual(calls, [])                                          # one kept picture (room.band) ...
        c, back = app.canvas, app.renderer.background(app.shelf)
        w, y = c.get_width(), P(ws.EDGE) + P(14)
        self.assertNotEqual(c.get_at((P(ws.END) + P(20), y))[:3], back.get_at((P(ws.END) + P(20), y))[:3])
        for x in (P(4), w - P(4)):                                           # ... with both its ends in view
            self.assertEqual(c.get_at((x, y))[:3], back.get_at((x, y))[:3], x)


class HandheldDefaultTests(unittest.TestCase):
    """SP bench 2026-11-26: the real shelf is too slow on the handheld: Off there unless the user chose it; the row says so."""

    def test_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "theme.json"
            self.assertEqual(Theme.load(path, handheld=True).wall_shelf, "off")             # new install
            self.assertEqual(Theme.load(path).wall_shelf, "sliding")                        # PC, phone
            path.write_text('{"scene": "wall"}', encoding="utf-8")
            self.assertEqual(Theme.load(path, handheld=True).real_shelf(), "off")          # an old file without the choice
            path.write_text('{"scene": "wall", "wall_shelf": "stationary"}', encoding="utf-8")
            self.assertEqual(Theme.load(path, handheld=True).wall_shelf, "stationary")    # the user's own choice stays

    def test_app_and_help_line(self):
        from cartshelf import menus
        from cartshelf.app import App
        from cartshelf.config import load_config
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "r" / "gba").mkdir(parents=True)
            (Path(tmp) / "r" / "gba" / "A.gba").write_bytes(b"x")
            for profile, want, slow in (("rg34xx-sp", "off", True), ("pc", "sliding", False)):
                app = App(load_config(str(Path(tmp) / "r"), str(Path(tmp) / profile), dry_run=True, windowed=True, profile=profile), headless=True)
                self.assertEqual(app.theme.wall_shelf, want, profile)
                row = menus.theme_items(app, menus.Menu("Theme", [], preview=True))["Real shelf"]
                self.assertEqual("slow" in row.help, slow, profile)
                pygame.quit()



class BracketTests(unittest.TestCase):
    """Owner 2026-11-26 ("hide shelf brackets in pause"): the brackets are drawn with the board only. A START-menu page, a pause page or
    an editor over the scene shows the background without the board, so without the brackets too."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        for n in ("A.gba", "B.gba"):
            (roms / "gba" / n).write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True, profile="pc"), headless=True)
        self.app.cfg.animations = False

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def iron(self, c):
        """How dark the canvas is where the left bracket hangs (below the board's front)."""
        x, y = int(c.get_width() * ws.BRACKETS[0]), P(ws.FRONT + 20)
        return sum(c.get_at((x, y))[:3])

    def test_with_the_board_only(self):
        from cartshelf import menus
        app, r = self.app, self.app.renderer
        for scene_, field in (("wall", "wall_shelf"), ("desk", "desk_shelf")):
            app.theme.scene = scene_
            setattr(app.theme, field, "sliding")
            app.desk_style = "blueprint"
            r.reset_theme()
            app.mode = "home"
            app.enter_shelf([s.id for s in app.shelves].index("gba"))
            for _ in range(30):
                app.update(1 / 60, 0)
                app.render()
            bg = r.background(app.shelf)
            self.assertLess(self.iron(app.canvas), self.iron(bg) - 60, scene_)          # on the shelf: the brackets are there
            drawn = []
            orig = ws.board
            ws.board = lambda *a, **k: (drawn.append(1), orig(*a, **k))
            try:
                app.open_menu()                                                         # START: a page over the scene, no board
                for _ in range(10):
                    app.update(1 / 60, 0)
                    app.render()
            finally:
                ws.board = orig
            self.assertFalse(getattr(app.menu, "preview", False))
            self.assertEqual(drawn, [], scene_)                                         # no board drawn ...
            plain = r.background(app.shelf)                                             # ... and the background has no brackets
            self.assertGreater(self.iron(plain), self.iron(app.canvas) - 400)
            app.menu = None
            self.assertTrue(menus is not None)

    def test_the_background_never_holds_them(self):
        app, r = self.app, self.app.renderer
        for scene_, field in (("wall", "wall_shelf"), ("desk", "desk_shelf")):
            app.theme.scene = scene_
            setattr(app.theme, field, "off")
            r.reset_theme()
            off = pygame.image.tobytes(r.background(None), "RGB")
            setattr(app.theme, field, "sliding")
            r.reset_theme()
            self.assertEqual(pygame.image.tobytes(r.background(None), "RGB"), off, scene_)



class UprightTests(unittest.TestCase):
    """Owner 2026-11-26 (phone, 0.9.1): "real sliding shelf isn't working vertical". Upright (compact_look, narrower than 3:2) the real
    shelf is drawn under the low floor: board, brackets, soft shadows; sliding or stationary; the house wall's lower part follows."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, names in (("gba", ("A.gba", "B.gba", "C.gba")), ("nes", ("N.nes",))):
            (roms / sid).mkdir(parents=True)
            for n in names:
                (roms / sid / n).write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True), headless=True)
        self.app.cfg.animations = False
        self.app.resize_canvas(720, 1480)

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def run_frames(self, n=40):
        calls, plank = [], []
        orig_board, orig_plank = ws.board, room.plank
        ws.board = lambda c, back, wood, left, right, off, dy=0: (calls.append((left, right, dy)), orig_board(c, back, wood, left, right, off, dy))
        room.plank = lambda *a: (plank.append(1), orig_plank(*a))[1]
        try:
            for _ in range(n):
                calls.clear()
                plank.clear()
                self.app.update(1 / 60, 0)
                self.app.render()
        finally:
            ws.board = orig_board
            room.plank = orig_plank
        return calls, plank

    def shelf(self, motion, i):
        app = self.app
        app.theme.scene, app.theme.wall_shelf = "wall", motion
        app.cfg.animations = motion == "sliding"                              # (with Animations off a sliding shelf stands still)
        app.renderer.reset_theme()
        app.mode = "home"
        app.enter_shelf([s.id for s in app.shelves].index("gba"))
        app.state.positions[app.shelf.id] = i
        app.cam = float(i)

    def test_sliding_board_under_the_low_floor(self):
        from cartshelf import compact_look
        self.shelf("sliding", 0)
        calls, plank = self.run_frames()
        lay = compact_look.layout(self.app.canvas.get_height(), self.app)
        dy = lay["floor"] - P(ws.FLOOR)
        self.assertGreater(dy, 0)
        self.assertEqual(plank, [])                                          # no old plank
        self.assertEqual(len(calls), 1, calls)
        left, right, got_dy = calls[0]
        self.assertEqual(got_dy, dy)
        self.assertIsNotNone(left)                                            # the first game: its end in view
        self.assertGreater(left, 0)
        self.app.on_action("right")
        self.app.on_action("right")
        calls, _ = self.run_frames(60)
        self.assertIsNotNone(calls[0][1])                                     # the last game: the other end
        self.assertLess(calls[0][1], self.app.canvas.get_width())

    def test_stationary_and_off(self):
        self.shelf("stationary", 1)
        calls, plank = self.run_frames()
        w = self.app.canvas.get_width()
        self.assertEqual(calls, [])                                           # both ends in view, made once (room.band), then blitted
        (key, (band, y)), = room._bands.items()
        self.assertTrue(key[-1])
        self.assertEqual(band.get_width(), w)
        self.shelf("off", 1)                                                  # Stationary edgeless (stored "off"): the still shelf
        calls, plank = self.run_frames(5)
        self.assertEqual(plank, [])                                           # never the old plank
        self.assertEqual(calls, [])                                           # its band was made in an earlier frame, then only blitted

    def test_wall_lower_part_follows_the_floor(self):
        from cartshelf import compact_look
        self.shelf("sliding", 0)
        self.run_frames(5)
        back = self.app.renderer.background(self.app.shelf)
        floor = compact_look.layout(self.app.canvas.get_height(), self.app)["floor"]
        x = self.app.canvas.get_width() // 2
        above, below = sum(back.get_at((x, floor - P(80)))[:3]), sum(back.get_at((x, floor + P(60)))[:3])
        self.assertGreater(above, below + 150)                                # light plaster above, the dark lower wall under it

    def test_the_bottom_ui_keeps_its_room(self):
        """Owner 2026-11-28: "make sure there is space for the bottom UI of the slot". With the console bar on, nothing the real
        shelf draws (board, its shadow, the brackets and theirs) reaches the bar's top, at the first, a middle and the last game."""
        from cartshelf import compact_look
        app = self.app
        app.theme.bar_mode, app.theme.bar_style = "carts", "system"
        for i in (0, 1, 2):
            self.shelf("sliding", i)
            app.theme.bar_mode, app.theme.bar_style = "carts", "system"
            calls, _ = self.run_frames(60)
            self.assertTrue(app.renderer.bar_visible(app))
            lay = compact_look.layout(app.canvas.get_height(), app)
            dy = calls[0][2]
            pic, top = ws._bracket_layer(app.canvas.get_width(), app.canvas.get_height())
            lowest = max(top + dy + pic.get_height(),                      # the brackets and their soft shadow
                         P(ws.FRONT) - P(6) + dy + P(80),                  # the board's shadow on the wall
                         P(ws.FRONT) + dy)                                 # the board's front
            self.assertLessEqual(lowest, lay["bar_top"], i)

    def test_systems_page_and_turning_back_sideways(self):
        self.shelf("sliding", 0)
        self.app.mode = "home"
        calls, _ = self.run_frames()
        self.assertEqual(len(calls), 1)
        self.app.resize_canvas(1480, 720)                                     # sideways again: the normal shelf, offset 0
        self.app.renderer.reset_theme()
        calls, _ = self.run_frames()
        self.assertEqual(self.app.renderer.wall_dy, 0)
        self.assertTrue(calls and all(c[2] == 0 for c in calls))


class EdgelessTests(unittest.TestCase):
    """Owner 2026-11-28: "call the setting stationary edgeless instead of off", on the house wall and the desks: the still shelf past both
    edges, made once and then one blit a frame. The stored value stays "off" (old theme.json files keep working)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        for n in ("A.gba", "B.gba", "C.gba"):
            (roms / "gba" / n).write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True), headless=True)
        self.app.cfg.animations = False

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def test_the_name_and_the_stored_value(self):
        self.assertEqual(dict(ws.MOTIONS)["off"], "Stationary edgeless")
        self.assertEqual([k for k, _ in ws.MOTIONS], ["sliding", "stationary", "off"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "theme.json"
            path.write_text('{"scene": "desk", "desk_shelf": "off"}', encoding="utf-8")
            self.assertEqual(Theme.load(path).real_shelf(), "off")

    def test_wall_and_desk_draw_the_band_once_then_blit_it(self):
        app = self.app
        for scene_ in ("wall", "desk"):
            app.theme.scene, app.theme.wall_shelf, app.theme.desk_shelf = scene_, "off", "off"
            app.renderer.reset_theme()
            ws.forget()
            app.mode = "home"
            app.enter_shelf([s.id for s in app.shelves].index("gba"))
            made, plank = [], []
            orig_plank, orig_faces = room.plank, room._faces
            room._faces = lambda *a, **k: (made.append(1), orig_faces(*a, **k))
            room.plank = lambda *a: (plank.append(1), orig_plank(*a))[1]
            try:
                for _ in range(30):
                    app.update(1 / 60, 0)
                    app.render()
            finally:
                room.plank, room._faces = orig_plank, orig_faces
            self.assertEqual(len(made), 1, scene_)                                # made once (its band), then only blitted
            self.assertEqual(plank, [], scene_)
            c, back = app.canvas, app.renderer.background(app.shelf)
            x, y = 3, P(ws.EDGE) + P(14)                                          # it runs past the left edge
            self.assertNotEqual(c.get_at((x, y))[:3], back.get_at((x, y))[:3], scene_)

    def test_the_plain_wall_has_the_same_shelf(self):
        """Its wall has a colour per system: the shelf is made once and laid over it, the same one as the house wall's."""
        app, rows = self.app, {}
        for scene_ in ("shelf", "wall"):
            app.theme.scene, app.theme.wall_shelf = scene_, "off"
            app.renderer.reset_theme()
            ws.forget()
            app.mode = "home"
            app.enter_shelf([s.id for s in app.shelves].index("gba"))
            made, orig = [], room._faces
            room._faces = lambda *a, **k: (made.append(1), orig(*a, **k))
            try:
                for _ in range(20):
                    app.update(1 / 60, 0)
                    app.render()
            finally:
                room._faces = orig
            self.assertEqual(len(made), 1, scene_)
            rows[scene_] = [app.canvas.get_at((3, y))[:3] for y in range(P(ws.EDGE), P(ws.FRONT))]
        self.assertEqual(rows["shelf"], rows["wall"])



def _sha(surf) -> str:
    """A picture's bytes as a short hash (a failing compare of the bytes themselves takes minutes to print)."""
    import hashlib
    return hashlib.sha256(pygame.image.tobytes(surf, "RGBA")).hexdigest()


def _grain_three_copies(surf, rng, colour, n, lo, hi):
    """wall_scene._grain_wrap as it was until 2026-12-03 (every streak drawn at 0, +w and -w): the pixels the new one must keep."""
    w, h = surf.get_size()
    lay = ws._a(w, h)
    for _ in range(n):
        x, y, ln = rng.randrange(0, w), rng.randrange(h), P(rng.randint(lo, hi))
        c = ws._shade(colour, rng.uniform(.62, .86) if rng.random() < .65 else rng.uniform(1.1, 1.28))
        a, dy = rng.randint(30, 80), rng.randint(-1, 1)
        for ox in (0, w, -w):
            pygame.draw.line(lay, (*c, a), (x + ox, y), (x + ox + ln, y + dy), max(1, P(1)))
    surf.blit(lay, (0, 0))


class GrainTests(unittest.TestCase):
    """SP v5, 2026-12-03: the first frame of the still shelf spent 540 ms in _grain_wrap. It now draws only the copies of a streak
    that land on the strip: the same pixels, byte for byte, at every scale (the handheld's 1x first)."""

    def setUp(self):
        from cartshelf import scale
        self._scale = (scale.S, scale.ART)
        self.addCleanup(lambda: scale.set_scale(*self._scale))
        self.addCleanup(ws.forget)

    def grain(self, fn, w, h, seed, n, colour=(158, 108, 66), base=(120, 80, 50, 255)):
        import random
        surf = ws._a(w, h)
        surf.fill(base)
        rng = random.Random(seed)
        fn(surf, rng, colour, n, 60, 360)
        return _sha(surf), rng.random()

    def test_the_same_pixels_as_three_copies(self):
        from cartshelf import scale
        for s in (1.0, 1.25, 1.5, 2.0, 2.25, 3.0):
            scale.set_scale(s)
            for w, h in ((640, 19), (720, 22), (1920, 60), (97, 9), (3, 4)):
                for seed in (9, 1, 77):
                    with self.subTest(scale=s, w=w, h=h, seed=seed):
                        self.assertEqual(self.grain(ws._grain_wrap, w, h, seed, 160),
                                         self.grain(_grain_three_copies, w, h, seed, 160))   # (and the rng left where it was)

    def test_the_handhelds_board_pieces_unchanged(self):
        """The board's pieces at the SP's size (640 x 480, 1x) and two others, with the owner's woods: the same as the old way's."""
        from unittest import mock
        from cartshelf import scale
        from cartshelf.theme import WOODS, hsv
        woods = [hsv(*v) for v in list(WOODS.values())[:3]] + [(158, 108, 66)]
        for s, w in ((1.0, 640), (1.0, 720), (2.0, 1280)):
            scale.set_scale(s)
            for wood in woods:
                with self.subTest(scale=s, w=w, wood=wood):
                    ws.forget()
                    new = ws._pieces(w, wood)
                    ws.forget()
                    with mock.patch.object(room, "_grain_wrap", _grain_three_copies):
                        old = ws._pieces(w, wood)
                    for k in ("strip", "cut", "left", "right", "mid"):
                        self.assertEqual(_sha(new[k]), _sha(old[k]), k)

    def test_fewer_lines_drawn(self):
        from unittest import mock
        from cartshelf import scale
        scale.set_scale(1.0)
        calls = []
        real = pygame.draw.line
        with mock.patch.object(pygame.draw, "line", side_effect=lambda *a, **k: calls.append(1) or real(*a, **k)):
            self.grain(ws._grain_wrap, 640, 19, 9, 300)
        self.assertLess(len(calls), 300 * 3 * 0.55)                               # was 3 a streak
        self.assertGreaterEqual(len(calls), 300)                                  # every streak still drawn


class WarmBoardTests(unittest.TestCase):
    """The real shelf's pieces made in Renderer.warm_up, behind the start-up screen, not in the first frame (SP v5, 2026-12-03:
    587 ms there). The first frame then makes nothing and looks the same."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gba").mkdir(parents=True)
        for n in ("A.gba", "B.gba", "C.gba"):
            (roms / "gba" / n).write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.app = App(load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True), headless=True)
        self.app.cfg.animations = False
        self.addCleanup(ws.forget)

    def tearDown(self):
        self.app.renderer.art.stop(5)                 # its picture threads end here, not run on through later tests
        pygame.quit()
        self.tmp.cleanup()

    def frames(self, n=3):
        for _ in range(n):
            self.app.update(1 / 60, 0)
            self.app.render()
        return _sha(self.app.canvas)

    def setup_scene(self, scene_, motion, mode):
        app = self.app
        app.theme.scene, app.theme.wall_shelf, app.theme.desk_shelf = scene_, motion, motion
        app.renderer.reset_theme()
        ws.forget()
        app.mode = "home"
        if mode == "shelf":
            app.enter_shelf([s.id for s in app.shelves].index("gba"))

    def test_the_first_frame_makes_none_of_it(self):
        from unittest import mock
        for scene_ in ("wall", "desk"):
            for motion in ("off", "sliding", "stationary"):
                for mode in ("shelf", "home"):
                    with self.subTest(scene=scene_, motion=motion, mode=mode):
                        self.setup_scene(scene_, motion, mode)
                        self.app.renderer.warm_board(self.app.shelf if self.app.mode == "shelf" else None)
                        with mock.patch.object(room, "_grain_wrap", side_effect=AssertionError("grain in a frame")), \
                                mock.patch.object(ws, "brackets", side_effect=AssertionError("brackets drawn in a frame")):
                            self.frames(1)

    def test_the_same_picture_warmed_or_not(self):
        for scene_ in ("wall", "desk"):
            for motion in ("off", "sliding"):
                with self.subTest(scene=scene_, motion=motion):
                    self.setup_scene(scene_, motion, "shelf")
                    cold = self.frames()
                    ws.forget()
                    self.app.renderer.warm_board(self.app.shelf)
                    self.assertEqual(self.frames(), cold)

    def test_warm_up_makes_the_band(self):
        """Renderer.warm_up itself (a start, and the start after a game: the first frame shows it either way)."""
        for later in (None, []):
            with self.subTest(later=later):
                self.setup_scene("wall", "off", "shelf")
                self.assertEqual(room._bands, {})
                self.app.renderer.warm_up(self.app, later)
                self.assertEqual(len(room._bands), 1)

    def test_the_classic_shelf_makes_no_board(self):
        self.setup_scene("shelf", "off", "shelf")
        self.app.renderer.warm_board(self.app.shelf)
        self.assertEqual((ws._kept, room._bands), ({}, {}))


if __name__ == "__main__":
    unittest.main()
