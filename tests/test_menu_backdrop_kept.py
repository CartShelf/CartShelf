"""The START menu's dimmed backdrop is kept between openings (SP perf.log 2026-11-27: every opening's first frame drew 3.4 screens, 81-94 ms
against 45 for the next frames): the same pixels as one made afresh, and made again when what it shows changes (stickers, scene, theme)."""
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


class Kept(unittest.TestCase):
    SCENE = "wall"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        base = Path(tmp.name)
        for sid, name in (("gba", "Amber.gba"), ("gb", "Birch.gb")):
            (base / "roms" / sid).mkdir(parents=True)
            (base / "roms" / sid / name).write_bytes(b"x")
        data = base / "data"
        data.mkdir()
        (data / "theme.json").write_text(json.dumps({"scene": self.SCENE}), encoding="utf-8")
        from cartshelf.app import App
        from cartshelf.config import load_config
        cfg = load_config(str(base / "roms"), str(data), dry_run=True, windowed=True, scale=1)
        cfg.fullscreen = False
        self.app = App(cfg, headless=True)
        self.app.cfg.animations = False
        self.app.mode = "home"
        for _ in range(3):
            self.app.render()

    def opened(self, fresh=False) -> bytes:
        app = self.app
        app.menu = None
        app.renderer._backdrop = None
        app.render()
        if fresh:
            app.renderer._backdrop_kept = None
        app.open_menu()
        app.render()
        return pygame.image.tobytes(app.canvas, "RGB") if hasattr(pygame.image, "tobytes") else pygame.image.tostring(app.canvas, "RGB")

    def test_kept_is_the_same_picture(self):
        made = self.opened()
        kept = self.renderer_kept()
        self.assertIsNotNone(kept)
        self.assertEqual(self.opened(), made)                        # from the kept one
        self.assertIs(self.renderer_kept()[2], kept[2])              # (it was used, not made again)
        self.assertEqual(self.opened(fresh=True), made)              # and made afresh again: still the same

    def test_its_own_copy_each_time(self):
        self.opened()
        self.opened()
        r = self.app.renderer
        self.assertIsNot(r._backdrop, r._backdrop_kept[2])            # _panel paints into _backdrop: never into the kept one

    def test_made_again_when_the_stickers_change(self):
        app = self.app
        if not app.desk:
            self.skipTest("no stickers on this scene")
        self.opened()
        before = self.renderer_kept()[2]
        app.desk[0].x += 40
        after = self.opened()
        self.assertIsNot(self.renderer_kept()[2], before)
        self.assertEqual(after, self.opened(fresh=True))             # the moved sticker is in it

    def test_made_again_after_a_theme_change(self):
        self.opened()
        before = self.renderer_kept()[2]
        self.app.renderer.reset_theme()
        self.opened()
        self.assertIsNot(self.renderer_kept()[2], before)

    def test_made_at_rest_is_the_same_picture_and_used(self):
        """Beta speed fix (2026-12-06): App.step makes it once a still screen has rested 1 s (warm_backdrop)."""
        made = self.opened(fresh=True)
        app, r = self.app, self.app.renderer
        app.menu = None
        r._backdrop = r._backdrop_kept = None
        app.render()
        rest = (1.0, "cart bob")
        r.warm_backdrop(app, rest)
        warm = r._backdrop_kept
        if self.SCENE == "shelf":                                    # a background per shelf: never made at rest
            self.assertIsNone(warm)
            return
        self.assertIsNotNone(warm)
        r._backdrop_kept = None
        r.warm_backdrop(app, rest)                                   # once per rest
        self.assertIsNone(r._backdrop_kept)
        r._backdrop_kept = warm
        r.warm_backdrop(app, (2.0, "cart bob"))                      # a new rest, but the kept one fits: kept as is
        self.assertIs(r._backdrop_kept, warm)
        app.open_menu()
        app.render()
        self.assertEqual(pygame.image.tobytes(app.canvas, "RGB"), made)
        self.assertIs(r._backdrop_kept[2], warm[2])                  # the menu's first frame used it

    def test_browsing_makes_it_at_rest_once_not_at_every_rest(self):
        """Manager, 2026-12-06: a build in every rest would be the first-press lag the fix is for. Resting on the Systems
        page and on each shelf in turn: one build on the shared wall / desk, none on per-shelf backgrounds."""
        from unittest import mock
        app, r = self.app, self.app.renderer
        r._backdrop_kept = None
        built = []
        real = r._dim_backdrop
        with mock.patch.object(r, "_dim_backdrop", side_effect=lambda *a: built.append(1) or real(*a)):
            for i, (mode, k) in enumerate([("home", 0), ("shelf", 0), ("shelf", 1), ("home", 0), ("shelf", 0)] * 2):
                app.mode = mode
                if mode == "shelf":
                    app.shelf_i = k % len(app.shelves)
                app.render()
                r.warm_backdrop(app, (float(i), None))
        self.assertEqual(len(built), 0 if self.SCENE == "shelf" else 1)

    def test_not_made_at_rest_behind_a_menu(self):
        app, r = self.app, self.app.renderer
        app.open_menu()
        r._backdrop_kept = None
        r.warm_backdrop(app, (1.0, None))
        self.assertIsNone(r._backdrop_kept)

    def test_app_makes_it_a_second_after_the_last_press(self):
        """SP 2026-12-06: never made when keyed on redraw's rest (a status redraw every second on Systems, the cart's bob on a
        shelf: no skipped frame for 1 s). Keyed on the last press: drawn or skipped frame alike, never while moving or behind a menu."""
        from unittest import mock
        app, r = self.app, self.app.renderer
        app.menu = None
        for mode in ("home", "shelf"):
            app.mode = mode
            for why in (None, "cart bob", "state:status"):
                with mock.patch.object(app.redraw, "plan", return_value=why), mock.patch.object(r, "warm_backdrop") as warm:
                    app.saver.last_input = app.saver.clock()              # just pressed
                    app.step()
                    warm.assert_not_called()
                    app.saver.last_input = app.saver.clock() - 1.5        # 1.5 s since
                    app.step()
                    warm.assert_called_once_with(app, app.saver.last_input)
                    with mock.patch.object(type(app), "animating", new_callable=mock.PropertyMock, return_value=True):
                        app.step()                                        # moving: never
                    app.open_menu()
                    app.step()                                            # behind a menu: never
                    app.menu = None
                    self.assertEqual(warm.call_count, 1)

    def test_made_once_per_quiet_spell(self):
        app, r = self.app, self.app.renderer
        app.menu, app.mode = None, "home"
        app.render()
        r._backdrop_kept = None
        app.saver.last_input = app.saver.clock() - 1.5
        app.step()
        first = r._backdrop_kept
        if self.SCENE == "shelf":
            self.assertIsNone(first)
            return
        self.assertIsNotNone(first)
        for _ in range(5):
            app.step()                                                    # the same spell: the kept one fits, kept as is
        self.assertIs(r._backdrop_kept, first)

    def renderer_kept(self):
        return self.app.renderer._backdrop_kept


class KeptOnTheDesk(Kept):
    SCENE = "desk"


class KeptOnTheShelf(Kept):
    SCENE = "shelf"


if __name__ == "__main__":
    unittest.main()
