"""The controllers in the log (friend's PC build test, 2026-11-27: the pad didn't work and the log had nothing): their names at start and on every
plug-in / unplug, whether SDL knows their buttons, never a GUID. Made-up joysticks: no real controller is opened."""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import inputs  # noqa: E402


class FakeJoy:
    def __init__(self, name, guid="03000000de2800000112000000000000"):
        self.name, self.guid = name, guid

    def init(self):
        pass

    def get_name(self):
        return self.name

    def get_guid(self):
        return self.guid

    def get_instance_id(self):
        return id(self)


class FakeController:
    def __init__(self, i):
        self.i = i


class PadLog(unittest.TestCase):
    def setUp(self):
        self.pads = []
        self.sdl = set()                                              # names SDL has a layout for
        from pygame._sdl2 import controller
        for p in (mock.patch.object(pygame.joystick, "get_count", lambda: len(self.pads)),
                  mock.patch.object(pygame.joystick, "Joystick", lambda i: self.pads[i]),
                  mock.patch.object(controller, "is_controller", lambda i: self.pads[i].name in self.sdl),
                  mock.patch.object(controller, "Controller", FakeController)):
            p.start()
            self.addCleanup(p.stop)

    def lines(self, make):
        with self.assertLogs("cartshelf", "INFO") as got:
            make()
            inputs.log.info("(end)")
        return [r.getMessage() for r in got.records if r.getMessage() != "(end)"]

    def test_at_start_and_on_hot_plug_names_only(self):
        self.pads = [FakeJoy("Xbox Wireless Controller"), FakeJoy("USB  Gamepad\n")]
        self.sdl = {"Xbox Wireless Controller"}
        box = []
        self.assertEqual(self.lines(lambda: box.append(inputs.Input(pad_defaults=True))),
                         ["controllers at start: USB Gamepad (no SDL layout); Xbox Wireless Controller (SDL layout)"])
        inp = box[0]
        self.assertEqual(self.lines(inp.open_joysticks), [])                    # the same pads again (use_pads, a stray event): no line
        self.pads = [FakeJoy("Xbox Wireless Controller"), FakeJoy("8BitDo Pro 3")]
        self.assertEqual(self.lines(inp.open_joysticks),
                         ["controllers changed: plugged in 8BitDo Pro 3 (no SDL layout) | gone USB Gamepad (no SDL layout) | now 2: "
                          "8BitDo Pro 3 (no SDL layout); Xbox Wireless Controller (SDL layout)"])
        self.pads = []
        got = self.lines(inp.open_joysticks)
        self.assertEqual(got, ["controllers changed: plugged in none | gone 8BitDo Pro 3 (no SDL layout); Xbox Wireless Controller (SDL layout) | now 0: none"])
        for line in got:
            self.assertNotIn("03000000", line)                                     # never the GUID

    def test_none_at_start(self):
        self.assertEqual(self.lines(lambda: inputs.Input(pad_defaults=True)), ["controllers at start: none"])

    def test_the_handheld_names_without_layout_words(self):
        self.pads = [FakeJoy("Deeplay-keys")]
        self.assertEqual(self.lines(lambda: inputs.Input(joy_map={"b0": "a"})), ["controllers at start: Deeplay-keys"])


if __name__ == "__main__":
    unittest.main()
