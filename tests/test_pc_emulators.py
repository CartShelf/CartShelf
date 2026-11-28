"""pc/emulators.py (PC/Lite split step 10, 2026-11-22): made-up emulator folders; nothing is started."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf.pc import emulators as em


class EmulatorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        emu = self.base / "EmuDeck" / "Emulators"
        for rel in ("PCSX2-Qt/pcsx2-qtx64-avx2.exe", "Dolphin-x64/Dolphin.exe", "xemu/xemu.exe",
                    "RetroArch/retroarch.exe", "RetroArch/cores/mgba_libretro.dll"):
            p = emu / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")
        env = mock.patch.dict(os.environ, {"APPDATA": str(self.base), "ProgramFiles": str(self.base / "PF")})
        env.start()
        self.addCleanup(env.stop)
        self.table = em.Table.builtin()
        self.finder = em.Finder(self.table, which=lambda name: None)
        self.rom = self.base / "roms" / "gc" / "Game (USA).iso"

    def test_wildcard_and_standalone(self):
        L = em.resolve(self.table, "ps2", self.rom, self.finder)
        self.assertTrue(L.argv[0].endswith("pcsx2-qtx64-avx2.exe"))
        self.assertEqual(L.argv[1:], ["-batch", str(self.rom)])

    def test_rom_path_with_spaces_is_one_argument(self):
        L = em.resolve(self.table, "gc", self.rom, self.finder)
        self.assertEqual(L.argv[1:], ["-b", "-e", str(self.rom)])

    def test_startdir(self):
        L = em.resolve(self.table, "xbox", self.rom, self.finder)
        self.assertEqual(Path(L.cwd), Path(L.argv[0]).parent)
        self.assertEqual(L.argv[1:], ["-dvd_path", str(self.rom)])

    def test_retroarch_core(self):
        L = em.resolve(self.table, "gba", self.rom, self.finder)
        self.assertEqual(L.argv[1], "-L")
        self.assertTrue(L.argv[2].endswith(os.path.join("cores", "mgba_libretro.dll")))

    def test_missing_core_and_emulator_named(self):
        with self.assertRaises(em.Missing) as e:
            em.resolve(self.table, "snes", self.rom, self.finder)
        self.assertIn("snes9x_libretro.dll", str(e.exception))
        with self.assertRaises(em.Missing) as e:
            em.resolve(self.table, "wiiu", self.rom, self.finder)
        self.assertIn("Cemu", str(e.exception))
        self.assertNotIn("http", str(e.exception))

    def test_choice_order(self):
        self.table.systems["gc"].append(("Fake", "%EMULATOR_XEMU% %ROM%"))
        self.assertEqual(em.resolve(self.table, "gc", self.rom, self.finder).label, "Dolphin (Standalone)")
        self.table.defaults["gc"] = "Fake"
        self.assertEqual(em.resolve(self.table, "gc", self.rom, self.finder).label, "Fake")
        self.table.games["gc:x"] = "Dolphin (Standalone)"
        self.assertEqual(em.resolve(self.table, "gc", self.rom, self.finder, key="gc:x").label, "Dolphin (Standalone)")

    def test_unsupported_tokens_fall_through(self):
        self.table.systems["gc"].insert(0, ("Shortcut", "%HIDEWINDOW% %EMULATOR_OS-SHELL% /C %ROM%"))
        self.table.systems["gc"].insert(0, ("Inject", "%EMULATOR_DOLPHIN% %INJECT%=%BASENAME%.x"))
        self.assertEqual(em.resolve(self.table, "gc", self.rom, self.finder).label, "Dolphin (Standalone)")

    def test_path_lookup(self):
        f = em.Finder(self.table, which=lambda name: str(self.base / "bin" / "cemu.exe") if name == "Cemu.exe" else None)
        self.assertEqual(em.resolve(self.table, "wiiu", self.rom, f).argv[0], str(self.base / "bin" / "cemu.exe"))

    def test_user_file(self):
        p = self.base / "emulators.json"
        p.write_text(json.dumps({"emulators": {"cemu": ["D:/Emu/Cemu.exe"]},
                                 "systems": {"wiiu": {"commands": [["Mine", "%EMULATOR_CEMU% -g %ROM%"]],
                                                      "default": "Mine", "extensions": [".WUA"]}},
                                 "games": {"wiiu:a": "Mine"}}), encoding="utf-8")
        user = em.load_user(p)
        self.assertEqual(user.find["CEMU"], ["D:/Emu/Cemu.exe"])
        self.table.merge(user)
        self.assertEqual(self.table.systems["wiiu"][0], ("Mine", "%EMULATOR_CEMU% -g %ROM%"))
        self.assertEqual(self.table.extensions["wiiu"], (".wua",))
        self.assertEqual(em.load_user(self.base / "none.json").systems, {})
        (self.base / "bad.json").write_text("{", encoding="utf-8")
        self.assertEqual(em.load_user(self.base / "bad.json").systems, {})


if __name__ == "__main__":
    unittest.main()
