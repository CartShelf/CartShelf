"""Mouse + touch through the real App (PC profile, headless): the drawing code's hit areas and pointer.py together.
Fake events only; nothing is launched (dry run)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import pointer  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402


class AppPointerTests(unittest.TestCase):
    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S)       # the PC profile sets its own canvas scale
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name) / "roms"
        (roms / "nes").mkdir(parents=True)
        for n in ("Alpha.nes", "Bravo.nes", "Charlie.nes", "Delta.nes", "Echo.nes"):
            (roms / "nes" / n).write_bytes(b"x")
        self.roms, self.data = roms, Path(tmp.name) / "data"
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()),
                  mock.patch("cartshelf.pc.steam.games", lambda *a: {}),
                  mock.patch("cartshelf.pc.epic.games", lambda *a: {}),
                  mock.patch("cartshelf.pc.minecraft.games", lambda *a: {}),
                  mock.patch.object(pygame.mouse, "set_visible")):
            p.start()
            self.addCleanup(p.stop)

    def app(self, profile="pc"):
        cfg = load_config(str(self.roms), str(self.data), dry_run=True, windowed=True, profile=profile)
        a = App(cfg, headless=True)
        self.addCleanup(pointer.enable, False)
        return a

    def frame(self, app, sec=0.6):
        t = 0.0
        while t < sec:
            app.update(1 / 60, 1000.0 + t)
            t += 1 / 60
        app.render()
        app.render()                      # the second frame's begin_frame makes the first one's hits current

    def hits(self, kind):
        return [(r, a) for r, k, a in pointer._shown if k == kind]

    def click(self, app, pos, button=1):
        for t in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            app.pointer.handle(app, pygame.event.Event(t, pos=pos, button=button, touch=False))

    def open_nes(self, app):
        ids = [s.id for s in app.shelves]
        app.home_i = ids.index("nes")
        app.home_cam = float(app.home_i)
        app.on_action("a")
        self.frame(app)

    def test_handheld_has_no_pointer(self):
        app = self.app("rg34xx-sp")
        self.assertIsNone(app.pointer)
        self.assertFalse(pointer.ACTIVE[0])
        app.render()
        self.assertEqual(pointer._hits, [])

    def test_click_a_cart_then_again_to_play(self):
        app = self.app()
        self.open_nes(app)
        carts = dict((a, r) for r, a in self.hits("item"))
        self.assertIn(1, carts)
        self.click(app, carts[1].center)
        self.assertEqual(app.index, 1)
        self.frame(app, 1.0)
        carts = dict((a, r) for r, a in self.hits("item"))
        self.click(app, carts[1].center)
        self.assertTrue(app.fx.get("insert", app.t) or app.pending or app.loading)

    def test_systems_page_click_and_wheel(self):
        app = self.app()
        self.frame(app)
        consoles = self.hits("item")
        self.assertGreaterEqual(len(consoles), 2)
        other = next(a for r, a in consoles if a != app.home_i)
        rect = next(r for r, a in consoles if a == other)
        self.click(app, rect.center)
        self.assertEqual(app.home_i, other)
        before = app.home_i
        app.pointer.handle(app, pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=1, which=0, touch=False))
        self.assertEqual(app.home_i, max(0, before - 1))

    def test_right_click_menu_tile_and_outside_closes(self):
        app = self.app()
        self.open_nes(app)
        self.click(app, (10, 10), button=3)
        self.assertIsNotNone(app.menu)
        self.frame(app, 0.2)
        tiles = self.hits("tile")
        self.assertGreaterEqual(len(tiles), 4)
        rect, i = tiles[1]
        self.click(app, rect.center)
        self.assertEqual(app.menu.title, app.menu.parent.items[i].label)   # opened the second tile's page
        self.frame(app, 0.2)
        self.assertTrue(self.hits("row"))
        self.click(app, (app.canvas.get_width() // 2, 30))            # the header: outside the list
        self.assertTrue(getattr(app.menu, "tiles", False))            # back on the tiles

    def test_hints_are_buttons(self):
        app = self.app()
        self.open_nes(app)
        hints = dict((a, r) for r, a in self.hits("hint"))
        self.assertIn("B", hints)
        self.click(app, hints["B"].center)
        self.assertEqual(app.mode, "home")

    def test_the_random_hint_of_the_systems_page(self):
        """Holding SELECT is Random there; a click on the hint is it at once (owner, 2026-11-25)."""
        app = self.app()
        self.frame(app)
        app.mode = "home"
        self.frame(app)
        with mock.patch.object(app, "random_game") as went:
            self.click(app, dict((a, r) for r, a in self.hits("hint"))["SELECT"].center)
            self.assertEqual(went.call_count, 1)
            app.open_menu()                                   # over it: the menu's own
            self.frame(app, 0.1)
            app.on_action("start")
            app.toast = None
            self.frame(app, 0.2)
            self.click(app, (4, app.canvas.get_height() // 2))         # the bare page: nothing
            self.assertEqual(went.call_count, 1)
        self.click(app, dict((a, r) for r, a in self.hits("hint"))["SELECT"].center)
        self.assertEqual(app.mode, "shelf")                   # for real: a game's shelf is open

    def test_a_tap_of_select_there_is_nothing_still(self):
        app = self.app()
        self.frame(app)
        app.mode = "home"
        with mock.patch.object(app, "random_game") as went:
            app.on_action("select")
            self.frame(app, 1.0)
        self.assertEqual((went.call_count, app.mode), (0, "home"))

    def test_the_shelfs_select_hint_is_the_favourite_still(self):
        app = self.app()
        self.open_nes(app)
        with mock.patch.object(app, "random_game") as went, mock.patch.object(app, "toggle_favorite") as fav:
            self.click(app, dict((a, r) for r, a in self.hits("hint"))["SELECT"].center)
        self.assertEqual((went.call_count, fav.call_count), (0, 1))

    def test_an_empty_library_says_so(self):
        app = self.app()
        self.frame(app)
        app.mode = "home"
        self.frame(app)
        for s in app.shelves:
            s.games = []
        self.click(app, dict((a, r) for r, a in self.hits("hint"))["SELECT"].center)
        self.assertEqual(app.mode, "home")
        self.assertIn("No games", app.toast[0])

    def test_desk_editor_drag_a_sticker(self):
        from cartshelf import desk
        app = self.app()
        app.desk = [desk.Placement("heart", 200, 200), desk.Placement("star5", 400, 200)]
        app.open_desk_editor()
        self.frame(app, 0.2)
        stickers = dict((a, r) for r, a in self.hits("sticker"))
        self.assertEqual(set(stickers), {0, 1})
        start = stickers[0].center
        ed = app.desk_editor
        app.pointer.handle(app, pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=start, button=1, touch=False))
        end = (start[0] + 150, start[1] + 60)                 # 100 x 40 desk units at scale 1.5
        app.pointer.handle(app, pygame.event.Event(pygame.MOUSEMOTION, pos=end, rel=(150, 60), buttons=(1, 0, 0),
                                                    touch=False))
        self.assertTrue(ed.held)
        app.pointer.handle(app, pygame.event.Event(pygame.MOUSEBUTTONUP, pos=end, button=1, touch=False))
        moved = next(p for p in ed.placements if p.sticker == "heart")
        self.assertEqual((moved.x, moved.y), (304, 240))     # 300 x 240, snapped to the 8-unit grid (37.5 -> 38)
        self.assertFalse(ed.held)
        self.assertTrue(ed.changed)
        star = next(p for p in ed.placements if p.sticker == "star5")
        self.assertEqual((star.x, star.y), (400, 200))       # the other one never moved

    def with_recents(self, app):
        keys = [g.key for g in app.library["nes"]]
        for k in reversed(keys):
            app.state.recents.insert(0, k) if hasattr(app.state.recents, "insert") else None
        app.build_shelves()
        return keys

    def test_no_recent_chip_and_no_clicks_while_rescanning(self):
        from cartshelf.app import ScanProgress
        app = self.app()
        self.with_recents(app)
        self.open_nes(app)
        place = self.hits("switcher-chip")[0][0].center
        app.scanning = ScanProgress()
        app.render()
        self.assertFalse([k for _, k, _ in pointer._hits if k == "switcher-chip"])     # not drawn
        self.click(app, place)
        self.assertIsNone(app.switcher)                                                # nor pressed where it was
        app.scanning = None
        self.frame(app)
        self.assertTrue(self.hits("switcher-chip"))

    def test_quick_switcher_chip_cards_wheel_drag_and_out(self):
        app = self.app()
        self.with_recents(app)
        self.open_nes(app)
        chip = self.hits("switcher-chip")
        self.assertEqual(len(chip), 1)                      # the "Recent" chip on a shelf (PC)
        self.click(app, chip[0][0].center)
        self.assertIsNotNone(app.switcher)
        self.frame(app, 0.3)
        self.assertFalse(self.hits("switcher-chip"))        # no chip while it's open
        cards = dict((a, r) for r, a in self.hits("switcher"))
        self.assertGreaterEqual(len(cards), 2)
        other = next(i for i in cards if i != app.switcher.index)
        self.click(app, cards[other].center)
        self.assertEqual(app.switcher.index, other)          # a click chooses
        before = app.switcher.index
        app.pointer.handle(app, pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=-1, which=0, touch=False))
        self.assertNotEqual(app.switcher.index, before)      # the wheel moves it
        self.frame(app, 0.3)
        cards = dict((a, r) for r, a in self.hits("switcher"))
        with mock.patch.object(app, "play_from_recents") as play:
            self.click(app, cards[app.switcher.index].center)  # the chosen one again: play it
        play.assert_called_once()
        self.assertIsNone(app.switcher)
        app.open_switcher()
        self.frame(app, 0.2)
        self.click(app, (5, 5))                               # outside the cards: close
        self.assertIsNone(app.switcher)

    def test_quick_switcher_hover_chooses_calmly_and_never_plays(self):
        app = self.app()
        self.with_recents(app)
        self.open_nes(app)
        app.open_switcher()
        self.frame(app, 0.3)
        cards = dict((a, r) for r, a in self.hits("switcher"))
        other = next(i for i in cards if i != app.switcher.index)
        move = lambda pos, t: app.pointer.handle(app, pygame.event.Event(   # noqa: E731
            pygame.MOUSEMOTION, pos=pos, rel=(5, 0), buttons=(0, 0, 0), touch=False), t)
        move(cards[other].center, 0.0)
        app.pointer.update(app, 0.1)
        self.assertNotEqual(app.switcher.index, other)       # not yet: passing across never jumps
        with mock.patch.object(app, "play_from_recents") as play:
            app.pointer.update(app, 0.4)
            self.assertEqual(app.switcher.index, other)      # rested 0.3 s: chosen
            app.pointer.update(app, 2.0)                     # still resting on the chosen card: never plays
        play.assert_not_called()
        self.assertIsNotNone(app.switcher)

    def test_quick_switcher_touch_edge_swipe_opens_it(self):
        app = self.app()
        self.with_recents(app)
        self.open_nes(app)
        w, h = app.canvas.get_size()
        for kind, y in ((pygame.FINGERDOWN, h - 5), (pygame.FINGERMOTION, h * 0.6), (pygame.FINGERUP, h * 0.6)):
            app.pointer.handle(app, pygame.event.Event(kind, x=0.5, y=y / h, dx=0, dy=0, finger_id=1, touch_id=1))
        self.assertIsNotNone(app.switcher)

    def test_window_scaled_clicks_land_on_the_canvas(self):
        app = self.app()
        self.open_nes(app)
        carts = dict((a, r) for r, a in self.hits("item"))
        cw, ch = app.canvas.get_size()
        app._shown = (100, 50, cw * 1.5, ch * 1.5)                     # as present() leaves it for a bigger window
        x, y = carts[1].center
        self.click(app, (100 + x * 1.5, 50 + y * 1.5))
        self.assertEqual(app.index, 1)


if __name__ == "__main__":
    unittest.main()
