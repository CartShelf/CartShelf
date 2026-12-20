"""This game / This system as regular CartShelf pages (game_pages.py, owner 2026-12-19: "Make it look regular. Redo it all."): rows
Settings / Controls / Shortcuts on This game, a "Change for" row on each, ports = Controls only, Shortcuts only for RetroArch and
DraStic, MENU + a button (never MENU itself), the Game Boy colour rows back, the small window naming the game."""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import game_pages as gp, menu_look, menus, shortcuts  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

GAMES = {"nes": "Alpha.nes", "psx": "Beta.cue", "nds": "Gamma.nds", "ports": "Delta.sh", "n64": "Eta.z64",
         "psp": "Theta.iso", "pico8": "Iota.p8", "gb": "Kappa.gb"}


class PagesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        for sid, name in GAMES.items():
            (roms / sid).mkdir(parents=True)
            (roms / sid / name).write_text("#!/bin/sh\n" if sid == "ports" else "x")
        cfg = load_config(str(roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        self.app = App(cfg, headless=True)
        self.app.mode = "home"

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def open(self, sid, row=None):
        """START > This game (> row)."""
        app = self.app
        app.enter_shelf([s.id for s in app.shelves].index(sid))
        game = app.game
        app.menu = None
        app.open_submenu(gp.this_game(app, game))
        if row is not None:
            app.menu.sel = self.labels().index(row)
            app.on_action("a")
            self.assertEqual(app.menu.title, row)
        return game

    def labels(self):
        return [i.label for i in self.app.menu.items]

    def conf(self):
        return self.app.device.conf

    def test_this_game_rows(self):
        want = {"nes": ["Settings", "Controls", "Shortcuts"], "psx": ["Settings", "Controls", "Shortcuts"],
                "nds": ["Settings", "Controls", "Shortcuts"], "ports": ["Controls"], "pico8": ["Settings", "Controls"]}
        for sid, rows in want.items():
            self.open(sid)
            got = [lb for lb in self.labels() if lb in ("Settings", "Controls", "Shortcuts")]
            self.assertEqual(got, rows, sid)
            self.assertNotIn("Emulator", self.labels())                 # (on Settings now)
            self.assertLessEqual(len(self.labels()), 8, sid)
            self.assertFalse(getattr(self.app.menu, "panel", False))     # never the in-game look on the shelf
            self.assertIsNotNone(getattr(self.app.menu, "about", None))

    def test_settings_rows(self):
        self.open("nes", "Settings")
        self.assertEqual(self.labels(), ["Change for", "Emulator", "Aspect ratio", "Integer scaling", "Smooth picture",
                                         "Shader", "Rewind", "Resume prompt"])
        common = ["Change for", "Emulator", "Aspect ratio", "Integer scaling", "Smooth picture", "Shader"]
        want = {
            "psx": common + ["Resume prompt", "Controller", "Multitap", "Sharper 3D", "Frame skip"],
            "n64": common + ["Resume prompt", "Controller Pak", "Resolution", "Textures", "Frame rate"],
            "nds": ["Change for", "Emulator", "Sharper 3D", "Threaded 3D", "Frame skip"],
            "psp": ["Change for", "Emulator", "Aspect ratio", "Resolution", "Frame skip", "Auto frame skip", "Textures"],
            "pico8": ["Change for", "Emulator"]}
        for sid, rows in want.items():
            self.open(sid, "Settings")
            self.assertEqual(self.labels(), rows, sid)

    def test_game_boy_colours_back(self):
        self.open("gb", "Settings")
        self.assertNotIn("Colours", self.labels())                     # this game: Knulli's GB palette is the system's
        self.app.menu.sel = 0
        self.app.on_action("right")                                     # Change for -> every Game Boy game
        self.assertIn("Colours", self.labels())
        self.assertEqual(self.labels().index("Colours"), self.labels().index("Shader") + 1)
        for sid, row in (("gb", "Colours"), ("gbc", "LCD colours"), ("gba", "LCD colours")):
            page = gp.system_page(self.app, sid)
            labels = [i.label for i in page.items]
            self.assertIn(row, labels, sid)
            self.assertEqual(labels[-2:], ["Controls", "Shortcuts"], sid)

    def test_emulator_row_per_game(self):
        game = self.open("psx", "Settings")
        self.app.menu.sel = self.labels().index("Controller")
        self.app.on_action("right")
        self.app.on_action("right")
        self.assertEqual(self.conf().get(menus.game_key(game, "controller1_pcsx")), "517")
        self.assertFalse(self.conf().get("psx.controller1_pcsx"))

    def test_change_for_sets_the_game_or_the_system(self):
        game = self.open("nes", "Settings")
        parent = self.app.menu.parent
        self.app.menu.sel = self.labels().index("Integer scaling")
        self.app.on_action("right")
        key = menus.game_key(game, "integerscale")
        self.assertTrue(self.conf().get(key), key)
        self.assertFalse(self.conf().get("nes.integerscale"))
        self.app.menu.sel = 0
        self.app.on_action("right")
        self.assertEqual(self.app.menu.ctx.scope, "system")
        self.assertIs(self.app.menu.parent, parent)                     # B still goes back to This game
        self.app.menu.sel = self.labels().index("Smooth picture")
        self.app.on_action("right")
        self.assertTrue(self.conf().get("nes.smooth"))
        self.assertFalse(self.conf().get(menus.game_key(game, "smooth")))
        self.app.on_action("b")
        self.assertEqual(self.app.menu.title, "This game")

    def test_controls_rows(self):
        from cartshelf.ingame import controls
        game = self.open("nes", "Controls")
        self.assertEqual(self.labels(), ["Change for", "A", "B", "X", "Y", "L1", "R1", "L2", "R2", "Select", "Start",
                                         "Reset to default"])
        self.app.menu.sel = 1
        self.app.on_action("right")                                     # A acts as B, this game only
        store = controls.load(self.app.cfg.data_dir)
        self.assertEqual(store["games"].get(game.key), {"A": "B"})
        self.app.menu.sel = self.labels().index("Reset to default")
        self.app.on_action("a")
        self.assertFalse(controls.load(self.app.cfg.data_dir)["games"].get(game.key))

    def shortcuts_on(self, sid="nes"):
        game = self.open(sid, "Shortcuts")
        self.app.menu.sel = self.labels().index("Rewind")
        self.app.on_action("a")
        self.assertEqual(self.app.menu.ctx.capture, "rewind")
        return game

    def test_shortcut_needs_menu_held(self):
        game = self.shortcuts_on()
        self.app.on_action("l2")
        self.assertEqual(shortcuts.effective(self.conf(), "game", game, "nes")["rewind"], "left")
        self.app.input.down.add("menu")
        self.app.on_action("l2")
        self.app.input.down.discard("menu")
        self.assertIsNone(self.app.menu.ctx.capture)
        self.assertEqual(shortcuts.effective(self.conf(), "game", game, "nes")["rewind"], "l2")
        self.assertEqual(self.conf().get(f'nes["{Path(game.path).name}"].hotkey_left'), "l2")
        self.assertFalse(self.conf().get("nes.hotkey_left"))
        row = self.app.menu.items[self.labels().index("Rewind")]
        self.assertEqual(row.right, "MENU + L2")

    def test_ds_shortcuts_in_drastic_cfg(self):
        from cartshelf import drastic_keys as dk
        cfg = Path(self.tmp.name) / "drastic.cfg"
        shutil.copy(Path(__file__).resolve().parent / "data" / "drastic-sp4.cfg", cfg)
        with mock.patch.object(dk, "CFG", cfg), mock.patch.object(dk, "drastic_running", lambda: False):
            self.open("nds", "Shortcuts")
            self.assertEqual(self.labels(), [w for _, w, _ in dk.ROWS] + ["Reset to default"])
            self.app.menu.sel = self.labels().index("Touch cursor on D-pad")
            self.app.on_action("a")
            self.app.input.down.add("menu")
            self.app.on_action("select")
            self.app.input.down.discard("menu")
            self.assertIsNone(self.app.menu.ctx.capture)
            self.assertEqual(dk.buttons(dk.read(cfg))["cursor"], "select")
            self.app.menu.sel = self.labels().index("Save state")
            self.app.on_action("a")
            self.app.input.down.add("menu")
            self.app.on_action("x")
            self.app.input.down.discard("menu")
            self.assertEqual(dk.buttons(dk.read(cfg))["save"], "y")
            self.app.render()

    def test_b_alone_gives_up_and_menu_is_never_a_button(self):
        game = self.shortcuts_on()
        self.app.input.down.add("menu")
        self.app.on_action("menu")
        self.assertEqual(self.app.menu.ctx.capture, "rewind")
        self.app.input.down.discard("menu")
        self.app.on_action("b")
        self.assertIsNone(self.app.menu.ctx.capture)
        self.assertEqual(self.app.menu.title, "Shortcuts")              # B gave up the wait, the page stays
        self.assertEqual(shortcuts.effective(self.conf(), "game", game, "nes")["rewind"], "left")

    def test_no_hold_menu_overlay_while_capturing(self):
        self.shortcuts_on()
        self.app.input.down.add("menu")
        self.app.menu_held.update(self.app, 0.0)
        self.app.menu_held.update(self.app, 5.0)
        self.assertEqual(self.app.menu_held.stage(5.0), "")
        self.app.input.down.discard("menu")

    def test_slot_takes_a_pair(self):
        game = self.open("nes", "Shortcuts")
        self.app.menu.sel = self.labels().index("Change slot")
        self.app.on_action("a")
        self.app.input.down.add("menu")
        self.app.on_action("a")
        self.assertEqual(self.app.menu.ctx.capture, "slot")
        self.app.on_action("l")
        self.app.input.down.discard("menu")
        now = shortcuts.effective(self.conf(), "game", game, "nes")
        self.assertEqual((now["state_slot_increase"], now["state_slot_decrease"]), ("pageup", "pagedown"))

    def test_this_system_and_per_system(self):
        from cartshelf.systems import BY_ID
        page = gp.this_system(self.app, BY_ID["nes"])
        labels = [i.label for i in page.items]
        self.assertEqual(labels[-4:], ["Settings", "Controls", "Shortcuts", "Hide this system"])
        page = gp.system_page(self.app, "nes")
        labels = [i.label for i in page.items]
        self.assertNotIn("Change for", labels)
        self.assertEqual(page.title, BY_ID["nes"].name)

    def test_status_badges_never_cover_the_window(self):
        from cartshelf.ui import Renderer
        game = self.open("nes")
        self.assertTrue(Renderer._status_low(self.app))                 # the >_ chip / amber pill go bottom right here
        self.app.menu.sel = self.labels().index("Settings")
        self.app.on_action("a")
        self.app.menu.sel = self.labels().index("Emulator")
        self.app.on_action("a")
        self.assertIsNotNone(getattr(self.app.menu, "about", None))     # pages under This game show the game too
        self.assertEqual(self.app.menu.about()[1], game.title)
        self.app.menu = None
        self.assertFalse(Renderer._status_low(self.app))

    def test_every_page_draws_in_both_corners(self):
        for corner in ("left", "right"):
            with mock.patch.object(menu_look, "ABOUT_CORNER", [corner]):
                for sid in GAMES:
                    self.open(sid)
                    self.app.render()
                    for row in ("Settings", "Controls", "Shortcuts"):
                        if row in self.labels():
                            self.app.menu.sel = self.labels().index(row)
                            self.app.on_action("a")
                            self.app.render()
                            self.app.on_action("b")


if __name__ == "__main__":
    unittest.main()
