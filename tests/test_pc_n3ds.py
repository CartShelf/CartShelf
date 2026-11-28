"""Nintendo 3DS on the PC build (owner, 2026-11-22): the n3ds system and its emulators (Azahar first). Made-up
emulator folders; nothing is started. Never on the handheld (the H700 can't run 3DS)."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import systems
from cartshelf.pc import emulators as em


class SystemTests(unittest.TestCase):
    def test_pc_only(self):
        pc = {s.id: s for s in systems.for_build("pc")}
        self.assertIn("n3ds", pc)
        self.assertNotIn("n3ds", {s.id for s in systems.for_build("lite")})
        self.assertNotIn("n3ds", {s.id for s in systems.SYSTEMS})

    def test_files(self):
        s = next(s for s in systems.PC_EMU_SYSTEMS if s.id == "n3ds")
        for ext in (".3ds", ".cci", ".cxi", ".3dsx", ".lnk"):
            self.assertIn(ext, s.extensions)
        for ext in (".cia", ".zip", ".7z"):          # install packages / archives: not games to boot
            self.assertNotIn(ext, s.extensions)
        self.assertFalse(s.recursive)                # update / DLC sub-folders aren't games
        self.assertEqual((s.name, s.short), ("Nintendo 3DS", "3DS"))


class EmulatorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"APPDATA": str(self.base), "ProgramFiles": str(self.base / "PF")})
        env.start()
        self.addCleanup(env.stop)
        self.rom = self.base / "roms" / "n3ds" / "Game (USA).3ds"

    def install(self, *rels):
        for rel in rels:
            p = self.base / "EmuDeck" / "Emulators" / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"")
        table = em.Table.builtin()
        return table, em.Finder(table, which=lambda name: None)

    def test_azahar_from_emudeck(self):
        table, finder = self.install("azahar/azahar.exe")
        L = em.resolve(table, "n3ds", self.rom, finder)
        self.assertEqual(L.label, "Azahar (Standalone)")
        self.assertTrue(L.argv[0].endswith(os.path.join("azahar", "azahar.exe")))
        self.assertEqual(L.argv[1:], [str(self.rom)])

    def test_lime3ds_then_citra_when_no_azahar(self):
        table, finder = self.install("lime3ds/lime3ds-gui.exe")
        self.assertEqual(em.resolve(table, "n3ds", self.rom, finder).label, "Lime3DS (Standalone)")
        table, finder = self.install("Citra/nightly-mingw/citra-qt.exe")
        self.assertEqual(em.resolve(table, "n3ds", self.rom, finder).label, "Lime3DS (Standalone)")  # still there

    def test_citra_alone(self):
        table, finder = self.install("Citra/canary-mingw/citra-qt.exe")
        self.assertEqual(em.resolve(table, "n3ds", self.rom, finder).label, "Citra (Standalone)")

    def test_none_installed_names_azahar_no_link(self):
        table, finder = self.install()
        with self.assertRaises(em.Missing) as e:
            em.resolve(table, "n3ds", self.rom, finder)
        self.assertIn("Azahar", str(e.exception))
        self.assertNotIn("http", str(e.exception))


if __name__ == "__main__":
    unittest.main()
