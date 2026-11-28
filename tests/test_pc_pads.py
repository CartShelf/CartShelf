"""PC: a button set-up per controller, and the question for one nobody knows (pc/pads.py; owner, 2026-11-23). Headless: made-up controllers."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
import pygame  # noqa: E402

from cartshelf import menus  # noqa: E402
from cartshelf.pc import pads as pads_mod  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
NEW, XBOX, LINK = "guid-8bitdo", "guid-xbox", "guid-link"
ORDER = ("h0:up", "h0:down", "h0:left", "h0:right", "b0", "b1", "b3", "b4", "b6", "b7", "b8", "b9", "b10", "b11", "b12")


class PadTests(unittest.TestCase):
    def setUp(self):
        from cartshelf import pointer, scale
        self.addCleanup(scale.set_scale, scale.S)
        self.addCleanup(pointer.enable, False)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.roms, self.data = Path(tmp.name, "roms"), Path(tmp.name, "data")
        (self.roms / "gba").mkdir(parents=True)
        for n in "ABCD":
            (self.roms / "gba" / f"{n}.gba").write_bytes(b"x")
        for p in (mock.patch("cartshelf.pc.installed_launchers", lambda: set()), mock.patch("cartshelf.pc.sources", lambda *a: []),
                  mock.patch("cartshelf.pc.esde_install", return_value=None), mock.patch.object(pygame.mouse, "set_visible")):
            p.start()
            self.addCleanup(p.stop)
        self.app = self.make()

    def make(self, joy_map=None):
        from cartshelf.app import App
        from cartshelf.config import load_config
        if joy_map:
            self.data.mkdir(parents=True, exist_ok=True)
            (self.data / "state.json").write_text(json.dumps({"joy_map": joy_map}), encoding="utf-8")
        app = App(load_config(str(self.roms), str(self.data), True, True, 1, False, profile="pc"), headless=True)
        app.cfg.animations = False
        app.home_i = [s.id for s in app.shelves].index("gba")
        app.input.ids = {1: (NEW, "8BitDo Pro 3"), 2: (XBOX, "Xbox Controller"), 3: (LINK, "Keychron Link")}
        app.input.standard = {2}
        self.now = 100.0
        return app

    def step(self, *events, secs=0.02):
        """One turn of App.step's event loop, without drawing or waiting."""
        a = self.app
        for e in events:
            if a.wizard:
                a.wizard_event(e, self.now)
            elif not pads_mod.look(a, e, self.now):
                for act in a.input.actions(e, self.now):
                    a.on_action(act)
        pads_mod.tick(a, self.now)
        self.now += secs

    def b(self, n, pad=1, up=False):
        return pygame.event.Event(pygame.JOYBUTTONUP if up else pygame.JOYBUTTONDOWN, instance_id=pad, button=n)

    def hat(self, v, pad=1):
        return pygame.event.Event(pygame.JOYHATMOTION, instance_id=pad, hat=0, value=v)

    def xbox(self, button, down=True):
        return pygame.event.Event(pygame.CONTROLLERBUTTONDOWN if down else pygame.CONTROLLERBUTTONUP, instance_id=2, button=button)

    def asked(self):
        return getattr(self.app.menu, "new_pad", None)

    def record(self):
        """The wizard, every button it asks for."""
        values = {"up": (0, 1), "down": (0, -1), "left": (-1, 0), "right": (1, 0)}
        for sig in ORDER:
            if self.app.wizard is None:
                break
            self.now += 0.3
            if sig.startswith("h0:"):
                self.step(self.hat(values[sig[3:]]), self.hat((0, 0)))
            else:
                self.step(self.b(int(sig[1:])), self.b(int(sig[1:]), up=True))
        self.assertIsNone(self.app.wizard)

    # -- the question -------------------------------------------------------------------------------------------------------
    def test_the_first_press_asks_and_does_nothing_else(self):
        self.step(self.b(0))
        self.assertEqual(self.asked(), NEW)
        self.assertEqual([i.label for i in self.app.menu.items], ["Set it up", "Not now", "Don't ask for this one"])
        self.assertEqual(self.app.menu.paragraph[0], "8BitDo Pro 3: not known yet.")
        self.assertIn("Steam may be using it", self.app.menu.paragraph[1])
        self.assertEqual(self.app.menu.sel, 0)
        self.step(self.b(0, up=True), self.b(1), self.b(1, up=True), self.hat((0, 1)))
        self.assertEqual(self.app.menu.sel, 0)                            # its buttons mean nothing yet
        self.app.menu = None
        self.step(self.hat((1, 0)))                                       # (a hat asks too)
        self.assertEqual(self.asked(), NEW)

    def test_hold_two_seconds_is_set_it_up(self):
        for before in (False, True):                                      # the press that asked held on, or a new one
            self.step(self.b(0))
            if before:
                self.step(self.b(0, up=True), secs=3)
                self.assertEqual(self.asked(), NEW)
                self.step(self.b(5))
            self.step(secs=1.5)
            self.assertIsNone(self.app.wizard)
            self.step(secs=0.6)
            self.step()
            self.assertEqual(self.app.wizard.guid, NEW)
            self.assertIsNone(self.app.menu)
            self.app.wizard = None

    def test_holding_another_pad_is_nothing(self):
        self.step(self.b(0), self.b(0, up=True))
        self.step(self.b(0, pad=3), secs=3)
        self.step()
        self.assertIsNone(self.app.wizard)
        self.assertEqual(self.asked(), NEW)

    def test_set_up_then_it_works_and_the_others_still_do(self):
        self.step(self.b(0), secs=2.1)
        self.step()
        self.step(self.b(0, up=True))
        self.record()
        saved = json.loads((self.data / "pads.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["pads"][NEW]["name"], "8BitDo Pro 3")
        self.assertEqual(saved["pads"][NEW]["map"]["b4"], "y")
        self.assertEqual(self.app.state.joy_map, {})                      # the old single one is not touched
        for act in ("down", "start"):
            with mock.patch.object(self.app, "on_action") as on:
                sig = {"down": self.hat((0, -1)), "start": self.b(11)}[act]
                self.step(sig)
                on.assert_called_once_with(act)
        self.step(self.hat((0, 0)), self.b(11, up=True))
        self.app.input.reset()
        with mock.patch.object(self.app, "on_action") as on:              # an Xbox pad keeps its standard layout ...
            self.step(self.xbox(pygame.CONTROLLER_BUTTON_A))
            on.assert_called_once_with("a")
        with mock.patch.object(self.app, "on_action") as on:              # ... and its raw buttons still count once
            self.step(self.b(0, pad=2))
            self.assertFalse(on.called)
        again = pads_mod.Pads(self.data)                                  # after a restart
        self.assertEqual(again.buttons(NEW)["b0"], "a")

    def test_a_layout_cartshelf_brings(self):
        a = self.app
        a.input.ids[4] = ("0300546cc82d00000960000000000000", "8BitDo Pro 3")      # the real one's GUID, with SDL's name checksum
        with mock.patch.object(a, "on_action") as on:
            self.step(self.b(0, pad=4), self.b(0, pad=4, up=True), self.hat((0, -1), pad=4), self.hat((0, 0), pad=4), self.b(11, pad=4))
            self.assertEqual([c[0][0] for c in on.call_args_list], ["a", "down", "start"])
        self.assertIsNone(self.asked())
        a.input.reset()
        a.pads.put("0300546cc82d00000960000000000000", "8BitDo Pro 3", {"b0": "b"})      # the user's own comes first
        with mock.patch.object(a, "on_action") as on:
            self.step(self.b(0, pad=4))
            on.assert_called_once_with("b")
        a.input.standard.add(5)
        a.input.ids[5] = ("0300546cc82d00000960000000000000", "known to SDL by now")
        a.pads.maps.clear()
        with mock.patch.object(a, "on_action") as on:                     # never twice, once SDL has it
            self.step(self.b(0, pad=5))
            self.assertFalse(on.called)
        from cartshelf.inputs import ACTIONS
        for guid, m in pads_mod.KNOWN.items():
            self.assertEqual((len(guid), guid[4:8]), (32, "0000"))
            self.assertTrue(set(m.values()) <= set(ACTIONS) and {"a", "b", "up", "down", "left", "right", "start"} <= set(m.values()))

    def test_not_now_and_never(self):
        self.step(self.b(0), self.b(0, up=True))
        self.app.on_action("down")
        self.app.on_action("a")
        self.assertIsNone(self.app.menu)
        self.step(self.b(0))
        self.assertIsNone(self.asked())                                   # not again this time
        self.app = self.make()
        self.step(self.b(0), self.b(0, up=True))
        self.assertEqual(self.asked(), NEW)                               # the next time, yes
        self.app.on_action("down"); self.app.on_action("down"); self.app.on_action("a")
        self.app = self.make()
        self.step(self.b(0))
        self.assertIsNone(self.asked())                                   # never
        self.app.start_wizard()                                           # Controls > Set up controller is still there
        self.record()
        self.assertEqual((self.app.pads.buttons(NEW)["b0"], self.app.pads.quiet), ("a", []))

    def test_esc_and_b_are_not_now_for_the_moment(self):
        self.step(self.b(0), self.b(0, up=True))
        self.app.on_action("b")
        self.assertIsNone(self.app.menu)
        self.step(secs=3)
        self.assertIsNone(self.app.wizard)

    def test_when_it_does_not_ask(self):
        a = self.app
        for what in ("axis", "standard", "unknown instance", "menu", "search", "scan", "pending", "kiosk", "centre"):
            with self.subTest(what):
                a.menu = a.search = a.scanning = a.pending = None
                a.kiosk.enabled = False
                e = self.b(0)
                if what == "axis":
                    e = pygame.event.Event(pygame.JOYAXISMOTION, instance_id=1, axis=2, value=-1.0)
                elif what == "standard":
                    e = self.b(0, pad=2)
                elif what == "unknown instance":
                    e = self.b(0, pad=99)
                elif what == "centre":
                    e = self.hat((0, 0))
                elif what == "menu":
                    a.open_menu()
                elif what == "search":
                    a.open_search()
                elif what == "scan":
                    from cartshelf.app import ScanProgress
                    a.scanning = ScanProgress()
                elif what == "pending":
                    a.pending = (a.shelves[a.home_i].games[0], a.t + 9)
                elif what == "kiosk":
                    a.kiosk.can_lock = a.kiosk.enabled = True
                self.step(e)
                self.assertIsNone(self.asked())
        a.menu = a.search = a.scanning = a.pending = None

    def test_a_press_that_left_a_game_does_not_ask(self):
        import time
        a = self.app
        with mock.patch.object(a, "_wait", lambda: [self.b(0)]), mock.patch.object(a, "present"):
            a.pad_quiet = time.monotonic() + 5
            a.step()
            self.assertIsNone(self.asked())
            a.pad_quiet = 0.0
            a.step()
            self.assertEqual(self.asked(), NEW)

    def test_the_backup_takes_it(self):
        from cartshelf import backup
        self.assertIn(pads_mod.NAME, backup.FILES)

    def test_the_others_stay_open_while_they_are_opened_again(self):
        import gc
        import weakref

        class Joy:
            def init(self): pass
            def get_instance_id(self): return 1
            def get_guid(self): return "g"
            def get_name(self): return "n"
        inp, alive, old = self.app.input, [], Joy()
        ref = weakref.ref(old)
        inp.joysticks = [old]
        del old

        def make(i):
            gc.collect()
            alive.append(ref() is not None)
            return Joy()
        with mock.patch.object(pygame.joystick, "get_count", return_value=1), mock.patch.object(pygame.joystick, "Joystick", make), \
                mock.patch.object(inp, "pad_buttons", None):
            inp.open_joysticks()
        self.assertEqual(alive, [True])
        gc.collect()
        self.assertIsNone(ref())

    def test_a_set_up_whose_pad_goes_away_ends(self):
        a = self.app
        a.start_wizard("gone")
        with mock.patch.object(a, "_wait", lambda: [pygame.event.Event(pygame.JOYDEVICEREMOVED, instance_id=1)]), \
                mock.patch.object(a.input, "open_joysticks"), mock.patch.object(a, "present"):
            a.input.ids = {2: ("there", "n")}
            a.step()
            self.assertIsNone(a.wizard)
            a.start_wizard("there")
            a.step()
            self.assertIsNotNone(a.wizard)
            a.start_wizard()                                    # any pad: none pressed yet
            a.step()
            self.assertIsNotNone(a.wizard)

    # -- the old set-up for all ---------------------------------------------------------------------------------------------
    def test_an_old_set_up_goes_on_as_it_was(self):
        old = {"b7": "a", "h0:up": "up"}
        self.app = self.make(old)
        for pad in (1, 2, 3):
            with mock.patch.object(self.app, "on_action") as on:
                self.step(self.b(7, pad=pad), self.b(7, pad=pad, up=True))
                on.assert_called_once_with("a")                           # for every pad, no question
        self.assertIsNone(self.asked())
        self.app.start_wizard()
        self.record()                                                     # one set up anew: only that one changes
        self.assertEqual(self.app.state.joy_map, old)
        with mock.patch.object(self.app, "on_action") as on:
            self.step(self.b(7), self.b(7, up=True))
            on.assert_called_once_with("r")
        with mock.patch.object(self.app, "on_action") as on:
            self.step(self.b(7, pad=2), self.b(7, pad=2, up=True))
            on.assert_called_once_with("a")
        self.assertEqual(json.loads((self.data / "state.json").read_text(encoding="utf-8"))["joy_map"], old)

    def test_standard_layout_forgets_all(self):
        self.app.start_wizard()
        self.record()
        self.assertIn("Use standard layout", [i.label for i in menus.controls(self.app).items])
        self.app.forget_button_map()
        self.assertEqual((self.app.pads.maps, self.app.state.joy_map), ({}, {}))
        self.assertNotIn("Use standard layout", [i.label for i in menus.controls(self.app).items])
        self.step(self.b(0))
        self.assertEqual(self.asked(), NEW)

    # -- the wizard ---------------------------------------------------------------------------------------------------------
    def test_it_records_one_controller_only(self):
        self.app.start_wizard()
        self.now += 1
        self.step(self.b(40, pad=3))                                      # the first one pressed is the one
        self.now += 1
        self.step(self.b(0, pad=1))
        self.assertEqual(self.app.wizard.map, {"b40": "up"})
        self.assertEqual(self.app.wizard.guid, LINK)
        self.step(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
        self.assertIsNone(self.app.wizard)
        self.assertFalse((self.data / "pads.json").exists())

    # -- the file -----------------------------------------------------------------------------------------------------------
    def test_damaged_files(self):
        self.data.mkdir(parents=True, exist_ok=True)
        for text, maps in (("", {}), ("[]", {}), ('{"pads": 3, "quiet": {}}', {}), ('{"pads": {"g": 1, "h": {"map": {"b0": "rm -rf", "b1": "a"}}}}', {"h"}),
                           ('{"pads": {"g": {"map": []}}, "quiet": [1, "x"]}', set())):
            (self.data / "pads.json").write_text(text, encoding="utf-8")
            p = pads_mod.Pads(self.data)
            self.assertEqual(set(p.maps), set(maps))
            if maps:
                self.assertEqual(p.buttons("h"), {"b1": "a"})

    def test_other_builds(self):
        code = ("import os,sys,tempfile;os.environ.update(SDL_VIDEODRIVER='dummy',SDL_AUDIODRIVER='dummy');sys.path.insert(0,%r);"
                "from cartshelf import config;from cartshelf.app import App;d=tempfile.mkdtemp();"
                "a=App(config.load_config(d,d,True,True,1,False,profile='rg34xx-sp'),headless=True);a.render();"
                "print(a.pads,a.input.pads,a.input.ids,[m for m in sys.modules if m.endswith('pc.pads')])" % str(ROOT))
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
        self.assertEqual(out.stdout.strip().splitlines()[-1], "None None {} []", out.stderr[-600:])


if __name__ == "__main__":
    unittest.main()
