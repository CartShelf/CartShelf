"""The one question page (owner, 2026-11-25): Cancel first and chosen, the doing button last and red; B, START and a click outside are Cancel. Fake presses only."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame  # noqa: E402

from cartshelf import backup, menu_look, menus, motion, pointer, rom_setup  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402
from cartshelf.menus import Item, Menu  # noqa: E402


class Base(unittest.TestCase):
    profile = "pc"

    def setUp(self):
        from cartshelf import scale
        self.addCleanup(scale.set_scale, scale.S, scale.ART)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        roms = Path(tmp.name) / "roms"
        (roms / "nes").mkdir(parents=True)
        (roms / "nes" / "Alpha.nes").write_bytes(b"x")
        self.clock = 1000.0
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", return_value=[]),
                  mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch.object(pygame.mouse, "set_visible"),
                  mock.patch.object(motion, "now", lambda: self.clock)):
            p.start()
            self.addCleanup(p.stop)
        self.a = App(load_config(str(roms), str(Path(tmp.name) / "data"), dry_run=True, windowed=True, profile=self.profile), headless=True)
        self.a.cfg.animations = False
        self.addCleanup(menus.KIOSK.__setitem__, 0, None)
        self.addCleanup(pointer.enable, False)
        self.done = mock.Mock()

    def ask(self, words=("It goes.",), do="Delete it", title="Delete Puzzles?"):
        self.parent = Menu("Page", [Item("Row", action=lambda: None)]).load()
        self.a.menu = self.parent
        self.a.open_submenu(menus.ask_first(self.a, title, words, do, self.done))
        self.a.render()
        self.a.render()
        return self.a.menu

    def buttons(self):
        return {a: r for r, k, a in pointer._shown if k == "row"}

    def click(self, pos, button=1):
        for t in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP):
            self.a.pointer.handle(self.a, pygame.event.Event(t, pos=pos, button=button, touch=False))


class Keys:
    def test_cancel_is_chosen_and_everything_else_is_cancel(self):
        for key, after in (("a", "Page"), ("b", "Page"), ("start", None)):
            m = self.ask()
            self.assertEqual((m.sel, [i.label for i in m.items]), (0, ["Cancel", "Delete it"]))
            self.a.on_action(key)
            self.assertEqual(self.a.menu.title if self.a.menu else None, after, key)
        self.done.assert_not_called()

    def test_the_doing_button(self):
        m = self.ask()
        for key in ("down", "down", "up", "up", "down"):
            self.a.on_action(key)
        self.assertEqual(m.sel, 1)
        self.a.on_action("left")
        self.a.on_action("right")
        self.done.assert_not_called()
        self.clock += 1
        self.a.on_action("a")
        self.done.assert_called_once()

    def test_not_at_once(self):
        """A button pressed twice, the second click of a double click."""
        m = self.ask()
        self.a.on_action("down")
        self.clock += menus.ASK_REST - 0.05
        self.a.on_action("a")
        self.assertIs(self.a.menu, m)
        self.done.assert_not_called()
        self.clock += 0.1
        self.a.on_action("a")
        self.done.assert_called_once()

    def test_long_words_stay_clear_of_the_buttons(self):
        for words in (("Short.",), ("A sentence that is quite long and goes over the line to the next one. " * 3,) * 3):
            m = self.ask(words, do="A doing button with far too many words on it to fit in its place", title="Delete " + "Very Long Name " * 6 + "?")
            c = self.a.canvas
            said = [ln for w in m.paragraph for ln in menu_look.wrap(w, menu_look.font(menu_look.Px(20)), c.get_width() - menu_look.Px(180), 3)][:5]
            low = menu_look.Px(menu_look.ASK_TOP) + len(said) * menu_look.Px(28)
            y = max(menu_look.Px(258), low + menu_look.Px(44))
            self.assertLess(low, y - menu_look.Px(menu_look.ASK_H) // 2)
            self.assertLess(y + menu_look.Px(menu_look.ASK_PITCH) + menu_look.Px(menu_look.ASK_H) // 2, menu_look.Px(menu_look.HELP_Y) - menu_look.Px(8))


class OnThePc(Keys, Base):
    def test_the_mouse(self):
        m = self.ask()
        self.assertEqual(sorted(self.buttons()), [0, 1])
        self.a.pointer.handle(self.a, pygame.event.Event(pygame.MOUSEMOTION, pos=self.buttons()[1].center, rel=(1, 1), buttons=(0, 0, 0), touch=False))
        self.assertEqual(m.sel, 1)
        self.click(self.buttons()[1].center)                                # at once: a double click's second one
        self.done.assert_not_called()
        self.clock += 1
        self.click(self.buttons()[1].center)
        self.done.assert_called_once()
        self.ask()
        self.click(self.buttons()[0].center)
        self.assertIs(self.a.menu, self.parent)
        self.ask()
        self.click((10, self.a.canvas.get_height() // 2))                    # outside
        self.assertIs(self.a.menu, self.parent)
        self.ask()
        self.click(self.buttons()[1].center, 3)                             # a right click closes
        self.assertIsNone(self.a.menu)
        self.done.assert_called_once()

    def test_the_hints_are_buttons(self):
        self.ask()
        hints = {a: r for r, k, a in pointer._shown if k == "hint"}
        self.click(hints["B"].center)
        self.assertIs(self.a.menu, self.parent)

    def test_a_finger(self):
        self.ask()
        w, h = self.a.canvas.get_size()
        self.clock += 1
        for i, times in ((0, 0), (1, 1)):
            if i:
                self.ask()
                self.clock += 1
            r = self.buttons()[i]
            for t in (pygame.FINGERDOWN, pygame.FINGERUP):
                self.a.pointer.handle(self.a, pygame.event.Event(t, x=r.centerx / w, y=r.centery / h, dx=0, dy=0, finger_id=1, touch_id=1))
            self.assertEqual(self.done.call_count, times)

    def test_reset_to_classic(self):
        th = self.a.theme
        th.apply_preset("desk")
        th.preset = "custom"
        self.a.menu = menus.theme_menu(self.a).load()
        self.a.menu.sel = next(i for i, it in enumerate(self.a.menu.items) if it.label == "Reset to Classic")
        self.a.on_action("a")
        self.assertEqual((self.a.menu.title, th.preset), ("Back to the Classic theme?", "custom"))
        self.a.on_action("a")
        self.assertEqual((self.a.menu.title, th.preset), ("Theme", "custom"))
        self.a.on_action("a")
        self.a.on_action("down")
        self.clock += 1
        self.a.on_action("a")
        self.assertEqual((self.a.menu.title, th.preset), ("Theme", "classic"))

    def test_steams_uninstall_and_a_programs_removal(self):
        from cartshelf.pc import custom_menus, uninstall
        game = SimpleNamespace(title="Moss Lantern", key="steam:1", system=SimpleNamespace(id="steam"))
        self.a.menu = self.parent = Menu("This game", [Item("Row")]).load()
        with mock.patch.object(uninstall, "_open") as opened, mock.patch.object(uninstall, "appid_of", return_value="1"), \
                mock.patch.object(uninstall, "manifest", return_value=None), mock.patch.object(uninstall, "_allowed", return_value=True), \
                mock.patch.object(uninstall, "watch"):
            self.a.open_submenu(uninstall.steam_page(self.a, game))
            self.a.on_action("a")
            opened.assert_not_called()
            self.assertIs(self.a.menu, self.parent)
            self.a.open_submenu(uninstall.steam_page(self.a, game))
            self.a.on_action("down")
            self.clock += 1
            self.a.on_action("a")
            opened.assert_called_once()
        gone = mock.Mock()
        self.a.menu = self.parent
        self.a.open_submenu(custom_menus._confirm(self.a, "Remove Pinecone Paint?", "It leaves CartShelf.", "Remove it", gone))
        self.a.on_action("down")
        self.clock += 1
        self.a.on_action("a")
        gone.assert_called_once()
        self.assertIsNone(self.a.menu)


class OnTheHandheld(Keys, Base):
    profile = "rg34xx-sp"

    def test_moonlight(self):
        from cartshelf import moonlight_menus
        with mock.patch.object(moonlight_menus, "_remove") as gone:
            m = moonlight_menus.page(self.a).load()
            self.a.menu = m
            m.sel = next(i for i, it in enumerate(m.items) if it.label == "Remove Moonlight")
            self.a.on_action("a")
            self.a.on_action("a")
            gone.assert_not_called()
            self.assertIs(self.a.menu, m)
            self.a.on_action("a")
            self.a.on_action("down")
            self.clock += 1
            self.a.on_action("a")
            gone.assert_called_once()
            self.assertIs(self.a.menu, m)


class Restore(Base):
    """System > Backup & restore: the card before a backup is put back has the same two buttons."""

    def setUp(self):
        super().setUp()
        plan = {"created": 1_700_000_000.0, "items": [("config.json", "replace"), ("theme.json", "same")]}
        self.back = mock.Mock(return_value=SimpleNamespace(summary="Put back"))
        for p in (mock.patch.object(backup, "list_backups", lambda d: [(Path("retroshelf-backup.zip"), 1_700_000_000.0, 2048)]),  # RENAME-STEP2
                  mock.patch.object(backup, "plan_restore", lambda z, d: plan), mock.patch.object(backup, "restore", self.back),
                  mock.patch.object(self.a, "reload_settings"), mock.patch.object(backup, "_when", lambda t: "yesterday")):
            p.start()
            self.addCleanup(p.stop)

    def card(self):
        self.a.page = None
        self.a.open_backup()
        self.a.on_action("down")
        self.a.on_action("a")
        self.a.render()
        self.a.render()

    def test_a_again_is_cancel(self):
        self.card()
        self.a.on_action("a")
        self.a.on_action("b")                       # the list is left: the card was closed
        self.assertIsNone(self.a.page)
        self.back.assert_not_called()

    def test_restore(self):
        self.card()
        self.a.on_action("right")
        self.a.on_action("a")                       # not at once
        self.back.assert_not_called()
        self.clock += 1
        self.a.on_action("a")
        self.back.assert_called_once()

    def test_the_mouse(self):
        for i, times in ((0, 0), (1, 1)):
            self.card()
            self.clock += 1
            spots = sorted((r.x, r.center) for r, k, _ in (pointer._shown or pointer._hits) if k == "press")
            self.assertEqual(len(spots), 2)
            self.click(spots[i][1])
            self.assertEqual(self.back.call_count, times)
            self.a.render()


del Base, Keys

if __name__ == "__main__":
    unittest.main()
