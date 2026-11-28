"""START on a game > Emulator on the PC build (PC/Lite split step 14, 2026-11-22). Nothing is started."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import config, launcher, pc
from cartshelf.library import Game
from cartshelf.systems import SYSTEMS


class PcGameEmulatorTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for rel in ("EmuDeck/Emulators/RetroArch/retroarch.exe", "EmuDeck/Emulators/RetroArch/cores/nestopia_libretro.dll",
                    "EmuDeck/Emulators/RetroArch/cores/fceumm_libretro.dll"):
            (self.base / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.base / rel).write_bytes(b"")
        for patcher in (mock.patch.dict(os.environ, {"APPDATA": str(self.base), "ProgramFiles": str(self.base / "PF")}),
                        mock.patch("shutil.which", lambda name: None),
                        mock.patch.object(pc, "esde_install", lambda: None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        pc._TABLES.clear()
        self.addCleanup(pc._TABLES.clear)
        with mock.patch.object(config, "on_device", lambda: False):
            self.cfg = config.load_config(data=str(self.base / "data"), profile="pc")
        nes = next(s for s in SYSTEMS if s.id == "nes")
        rom = self.base / "roms" / "nes" / "A.nes"
        rom.parent.mkdir(parents=True)
        rom.write_bytes(b"")
        self.game = Game(nes, rom, "A", None, "nes:A.nes")

    def test_options_and_choice(self):
        opts = dict(pc.emulator_options(self.cfg, self.game))
        self.assertEqual(opts[""], "System default: FCEUmm")
        self.assertEqual(opts["Nestopia UE"], "Nestopia UE")
        self.assertEqual(pc.game_emulator(self.cfg, self.game), "")
        pc.set_game_emulator(self.cfg, self.game, "Nestopia UE")
        self.assertEqual(pc.game_emulator(self.cfg, self.game), "Nestopia UE")
        self.assertTrue(launcher.plan(self.cfg, self.game)[2].endswith("nestopia_libretro.dll"))
        pc.set_game_emulator(self.cfg, self.game, "")
        self.assertTrue(launcher.plan(self.cfg, self.game)[2].endswith("fceumm_libretro.dll"))

    def test_other_settings_kept(self):
        path = self.cfg.data_dir / "emulators.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"emulators": {"CEMU": ["D:/Cemu.exe"]}}), encoding="utf-8")
        pc.set_game_emulator(self.cfg, self.game, "Nestopia UE")
        data = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(data["emulators"], {"CEMU": ["D:/Cemu.exe"]})
        self.assertEqual(data["games"], {"nes:A.nes": "Nestopia UE"})

    def test_broken_file_left_alone(self):
        path = self.cfg.data_dir / "emulators.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{oops", encoding="utf-8")
        pc.set_game_emulator(self.cfg, self.game, "Nestopia UE")
        self.assertEqual(path.read_text(encoding="utf-8"), "{oops")


if __name__ == "__main__":
    unittest.main()
