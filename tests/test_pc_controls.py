"""PC controls (owner, 2026-11-22: "instead of being asked to map controls when first opening
cartshelf, can this be optional if running on PC? I want keyboard controls for the PC demo and
optional controller "). The RG SP keeps its recorded button map only."""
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

from cartshelf import inputs  # noqa: E402


def ev(t, **kw):
    return pygame.event.Event(t, **kw)


class PadTests(unittest.TestCase):
    def setUp(self):
        pygame.init()

    def tearDown(self):
        pygame.quit()

    def test_standard_pad_buttons_and_stick_work_without_setup(self):
        inp = inputs.Input({}, pad_defaults=True)
        self.assertIsNotNone(inp.pad_buttons)          # pygame has SDL game controllers here
        self.assertEqual(inp.actions(ev(pygame.CONTROLLERBUTTONDOWN, button=pygame.CONTROLLER_BUTTON_A,
                                        instance_id=0), 0), ["a"])
        self.assertEqual(inp.actions(ev(pygame.CONTROLLERBUTTONDOWN, button=pygame.CONTROLLER_BUTTON_START,
                                        instance_id=0), 0), ["start"])
        self.assertEqual(inp.actions(ev(pygame.CONTROLLERBUTTONDOWN, button=pygame.CONTROLLER_BUTTON_BACK,
                                        instance_id=0), 0), ["select"])
        stick = pygame.CONTROLLER_AXIS_LEFTX
        self.assertEqual(inp.actions(ev(pygame.CONTROLLERAXISMOTION, axis=stick, value=30000, instance_id=0), 0),
                         ["right"])
        self.assertEqual(inp.actions(ev(pygame.CONTROLLERAXISMOTION, axis=stick, value=25000, instance_id=0), 0),
                         [])                           # still held: no new press
        inp.actions(ev(pygame.CONTROLLERAXISMOTION, axis=stick, value=0, instance_id=0), 0)
        self.assertNotIn("right", inp.down)            # let go
        trig = pygame.CONTROLLER_AXIS_TRIGGERRIGHT
        self.assertEqual(inp.actions(ev(pygame.CONTROLLERAXISMOTION, axis=trig, value=32000, instance_id=0), 0),
                         ["r2"])

    def test_a_recorded_map_wins_and_the_device_ignores_pads(self):
        inp = inputs.Input({"b0": "b"}, pad_defaults=True)
        self.assertEqual(inp.actions(ev(pygame.CONTROLLERBUTTONDOWN, button=pygame.CONTROLLER_BUTTON_A,
                                        instance_id=0), 0), [])
        self.assertEqual(inp.actions(ev(pygame.JOYBUTTONDOWN, button=0, joy=0, instance_id=0), 0), ["b"])
        device = inputs.Input({}, pad_defaults=False)
        self.assertEqual(device.actions(ev(pygame.CONTROLLERBUTTONDOWN, button=pygame.CONTROLLER_BUTTON_A,
                                           instance_id=0), 0), [])
        self.assertEqual(device.actions(ev(pygame.JOYBUTTONDOWN, button=0, joy=0, instance_id=0), 0), [])

    def test_without_sdl_pads_a_typical_xbox_layout_is_used(self):
        inp = inputs.Input({}, pad_defaults=True)
        inp.pad_buttons = inp.pad_axes = None
        inp.controllers = []
        self.assertEqual(inp.actions(ev(pygame.JOYBUTTONDOWN, button=7, joy=0, instance_id=0), 0), ["start"])
        self.assertEqual(inp.actions(ev(pygame.JOYHATMOTION, hat=0, value=(0, 1), joy=0, instance_id=0), 0), ["up"])

    def test_an_unknown_joystick_gets_no_buttons_when_sdl_pads_work(self):
        inp = inputs.Input({}, pad_defaults=True)
        inp.controllers = []                           # e.g. a keyboard receiver SDL lists as a joystick
        self.assertEqual(inp.actions(ev(pygame.JOYBUTTONDOWN, button=7, joy=0, instance_id=0), 0), [])
        self.assertEqual(inp.actions(ev(pygame.JOYAXISMOTION, axis=2, value=1.0, joy=0, instance_id=0), 0), [])

    def test_a_controller_that_goes_away_while_being_opened_is_skipped(self):
        """Undocked, or a Bluetooth pad dropped, between being counted and being opened: pygame raised, and CartShelf ended."""
        from pygame._sdl2 import controller
        for where in ("open", "init"):
            made = {}

            def joystick(i):
                if i == 1 and where == "open":
                    raise pygame.error("DirectX error 0x80040154")
                made[i] = mock.Mock(**{"get_instance_id.return_value": 10 + i, "get_guid.return_value": f"g{i}", "get_name.return_value": f"Pad {i}"})
                if i == 1:
                    made[i].init.side_effect = pygame.error("gone")
                return made[i]
            with mock.patch.object(pygame.joystick, "get_count", return_value=3), mock.patch.object(pygame.joystick, "Joystick", joystick),                     mock.patch.object(controller, "is_controller", return_value=True), mock.patch.object(controller, "Controller") as pads,                     self.assertLogs("cartshelf", "WARNING") as said:
                inp = inputs.Input({}, pad_defaults=True)
                inp.use_pads(mock.Mock())
            self.assertEqual(inp.joysticks, [made[0], made[2]])
            self.assertEqual([c.args for c in pads.call_args_list], [(0,), (2,)] * 2)
            self.assertEqual((inp.standard, set(inp.ids)), ({10, 12}, {10, 12}))     # each its own number
            self.assertIsNotNone(inp.pad_buttons)
            self.assertEqual(len(said.output), 2)
            with mock.patch.object(pygame.joystick, "get_count", return_value=0):
                inp.open_joysticks()
            self.assertEqual((inp.joysticks, inp.opened, inp.controllers), ([], {}, []))

    def test_keyboard_always_works(self):
        inp = inputs.Input({}, pad_defaults=True)
        self.assertEqual(inp.actions(ev(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0, unicode="\r"), 0), ["a"])


class WizardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        roms = Path(self.tmp.name) / "roms"
        (roms / "gb").mkdir(parents=True)
        (roms / "gb" / "A.gb").write_bytes(b"x")
        self.roms = roms

    def tearDown(self):
        pygame.quit()
        self.tmp.cleanup()

    def app(self, device):
        from cartshelf import app as app_mod
        from cartshelf.config import load_config
        cfg = load_config(str(self.roms), str(Path(self.tmp.name) / "data"), dry_run=True, windowed=True)
        fake_joy = mock.MagicMock()
        with mock.patch.object(app_mod, "on_device", return_value=device), \
                mock.patch.object(inputs.Input, "open_joysticks",
                                  lambda self: setattr(self, "joysticks", [fake_joy])), \
                mock.patch.object(app_mod.App, "splash", lambda self: None):
            a = app_mod.App(cfg, headless=False)
        self.addCleanup(self.stop_threads, a)
        return a

    @staticmethod
    def stop_threads(a):
        """On the device the app starts its watchers (remote-status reads /proc every second, levels, perf's watchdog). Left running,
        a later test that watches every open() saw their reads (test_pc_riot, full suite 2026-12-02)."""
        for w in (getattr(a, "remote", None), getattr(a, "levels", None), getattr(getattr(a, "perf", None), "watchdog", None)):
            if w is not None:
                w.stop()
                if getattr(w, "thread", None) is not None:
                    w.thread.join(5)

    def test_pc_never_asks_for_buttons_by_itself(self):
        self.assertIsNone(self.app(device=False).wizard)

    def test_device_still_asks_on_a_first_start(self):
        self.assertIsNotNone(self.app(device=True).wizard)


if __name__ == "__main__":
    unittest.main()
