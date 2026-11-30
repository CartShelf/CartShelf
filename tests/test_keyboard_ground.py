"""The on-screen keyboard stands in its page's place, on a plain ground with the page's name (owner's OK of the mock-up, 2026-11-23)."""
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

from cartshelf import menus, pointer, ui  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

GROUND = (2, 2, 4)


class Base(unittest.TestCase):
    def make(self, profile):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(pygame.quit)
        (Path(tmp.name) / "r" / "gba").mkdir(parents=True)
        (Path(tmp.name) / "r" / "gba" / "A.gba").write_bytes(b"x")
        app = App(load_config(str(Path(tmp.name, "r")), str(Path(tmp.name, "d")), dry_run=True, profile=profile), headless=True)
        app.cfg.animations = False
        return app

    def page(self, app):
        app.menu = menus.accounts(app).load()
        from cartshelf import art_menus          # (Download art's pages: not in the Android app, art_download.py)
        app.open_submenu(art_menus.screenscraper(app))
        app.render()
        return app.menu

    def words(self, app):
        said, real = [], ui.text
        with mock.patch.object(ui, "text", lambda size, t, col, *a: said.append(t) or real(size, t, col, *a)):
            app.render()
        return said

    def around(self, c):
        """The colours outside the keyboard's panel (and below the line with the page's name)."""
        w, h = c.get_size()
        edge = {tuple(c.get_at((x, y)))[:3] for x in (0, 3, w - 4, w - 1) for y in range(0, h, 7)}
        return edge | {tuple(c.get_at((x, y)))[:3] for y in (0, h - 2) for x in range(0, w, 7)}


class Keyboard(Base):
    def test_nothing_of_the_page_or_the_shelf_shows(self):
        for profile in ("rg34xx-sp", "pc"):
            app = self.make(profile)
            menu = self.page(app)
            with mock.patch.object(app.renderer, "_scene") as scene, mock.patch.object(app.renderer, "_menu") as drawn:
                app.open_keyboard("ScreenScraper user", "abc", lambda v: None)
                self.assertIn("Accounts  >  ScreenScraper", self.words(app))
                self.assertFalse(scene.called or drawn.called)
            self.assertEqual(self.around(app.canvas), {GROUND}, profile)
            if app.pointer is not None:                                    # only keys and the keyboard's own hints can be clicked
                self.assertEqual({k for _, k, _ in pointer._hits if k not in ("panel", "entry-key", "hint")}, set())
                self.assertEqual([a for _, k, a in pointer._hits if k == "hint"], ["A", "B", "Y", "X", "START", "SELECT"])
            app.entry.finish(False)
            app._entry_closed()
            app.render()
            self.assertIs(app.menu, menu)
            self.assertNotEqual(self.around(app.canvas), {GROUND})         # its page is back

    def test_a_keyboard_that_opens_by_itself(self):
        """Not by the menu's A (which forgets the still picture): after a job in the background, a second one ... (Android found it by reading)."""
        app = self.make("rg34xx-sp")
        menu = self.page(app)
        app.render()
        before = app.canvas.copy()
        app.open_keyboard("Password for Net", "", lambda v: None)
        app.render()
        first = app.canvas.copy()
        for _ in range(3):
            app.render()
        for p in ((30, 60), (360, 240), (690, 400)):                       # the panel, in every frame
            self.assertEqual(app.canvas.get_at(p), first.get_at(p), p)
        self.assertNotEqual(tuple(app.canvas.get_at((30, 400)))[:3], GROUND)
        app.entry = None
        app.render()
        app.render()
        self.assertIs(app.menu, menu)
        self.assertEqual([(x, y) for x in range(0, 720, 5) for y in range(0, 480, 5) if app.canvas.get_at((x, y)) != before.get_at((x, y))], [])

    def test_without_a_page_there_is_no_name(self):
        app = self.make("rg34xx-sp")
        app.open_keyboard("Somewhere", "", lambda v: None)
        self.assertFalse([w for w in self.words(app) if ">" in w])
        self.assertEqual(self.around(app.canvas), {GROUND})

    def test_a_long_name_stays_on_the_canvas(self):
        app = self.make("rg34xx-sp")
        app.menu = menus.Menu("A folder with a very long name " * 5, []).load()
        app.open_keyboard("Name", "", lambda v: None)
        app.render()
        self.assertEqual(self.around(app.canvas), {GROUND})

    def test_a_message_still_shows(self):
        app = self.make("rg34xx-sp")
        self.page(app)
        app.open_keyboard("ScreenScraper user", "", lambda v: None)
        app.notify("Saved", 5)
        with mock.patch.object(app.renderer, "_toast") as toast:
            app.render()
        self.assertTrue(toast.called)



class Mouse(Base):
    """The PC keyboard and a mouse (owner's pick A, 2026-11-30, review-keyboard-mouse-before-after.png): the bottom line is key hints, each
    one clickable; the side "back" button closes it without saving (it deleted a letter); the wheel does nothing (it moved the chosen key)."""

    def opened(self):
        app = self.make("pc")
        self.page(app)
        got = []
        app.open_keyboard("ScreenScraper user", "abc", got.append)
        app.render()
        return app, got

    def hint(self, app, key):
        return next(r for r, k, a in pointer._hits if k == "hint" and a == key)

    def click(self, app, pos, button=1):
        for kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            app.pointer.handle(app, pygame.event.Event(kind, pos=pos, button=button, touch=False))

    def test_the_hints_are_buttons(self):
        app, got = self.opened()
        self.click(app, self.hint(app, "B").center)                        # B Delete
        self.assertEqual(app.entry.value, "ab")
        app.render()
        self.click(app, self.hint(app, "START").center)                    # START Done
        self.assertIsNone(app.entry)
        self.assertEqual(got, ["ab"])

    def test_cancel_by_its_hint(self):
        app, got = self.opened()
        self.click(app, self.hint(app, "SELECT").center)
        self.assertIsNone(app.entry)
        self.assertEqual(got, [])

    def test_the_side_button_closes_without_saving(self):
        app, got = self.opened()
        self.click(app, (5, 5), button=6)
        self.assertIsNone(app.entry)
        self.assertEqual(got, [])

    def test_the_wheel_does_nothing(self):
        app, _ = self.opened()
        at = (app.entry.row, app.entry.col, app.entry.value)
        for y in (1, -1, -1):
            app.pointer.handle(app, pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=y, which=0, touch=False))
        self.assertEqual((app.entry.row, app.entry.col, app.entry.value), at)

    def test_the_handheld_keeps_its_line_of_words(self):
        app = self.make("rg34xx-sp")
        self.page(app)
        with mock.patch.object(type(app.renderer), "_keyboard_hints") as hints:
            app.open_keyboard("ScreenScraper user", "abc", lambda v: None)
            app.render()
        hints.assert_not_called()                                          # (its look is unchanged: no mouse there)


if __name__ == "__main__":
    unittest.main()
