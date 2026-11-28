"""START menu look (2026-11-21, owner chose option C "Tiles + shelf lines"): the main menu is
a 4-column grid of tiles moved with the D-pad; other pages are rows on shelf lines."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class TileMoveTests(unittest.TestCase):
    def menu(self, n, sel=0):
        from cartshelf.menus import Item, Menu
        return Menu("Main Menu", [Item(f"x{i}") for i in range(n)], sel=sel, tiles=True)

    def test_left_right_move_one_tile_and_wrap(self):
        from cartshelf.menu_look import tile_move
        m = self.menu(10)
        tile_move(m, "right")
        self.assertEqual(m.sel, 1)
        m.sel = 0
        tile_move(m, "left")
        self.assertEqual(m.sel, 9)

    def test_up_down_move_one_row_and_land_on_a_short_last_row(self):
        from cartshelf.menu_look import tile_move
        m = self.menu(10, sel=1)
        tile_move(m, "down")
        self.assertEqual(m.sel, 5)
        tile_move(m, "down")          # row 3 has only tiles 8 and 9
        self.assertEqual(m.sel, 9)
        self.assertFalse(tile_move(m, "down"))
        tile_move(m, "up")
        self.assertEqual(m.sel, 5)
        m.sel = 2
        self.assertFalse(tile_move(m, "up"))


class MenuLookAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        roms = base / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "Cart.gba").write_bytes(b"x")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(roms), str(base / "data"), dry_run=True, windowed=True, scale=1)
        cfg.fullscreen = False
        self.app = App(cfg, headless=True)

    def tearDown(self):
        import pygame
        pygame.quit()
        self.tmp.cleanup()

    def test_main_menu_is_tiles_and_the_dpad_moves_across_them(self):
        app = self.app
        app.open_menu()
        self.assertTrue(app.menu.tiles)
        app.menu_action("right")
        self.assertEqual(app.menu.sel, 1)
        app.menu_action("down")
        self.assertEqual(app.menu.sel, 5)
        app.menu_action("left")
        self.assertEqual(app.menu.sel, 4)

    def test_this_game_tile_holds_favorite(self):
        """Layout "A" (2026-11-21): Favorite is on START > This game, the first tile with a game."""
        app = self.app
        app.mode = "home"
        app.enter_shelf(0)
        app.open_menu()
        self.assertEqual(app.menu.items[0].label, "This game")
        app.menu_action("right")              # tiles: moves, opens nothing
        self.assertEqual((app.menu.title, app.menu.sel), ("Main Menu", 1))
        app.menu_action("left")
        app.menu_action("a")
        self.assertEqual(app.menu.title, "This game")
        fav = app.menu.items[0]
        self.assertEqual(fav.label, "Favorite")
        before = fav.value
        app.menu_action("a")
        self.assertNotEqual(fav.value, before)

    def test_every_page_draws_in_the_new_look(self):
        from cartshelf import menu_look, menus
        app = self.app
        app.open_menu()
        c = app.canvas
        menu_look.draw(c, app.menu)
        for item in app.menu.items:
            if item.kind == "submenu":
                page = item.action().load()
                if page.preview:
                    continue
                self.assertFalse(getattr(page, "tiles", False))
                for sel in range(len(page.items)):
                    page.sel = sel
                    menu_look.draw(c, page)
        app.renderer.draw(c, app)             # through the renderer too

    def test_chosen_tile_is_cream(self):
        from cartshelf import menu_look
        app = self.app
        app.open_menu()
        app.renderer.draw(app.canvas, app)
        r = menu_look.tile_rect(0, 0)
        got = app.canvas.get_at((r.x + 12, r.bottom - 12))[:3]
        for a, b in zip(got, menu_look.CREAM):
            self.assertAlmostEqual(a, b, delta=6)


if __name__ == "__main__":
    unittest.main()
