"""PC: a right click on a cart opens its own menu as a card (game_card.py; owner's pick B, 2026-11-23). Headless, made-up games; no link is ever
opened and no file moved."""
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import game_card, hold_menu, launcher, pointer, systems  # noqa: E402
from cartshelf.library import LinkGame  # noqa: E402
from tests.still_clock import setUpModule, tearDownModule  # noqa: E402, F401 - pictures are compared

LONG = "A rather long title for a game to have on a shelf, part two"


class CardTests(unittest.TestCase):
    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S)
        self.addCleanup(pointer.enable, False)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        from cartshelf.pc import report_zip
        self.addCleanup(lambda: self.assertTrue(report_zip.wait(10.0)))   # (before the folder goes: a scan's report zip may still be being written)
        self.roms, self.data = Path(tmp.name, "roms"), Path(tmp.name, "data")
        (self.roms / "gba").mkdir(parents=True)
        for n in ("Aurora", "Comet", "Drift", LONG):
            (self.roms / "gba" / f"{n}.gba").write_bytes(b"x")
        self.steam = [LinkGame(next(s for s in systems.PC_SYSTEMS if s.id == "steam"), Path("C:/x"), t, None, f"steam:{i}", uri=f"steam://rungameid/{i}")
                      for i, t in ((1234, "Lantern Harbor"), (5678, "Tiny Comet"))]
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: {"steam"}),
                  mock.patch("cartshelf.pc.sources", lambda *a: [lambda: {"steam": list(self.steam)}]),
                  mock.patch("cartshelf.pc.esde_install", return_value=None),
                  mock.patch.object(launcher, "open_uri", side_effect=AssertionError("a link")),
                  mock.patch.object(launcher, "run", side_effect=AssertionError("a game")),
                  mock.patch.object(pygame.mouse, "set_visible")):
            p.start()
            self.addCleanup(p.stop)

    def make(self, profile="pc", sid="gba"):
        from cartshelf.app import App
        from cartshelf.config import load_config
        app = App(load_config(str(self.roms), str(self.data), False, True, 1, False, profile=profile), headless=True)
        app.cfg.animations = False
        app.start_launch = mock.Mock()
        self.go(app, sid)
        return app

    def go(self, app, sid):
        app.menu = None
        app.mode, app.home_i = "home", [s.id for s in app.shelves].index(sid)
        app.enter_shelf(app.home_i)
        app.fx.items.clear()
        app.set_index(0)
        app.cam, app.shelf_t, app.wake = 0.0, 1.0, None
        self.frame(app)

    def frame(self, app):
        app.render()
        app.render()

    def mouse(self, app, pos, button=1):
        for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            app.pointer.handle(app, pygame.event.Event(kind, pos=pos, button=button, touch=False), time.monotonic())

    def at(self, kind, arg):
        return next(r for r, k, a in pointer._hits if (k, a) == (kind, arg)).clip(pygame.Rect(0, 0, 1280, 720)).center

    def open(self, app, i=0):
        self.mouse(app, self.at("item", i), 3)
        self.frame(app)
        return [x.label for x in app.menu.items]

    def click(self, app, label):
        self.mouse(app, self.at("tile", [x.label for x in app.menu.items].index(label)))
        self.frame(app)

    # -- opening and closing ------------------------------------------------------------------------------------------------
    def test_on_a_cart_its_menu_elsewhere_start(self):
        app = self.make()
        rows = self.open(app)
        self.assertEqual(rows[:5], ["Play", "Favorite", "Sort", "Info", "Cart Editor"])
        self.assertEqual((app.menu.title, app.menu.card), (app.game.title, True))
        app.menu = None
        self.frame(app)
        self.open(app, 1)                                                # a neighbour: chosen, its own menu
        self.assertEqual((app.index, app.menu.title), (1, app.shelf.games[1].title))
        self.mouse(app, (5, 5), 3)                                       # again = START closes it, as a menu always
        self.assertIsNone(app.menu)
        self.frame(app)
        for at in ((640, 30), self.at("hint", "B")):                     # nothing there / a hint
            self.mouse(app, at, 3)
            self.assertEqual(app.menu.title, "Main Menu")
            app.menu = None
        app.mode = "home"
        self.frame(app)
        self.mouse(app, self.at("item", app.home_i), 3)                  # a console
        self.assertEqual(app.menu.title, "Main Menu")

    def test_closing(self):
        app = self.make()
        for close in (lambda: app.on_action("b"), lambda: app.on_action("start"), lambda: self.mouse(app, (20, 700)),
                      lambda: self.mouse(app, (300, 300))):              # (over a cart: closed, nothing chosen or played)
            self.open(app)
            close()
            self.assertIsNone(app.menu)
            self.assertEqual(app.index, 0)
            self.frame(app)
        self.open(app)
        r, _ = game_card.card_rect(app.canvas, app.menu)
        self.mouse(app, (r.x + 3, r.y + 3))                              # on the card, on nothing
        self.assertIsNotNone(app.menu)
        self.assertFalse(app.start_launch.called)

    def test_not_in_a_locked_kiosk_and_not_over_something(self):
        app = self.make()
        app.kiosk.can_lock = app.kiosk.enabled = True
        self.mouse(app, self.at("item", 0), 3)
        self.assertEqual(getattr(app.menu, "title", None), "Main Menu")
        self.assertFalse(getattr(app.menu, "card", False))
        app.kiosk.enabled, app.menu = False, None
        self.frame(app)
        at = self.at("item", 0)
        app.pending = (app.game, app.t + 9)
        self.mouse(app, at, 3)
        self.assertFalse(getattr(app.menu, "card", False))
        app.pending, app.menu = None, None
        from cartshelf.app import ScanProgress
        app.scanning = ScanProgress()
        self.mouse(app, at, 3)
        self.assertFalse(getattr(app.menu, "card", False))

    def test_other_builds_keep_start(self):
        app = self.make("rg34xx-sp")
        self.assertIsNone(app.pointer)
        p = pointer.Pointer()
        with mock.patch.object(app, "on_action") as act, mock.patch.object(pointer, "at", return_value=(None, "item", 0)):
            p._press(app, (10, 10), "mouse", 3, 0.0)                     # (Android with a mouse: also not "pc")
        act.assert_called_once_with("start")
        self.assertFalse(getattr(app.menu, "card", False))

    # -- the rows -----------------------------------------------------------------------------------------------------------
    def test_rows_act_on_that_game(self):
        app = self.make()
        self.open(app, 1)
        self.click(app, "Favorite")
        self.assertTrue(app.state.is_favorite(app.shelf.games[1].key))
        self.assertIsNotNone(app.menu)
        self.click(app, "Sort")
        self.assertEqual(app.menu.title, "Sort")
        app.on_action("b")
        self.assertTrue(app.menu.card)                                   # back on the card
        self.frame(app)
        self.click(app, "Play")
        self.assertIsNone(app.menu)
        self.assertEqual(app.start_launch.call_args[0][0].key, app.shelf.games[1].key)
        self.go(app, "gba")
        self.open(app)
        self.click(app, "Cart Editor")
        self.assertIsNotNone(app.studio)

    def test_favorite_off_on_the_favorites_shelf_plays_no_neighbour(self):
        app = self.make()
        for g in app.shelf.games[:2]:
            app.set_favorite(g, True)
        app.build_shelves()
        self.go(app, "favorites")
        self.open(app)
        self.click(app, "Favorite")
        self.assertIsNone(app.menu)
        self.assertFalse(app.start_launch.called)

    def test_leaving_rows_of_every_kind(self):
        app = self.make()
        self.assertEqual(self.open(app)[-1], "Move to Recycle Bin...")
        app.menu = None
        self.go(app, "steam")
        rows = self.open(app)
        self.assertEqual(rows[-1], "Uninstall in Steam...")
        self.assertNotIn("Move to Recycle Bin...", rows)
        self.click(app, "Uninstall in Steam...")
        self.assertEqual(app.menu.items[app.menu.sel].label, "Cancel")   # opens on Cancel; nothing is opened
        app.on_action("a")
        self.assertTrue(app.menu.card)
        from cartshelf.pc import custom
        prog = Path(self.roms, "Paint.exe")
        prog.write_bytes(b"x")
        custom.add_to_folder(app.cfg.data_dir, str(prog), None, "Mine", "Paint Planet")
        app.library.update(custom.games(app.cfg.data_dir))
        app.build_shelves()
        folder = next(s for s in app.shelves if s.id.startswith("folder-"))
        self.go(app, folder.id)
        rows = self.open(app)
        self.assertEqual(rows[-1], "Remove or uninstall...")
        self.assertIn("Folder", rows)                                  # (inline: None takes it out; owner's pick A, 2026-11-28)

    # -- keys, pads ---------------------------------------------------------------------------------------------------------
    def test_keys_move_in_two_columns(self):
        app = self.make()
        self.open(app)
        n = len(app.menu.items)
        for a, want in (("right", 1), ("down", 3), ("left", 2), ("up", 0), ("left", n - 1)):
            app.on_action(a)
            self.assertEqual(app.menu.sel, want, a)
        app.menu = None
        app.on_action("start")                                           # START's own grid still has four
        app.on_action("down")
        self.assertEqual(app.menu.sel, 4)

    def test_start_opens_where_it_was_not_in_the_card(self):
        app = self.make()
        self.open(app)
        app.on_action("down")
        app.on_action("b")
        app.on_action("start")
        self.assertEqual(app.menu.title, "Main Menu")

    # -- the picture --------------------------------------------------------------------------------------------------------
    def test_everything_is_inside(self):
        from cartshelf import menu_look as ml
        app = self.make()
        screen = app.canvas.get_rect()
        for i in range(4):
            for extra in (0, 3):
                self.go(app, "gba")
                self.open(app, 0 if i == 0 else 0)
                app.set_index(i)
                app.menu = hold_menu.game_menu(app, app.game)
                app.menu.card, app.menu.tiles, app.menu.cols = True, True, 2
                app.menu.items += [app.menu.items[-1]] * extra
                with mock.patch.object(ml, "wrap", side_effect=ml.wrap) as wrap:
                    self.frame(app)
                r, tall = game_card.card_rect(app.canvas, app.menu)
                tiles = [x for x, k, _ in pointer._hits if k == "tile"]
                self.assertEqual(len(tiles), len(app.menu.items))
                self.assertTrue(screen.contains(r) and all(r.contains(t) for t in tiles))
                self.assertFalse(any(a.colliderect(b) for j, a in enumerate(tiles) for b in tiles[:j]))
                self.assertTrue(wrap.called)
                app.menu = None

    def test_it_closes_without_a_trace(self):
        app = self.make()
        before = pygame.image.tobytes(app.canvas, "RGB")
        self.open(app)
        self.assertNotEqual(pygame.image.tobytes(app.canvas, "RGB"), before)
        app.on_action("b")
        self.frame(app)
        self.assertEqual(pygame.image.tobytes(app.canvas, "RGB"), before)


if __name__ == "__main__":
    unittest.main()
