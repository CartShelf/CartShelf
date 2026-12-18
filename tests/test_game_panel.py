"""This game / a system's panel (game_panel.py, owner 2026-12-18: one page, tabs This game | Settings | Controls | Shortcuts and
a "Change for" row; ports = This game + Controls only; Shortcuts only for RetroArch; MENU + a button, never MENU itself)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import game_panel as gp, menus, shortcuts  # noqa: E402
from cartshelf.app import App  # noqa: E402
from cartshelf.config import load_config  # noqa: E402

GAMES = {"nes": "Alpha.nes", "psx": "Beta.cue", "nds": "Gamma.nds", "ports": "Delta.sh", "n64": "Eta.z64",
         "psp": "Theta.iso", "pico8": "Iota.p8"}


class PanelTests(unittest.TestCase):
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

    def open(self, sid, tab=gp.TAB_GAME):
        app = self.app
        app.enter_shelf([s.id for s in app.shelves].index(sid))
        game = app.game
        app.menu = gp.open_game(app, game, tab)
        return game

    def labels(self):
        return [i.label for i in self.app.menu.items]

    def conf(self):
        return self.app.device.conf

    def test_tabs_per_system(self):
        want = {"nes": ["This game", "Settings", "Controls", "Shortcuts"],
                "psx": ["This game", "Settings", "Controls", "Shortcuts"],
                "nds": ["This game", "Settings", "Controls", "Shortcuts"],  # DraStic's own MENU-combos (drastic_keys)
                "ports": ["This game", "Controls"]}                     # owner: ports show Controls only
        for sid, tabs in want.items():
            self.open(sid)
            self.assertEqual(self.app.menu.ptabs, tabs, sid)

    def test_settings_rows(self):
        self.open("nes", gp.TAB_SET)
        self.assertEqual(self.labels(), ["Change for", "Emulator", "Aspect ratio", "Integer scaling", "Smooth picture",
                                         "Shader", "Rewind", "Resume prompt"])
        common = ["Change for", "Emulator", "Aspect ratio", "Integer scaling", "Smooth picture", "Shader"]
        want = {   # Rewind hidden where Knulli never rewinds; each emulator's own rows; no rows that do nothing
            "psx": common + ["Resume prompt", "Controller", "Multitap", "Sharper 3D", "Frame skip"],
            "n64": common + ["Resume prompt", "Controller Pak", "Resolution", "Textures", "Frame rate"],
            "nds": ["Change for", "Emulator", "Sharper 3D", "Threaded 3D", "Frame skip"],
            "psp": ["Change for", "Emulator", "Aspect ratio", "Resolution", "Frame skip", "Auto frame skip", "Textures"],
            "pico8": ["Change for", "Emulator"]}
        for sid, rows in want.items():
            self.open(sid, gp.TAB_SET)
            self.assertEqual(self.labels(), rows, sid)

    def test_emulator_row_per_game(self):
        game = self.open("psx", gp.TAB_SET)
        self.app.menu.sel = self.labels().index("Controller")
        self.app.on_action("right")
        self.app.on_action("right")
        self.assertEqual(self.conf().get(menus.game_key(game, "controller1_pcsx")), "517")    # DualShock, this game only
        self.assertFalse(self.conf().get("psx.controller1_pcsx"))

    def test_l1_r1_walk_the_tabs(self):
        self.open("nes")
        seen = [self.app.menu.ptabs[self.app.menu.ptab]]
        for _ in range(4):
            self.app.on_action("r")
            seen.append(self.app.menu.ptabs[self.app.menu.ptab])
        self.assertEqual(seen, ["This game", "Settings", "Controls", "Shortcuts", "Shortcuts"])
        self.app.on_action("l")
        self.assertEqual(self.app.menu.ptabs[self.app.menu.ptab], "Controls")

    def test_change_for_sets_the_game_or_the_system(self):
        game = self.open("nes", gp.TAB_SET)
        m = self.app.menu
        m.sel = self.labels().index("Integer scaling")
        self.app.on_action("right")
        key = menus.game_key(game, "integerscale")
        self.assertTrue(self.conf().get(key), key)
        self.assertFalse(self.conf().get("nes.integerscale"))
        self.app.menu.sel = 0                                            # Change for -> every NES game
        self.app.on_action("right")
        self.assertEqual(self.app.menu.ctx.scope, "system")
        self.app.menu.sel = self.labels().index("Smooth picture")
        self.app.on_action("right")
        self.assertTrue(self.conf().get("nes.smooth"))
        self.assertFalse(self.conf().get(menus.game_key(game, "smooth")))

    def shortcuts_on(self, sid="nes"):
        game = self.open(sid, gp.TAB_SC)
        self.app.menu.sel = self.labels().index("Rewind")
        self.app.on_action("a")
        self.assertEqual(self.app.menu.ctx.capture, "rewind")
        return game

    def test_shortcut_needs_menu_held(self):
        game = self.shortcuts_on()
        self.app.on_action("l2")                                         # MENU not held: nothing changes
        self.assertEqual(shortcuts.effective(self.conf(), "game", game, "nes")["rewind"], "left")
        self.app.input.down.add("menu")
        self.app.on_action("l2")
        self.app.input.down.discard("menu")
        self.assertIsNone(self.app.menu.ctx.capture)
        self.assertEqual(shortcuts.effective(self.conf(), "game", game, "nes")["rewind"], "l2")
        self.assertEqual(self.conf().get(f'nes["{Path(game.path).name}"].hotkey_left'), "l2")
        self.assertFalse(self.conf().get("nes.hotkey_left"))             # the game only

    def test_ds_shortcuts_in_drastic_cfg(self):
        import shutil
        from unittest import mock
        from cartshelf import drastic_keys as dk
        cfg = Path(self.tmp.name) / "drastic.cfg"
        shutil.copy(Path(__file__).resolve().parent / "data" / "drastic-sp4.cfg", cfg)
        with mock.patch.object(dk, "CFG", cfg), mock.patch.object(dk, "drastic_running", lambda: False):
            self.open("nds", gp.TAB_SC)
            self.assertEqual(self.labels(), ["Every DS game"] + [w for _, w, _ in dk.ROWS] + ["Reset to default"])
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
            self.app.on_action("x")                                      # Load state's: refused
            self.app.input.down.discard("menu")
            self.assertEqual(dk.buttons(dk.read(cfg))["save"], "y")
            self.app.render()

    def test_b_alone_gives_up_and_menu_is_never_a_button(self):
        game = self.shortcuts_on()
        self.app.input.down.add("menu")
        self.app.on_action("menu")                                       # MENU itself is never the new button
        self.assertEqual(self.app.menu.ctx.capture, "rewind")
        self.app.input.down.discard("menu")
        self.app.on_action("b")
        self.assertIsNone(self.app.menu.ctx.capture)
        self.assertEqual(shortcuts.effective(self.conf(), "game", game, "nes")["rewind"], "left")

    def test_no_hold_menu_overlay_while_capturing(self):
        self.shortcuts_on()
        self.app.input.down.add("menu")
        self.app.menu_held.update(self.app, 0.0)
        self.app.menu_held.update(self.app, 5.0)
        self.assertEqual(self.app.menu_held.stage(5.0), "")
        self.app.input.down.discard("menu")

    def test_slot_takes_a_pair(self):
        game = self.open("nes", gp.TAB_SC)
        self.app.menu.sel = self.labels().index("Change slot")
        self.app.on_action("a")
        self.app.input.down.add("menu")
        self.app.on_action("a")                                          # not a pair: still waiting
        self.assertEqual(self.app.menu.ctx.capture, "slot")
        self.app.on_action("l")
        self.app.input.down.discard("menu")
        now = shortcuts.effective(self.conf(), "game", game, "nes")
        self.assertEqual((now["state_slot_increase"], now["state_slot_decrease"]), ("pageup", "pagedown"))

    def test_system_panel(self):
        self.app.menu = gp.open_system(self.app, "nes")
        self.assertEqual(self.app.menu.ptabs, ["Settings", "Controls", "Shortcuts"])
        self.assertNotIn("Change for", self.labels())                    # a system alone: no switch
        self.app.render()

    def test_every_tab_draws(self):
        for sid in GAMES:
            self.open(sid)
            for _ in self.app.menu.ptabs:
                self.app.render()
                self.app.on_action("r")


class PitchTests(unittest.TestCase):
    def test_controls_rows_keep_menu_look_pitch(self):
        from cartshelf import menu_look
        from cartshelf.ingame import kit
        self.assertEqual(kit.CTL_ROW_PITCH, menu_look.ROW_PITCH)


if __name__ == "__main__":
    unittest.main()
