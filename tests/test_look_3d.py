"""The 3D look for everyone (owner, 2026-12-22: the look, not a setting; 0.9.19): every
background has the deep shelf, the shadows and the 3D bottom bar, with nothing to switch; what people chose themselves stays."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import bars, desk, menus, room, window_light  # noqa: E402
from cartshelf.scale import px as P  # noqa: E402
from cartshelf.theme import LOOK_3D, PRESET_NAMES, Theme  # noqa: E402

HEART = {"sticker": "heart", "x": 100, "y": 100, "angle": 0, "peel": False}


class Look(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = Path(self.tmp.name) / "data"
        self.data.mkdir()
        self.roms = Path(self.tmp.name) / "roms"
        (self.roms / "gba").mkdir(parents=True)
        for n in ("A.gba", "B.gba", "C.gba"):
            (self.roms / "gba" / n).write_bytes(b"x")
        self.addCleanup(window_light.ON.__setitem__, 0, False)
        self.app = None

    def tearDown(self):
        if self.app is not None:
            self.app.renderer.art.stop(5)
        pygame.quit()
        self.tmp.cleanup()

    def start(self, theme=None, stickers=None):
        """CartShelf started on this theme.json / desk.json (None: as the last start left them)."""
        from cartshelf.app import App
        from cartshelf.config import load_config
        if self.app is not None:
            self.app.renderer.art.stop(5)
            pygame.quit()
        if theme is not None:
            (self.data / "theme.json").write_text(json.dumps(theme), encoding="utf-8")
        if stickers is not None:
            (self.data / "desk.json").write_text(json.dumps({"version": 1, "stickers": stickers}), encoding="utf-8")
        self.app = App(load_config(str(self.roms), str(self.data), dry_run=True, windowed=True), headless=True)
        self.frames()
        return self.app

    def frames(self, n=3):
        for _ in range(n):
            self.app.update(1 / 60, 0)
            self.app.render()

    def on_wall(self):
        return [p.sticker for p in desk.load(desk.path_for(self.data))]

    def saved(self):
        return json.loads((self.data / "theme.json").read_text(encoding="utf-8"))

    # -- the choice is gone, the shapes stay

    def test_real_shelf_has_its_three_shapes_and_no_3d_room(self):
        for stored, shown in (("room", "off"), ("off", "off"), ("sliding", "sliding"), ("stationary", "stationary")):
            app = self.start({"scene": "wall", "wall_shelf": stored})
            row = menus.theme_items(app, menus.Menu("Theme", [], preview=True))["Real shelf"]
            self.assertEqual([k for k, _ in row.options], ["sliding", "stationary", "off"])
            self.assertEqual((row.get(), app.theme.real_shelf()), (shown, shown))

    # -- old files

    def test_every_old_look_opens_in_3d(self):
        """Themes as older versions saved them, every preset, and the Custom look kept behind one: no error, the lit lip on the shelf."""
        old = [{"scene": "wall", "wall_shelf": m, "wall_paint": "sage"} for m in ("sliding", "stationary", "off", "room")]
        old += [{"scene": "shelf"}, {"scene": "desk", "desk_shelf": "stationary"}, {}, {"preset": "midnight"},
                {"scene": "shelf", "preset": "arcade", "custom_look": {"scene": "wall", "wall_shelf": "room"}}]
        for theme in old:
            with self.subTest(theme=theme):
                app = self.start(theme)
                app.enter_shelf([s.id for s in app.shelves].index("gba"))
                self.frames(20)
                x = app.canvas.get_width() // 4
                lip, front = (sum(app.canvas.get_at((x, y))[:3]) for y in (P(room.EDGE), P(room.EDGE) + P(12)))
                self.assertGreater(lip, front + 60)
        for name, _ in PRESET_NAMES:                                 # (custom last: the look kept in custom_look)
            with self.subTest(preset=name):
                app.theme.apply_preset(name)
                app.renderer.reset_theme()
                self.frames()
        self.assertEqual((app.theme.scene, app.theme.real_shelf()), ("wall", "off"))

    def test_the_owners_things_stay(self):
        mine = {"scene": "wall", "wall_paint": "terracotta", "wall_shelf": "stationary", "shelf_wood": "maple", "preset": "custom",
                "bar_mode": "carts", "bar_style": "navy", "cart_systems": {"gba": {"colour": "#ff0000", "finish": "clear"}},
                "console_systems": {"nes": {"colour": "#00ff00", "finish": "solid"}}, "cart_games": {"gba/A.gba": {"colour": "#123456"}}}
        self.start(mine, [HEART])
        self.assertEqual({k: self.saved()[k] for k in mine}, mine)
        self.assertIn("heart", self.on_wall())

    def test_a_broken_theme_file_is_not_written_over(self):
        (self.data / "theme.json").write_text("{ no", encoding="utf-8")
        with self.assertLogs("cartshelf", "ERROR"):
            self.start()
        kept = [p for p in self.data.iterdir() if p.name.startswith("theme.json")]
        self.assertIn("{ no", [p.read_text(encoding="utf-8") for p in kept])

    # -- the window light: the wall had one painted on until 0.9.18

    def test_an_old_wall_gets_its_window_light_once(self):
        self.start({"scene": "wall", "wall_shelf": "off"}, [])
        self.assertEqual(self.on_wall(), ["window"])
        self.assertIn(LOOK_3D, self.saved()["done"])
        self.app.desk[:] = [p for p in self.app.desk if p.sticker != "window"]    # taken off by the user
        desk.save(desk.path_for(self.data), self.app.desk)
        self.start()
        self.assertEqual(self.on_wall(), [])                        # ... stays off

    def test_a_wall_somebody_arranged_is_left_as_it_is(self):
        for things in ({"stickers": [HEART]}, {"more": {"posters": [{"sticker": "poster:gba/A.gba", "x": 200, "y": 120, "size": 1.0}]}}):
            raw = json.dumps({"version": 1, **things})
            (self.data / "desk.json").write_text(raw)
            for theme in ({"scene": "wall", "wall_shelf": "off"}, None):        # (the first start in 3D, and the one after it)
                self.start(theme) if theme else self.start()
                self.assertEqual(len(self.app.desk), 1)
                self.assertEqual((self.data / "desk.json").read_text(), raw)

    def test_its_first_start_touches_nothing_else_in_the_stickers_file(self):
        later = {"sticker": "from_a_later_version", "x": 1, "y": 2}
        (self.data / "desk.json").write_text(json.dumps({"version": 1, "stickers": [later], "more": {"sizes": {"heart": 1.4}}, "new": 3}))
        self.start({"scene": "wall"})
        now = json.loads((self.data / "desk.json").read_text(encoding="utf-8"))
        self.assertEqual((now["stickers"][0]["sticker"], now["stickers"][1:]), ("window", [later]))
        self.assertEqual((now["more"], now["new"]), ({"sizes": {"heart": 1.4}}, 3))

    def test_a_damaged_stickers_file_is_not_written_over(self):
        (self.data / "desk.json").write_text("{half a fi")
        self.start({"scene": "wall"})
        self.assertEqual((self.data / "desk.json").read_text(), "{half a fi")

    def test_a_3d_room_without_one_keeps_it_off(self):
        self.start({"scene": "wall", "wall_shelf": "room"}, [HEART])
        self.assertEqual(self.on_wall(), ["heart"])

    def test_another_look_has_none(self):
        for scene in ("shelf", "desk"):
            self.start({"scene": scene}, [HEART])
            self.assertEqual(self.on_wall(), ["heart"], scene)
        menus.theme_items(self.app, menus.Menu("Theme", [], preview=True))["Scene"].set("wall")
        self.frames()
        self.assertEqual(self.on_wall(), ["window", "heart"])

    # -- the bottom bar

    def test_every_bar_colour_has_its_top_face(self):
        for style, _ in (("charcoal", 0), ("navy", 0), ("bay_dark", 0), ("system", 0)):
            app = self.start({"scene": "wall", "bar_mode": "all", "bar_style": style})
            app.enter_shelf([s.id for s in app.shelves].index("gba"))
            self.frames(20)
            c, r = app.canvas, app.renderer
            y = c.get_height() - bars.bar_height(r.theme, r.bar_system(app)) - P(bars.TOP_H) // 2
            self.assertNotEqual(c.get_at((8, y))[:3], r.background(app.shelf).get_at((8, y))[:3], style)


class FadedShadow(unittest.TestCase):
    def test_a_faded_game_leaves_no_black_block(self):
        """The kept piece's own alpha was put back with None, which switches a picture's blending off: it was a black block from then on."""
        pygame.init()
        room.forget()
        cart = pygame.Surface((120, 80), pygame.SRCALPHA)
        cart.fill((200, 60, 60, 255))
        shots = []
        for alpha in (1.0, 0.4, 1.0):
            c = pygame.Surface((720, 480))
            c.fill((150, 170, 190))
            room.shadow(c, cart, ("gba", False, 150), 300, 0.0, alpha=alpha)
            shots.append(pygame.image.tobytes(c, "RGB"))
        self.assertTrue(shots[0] == shots[2])
        self.assertFalse(shots[0] == shots[1])


if __name__ == "__main__":
    unittest.main()
