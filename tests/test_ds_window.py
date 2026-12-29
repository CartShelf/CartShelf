"""DS games when the graphics pool has no large piece left (ds_window.py)."""
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from cartshelf import ds_window as dw
from cartshelf.ingame import layer
from cartshelf.launcher import Command

DS = ["emulatorlauncher", "-p1index", "0", "-system", "nds", "-rom", "/r/nds/Some Game (USA).nds"]
ROM = DS[-1]
YES, NO = (lambda *a: True), (lambda *a: False)


class WrapTest(unittest.TestCase):
    def wrap(self, cmd=DS, env=None, ask=NO, known=YES, other=NO):
        return dw.wrap(cmd, ROM, environ=env or {}, ask=ask, known=known, other=other)

    def test_no_room(self):
        cmd = Command(DS)
        cmd.cwd = "/x"
        with self.assertLogs("cartshelf.ds_window", "INFO"):
            out = self.wrap(cmd)
        self.assertEqual(out, ["env", "SDL_ROTATION=1", "SDL_BLITTER_DISABLED=1"] + DS)
        self.assertEqual((type(out), out.cwd), (Command, "/x"))

    def test_as_always(self):
        self.assertIs(self.wrap(ask=YES), DS)
        self.assertIs(self.wrap(known=NO), DS)
        self.assertIs(self.wrap(other=YES), DS)
        self.assertIs(self.wrap(env={"SDL_ROTATION": "0"}), DS)            # (the player's own value)
        self.assertIs(self.wrap(env={"SDL_BLITTER_DISABLED": "0"}), DS)

    def test_other_games_are_never_asked_about(self):
        def ask():
            self.fail("asked")
        for cmd in (["emulatorlauncher", "-system", "gba", "-rom", "/r/gba/nds.gba"], ["emulatorlauncher", "-system", "ports", "-rom", "/r/nds/x.sh"],
                    ["drastic", "-system", "nds"], ["emulatorlauncher", "-system"], []):
            self.assertIs(self.wrap(cmd, ask=ask), cmd)

    def test_never_stops_a_game(self):
        def ask():
            raise ValueError("odd")
        with self.assertLogs("cartshelf.ds_window", "ERROR"):
            self.assertIs(self.wrap(ask=ask), DS)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux")
    def test_the_values_reach_the_game(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "emulatorlauncher"
            fake.write_text('#!/bin/sh\necho "$SDL_ROTATION$SDL_BLITTER_DISABLED $2 $4"\n')
            fake.chmod(0o755)
            with self.assertLogs("cartshelf.ds_window", "INFO"):
                cmd = self.wrap([str(fake)] + DS[3:])
            self.assertEqual(subprocess.run(cmd, capture_output=True, text=True).stdout, "11 nds %s\n" % ROM)


class OtherEmulatorTest(unittest.TestCase):
    def test_choice(self):
        with tempfile.TemporaryDirectory() as tmp:
            conf = os.path.join(tmp, "knulli.conf")
            self.assertFalse(dw.other_emulator(ROM, conf))                 # (no file)
            for text, want in (("", False), ("nds.emulator=auto\n", False), ("nds.emulator=advanced_drastic\n", False), ("nds.emulator=libretro\n", True),
                               ("#nds.emulator=libretro\n", False), ("gba.emulator=libretro\n", False), ("nds.emulator=\nnds.core=x\n", False),
                               ('nds["Some Game (USA).nds"].emulator=libretro\n', True), ('nds["Other.nds"].emulator=libretro\n', False),
                               ('nds["Some Game (USA).nds"].emulator=drastic\nnds.emulator=libretro\n', False)):
                Path(conf).write_text(text)
                self.assertEqual(dw.other_emulator(ROM, conf), want, text)


class RoomTest(unittest.TestCase):
    def pool(self, n):
        self.out, self.asked = [], []

        def ion(cmd, buf):
            if cmd == layer.ION_FREE:
                self.out.remove(struct.unpack("<i", buf)[0])
                return 0
            size, _align, mask, _flags = struct.unpack_from("<QQII", buf)
            self.asked.append((size, mask))
            if len(self.out) >= n:
                return -1
            self.out.append(len(self.asked))
            struct.pack_into("<i", buf, 24, len(self.asked))
            return 0
        return ion

    def test_room(self):
        for n, want in ((0, False), (3, False), (5, False), (6, True)):
            self.assertEqual(dw.room(self.pool(n)), want, n)
            self.assertEqual(self.out, [])                                 # (all given back)
            self.assertEqual(set(self.asked), {(1536000, 1 << 4)})

    def test_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            lib = Path(tmp) / "libSDL2-2.0.so.0"
            self.assertFalse(dw.knows(str(lib)))
            lib.write_bytes(b"\0SDL_ROTATION\0")
            self.assertFalse(dw.knows(str(lib)))
            lib.write_bytes(b"\0SDL_ROTATION\0SDL_BLITTER_DISABLED\0")
            self.assertTrue(dw.knows(str(lib)))


if __name__ == "__main__":
    unittest.main()
