"""PC build ROM launches through the emulator table (PC/Lite split step 11, 2026-11-22). Nothing is started."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import config, launcher, pc
from cartshelf.library import Game
from cartshelf.systems import SYSTEMS


class PcRomLaunchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for rel in ("EmuDeck/Emulators/RetroArch/retroarch.exe", "EmuDeck/Emulators/RetroArch/cores/mgba_libretro.dll"):
            (self.base / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.base / rel).write_bytes(b"")
        env = mock.patch.dict(os.environ, {"APPDATA": str(self.base), "ProgramFiles": str(self.base / "PF")})
        env.start()
        self.addCleanup(env.stop)
        pc._TABLES.clear()
        self.addCleanup(pc._TABLES.clear)
        which = mock.patch("shutil.which", lambda name: None)
        which.start()
        self.addCleanup(which.stop)
        # never the real ES-DE on this PC: another test may have started the PC app first and cached it
        no_esde = mock.patch.object(pc, "esde_install", lambda: None)
        no_esde.start()
        self.addCleanup(no_esde.stop)

    def cfg(self, profile):
        with mock.patch.object(config, "on_device", lambda: False):
            return config.load_config(data=str(self.base / "data"), profile=profile)

    def game(self, sid, name):
        system = next(s for s in SYSTEMS if s.id == sid)
        path = self.base / "roms" / sid / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
        return Game(system, path, name, None, name)

    def test_pc_uses_the_table(self):
        cmd = launcher.plan(self.cfg("pc"), self.game("gba", "A Game.gba"))
        self.assertIsInstance(cmd, launcher.Command)
        self.assertTrue(cmd[0].endswith("retroarch.exe"))
        self.assertEqual(cmd[-1], str(self.base / "roms" / "gba" / "A Game.gba"))

    def test_missing_emulator_is_a_message(self):
        cmd = launcher.plan(self.cfg("pc"), self.game("n64", "B.z64"))
        self.assertEqual(cmd[0], launcher.NO_EMULATOR)
        self.assertIn("mupen64plus_next", cmd[1])
        cmd = launcher.plan(self.cfg("pc"), self.game("ports", "C.sh"))
        self.assertEqual(cmd[0], launcher.NO_EMULATOR)

    def test_windows_shortcut_is_opened_by_windows(self):
        from cartshelf.systems import PC_EMU_SYSTEMS
        switch = next(s for s in PC_EMU_SYSTEMS if s.id == "switch")
        path = self.base / "roms" / "switch" / "Some Game.lnk"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"")
        game = Game(switch, path, "Some Game", None, "switch:Some Game.lnk")
        cmd = launcher.plan(self.cfg("pc"), game)
        self.assertEqual(cmd, [launcher.OPEN_URI, str(path)])
        opened = []
        self.assertEqual(launcher.open_uri(cmd[1], opener=opened.append), (True, ""))
        self.assertEqual(opened, [str(path)])
        self.assertIn(".lnk", switch.extensions)

    def test_ps3_folder_and_serial_file(self):
        from cartshelf.systems import PC_EMU_SYSTEMS
        ps3 = next(s for s in PC_EMU_SYSTEMS if s.id == "ps3")
        exe = self.base / "EmuDeck" / "Emulators" / "RPCS3" / "rpcs3.exe"
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"")
        folder = self.base / "roms" / "ps3" / "Big Game.ps3"
        folder.mkdir(parents=True)
        cmd = launcher.plan(self.cfg("pc"), Game(ps3, folder, "Big Game", None, "ps3:Big Game.ps3"))
        self.assertEqual(list(cmd), [str(exe), "--no-gui", str(folder)])   # the folder itself is the ROM
        serial = self.base / "roms" / "ps3" / "Small.ps3"
        serial.write_text("NPUB30133", encoding="utf-8")
        cmd = launcher.plan(self.cfg("pc"), Game(ps3, serial, "Small", None, "ps3:Small.ps3"))
        self.assertEqual(cmd[0], launcher.NO_EMULATOR)
        self.assertIn("serial", cmd[1])

    def test_moved_game_file_is_a_message(self):
        g = self.game("gba", "Gone.gba")
        g.path.unlink()
        cmd = launcher.plan(self.cfg("pc"), g)
        self.assertEqual(cmd[0], launcher.NO_EMULATOR)
        self.assertIn("not found", cmd[1])
        self.assertIn("Rescan", cmd[1])

    def test_handheld_and_dev_keep_emulatorlauncher(self):
        g = self.game("gba", "A Game.gba")
        for profile in ("desktop-dev", "rg34xx-sp"):
            cfg = self.cfg(profile)
            self.assertEqual(launcher.plan(cfg, g), launcher.build_command(cfg, g))

    def test_run_passes_the_folder(self):
        cmd = launcher.Command(["x.exe"])
        cmd.cwd = "D:/emu"
        with mock.patch.object(launcher.subprocess, "call", return_value=0) as call:
            launcher.run(cmd)
        self.assertEqual(call.call_args.kwargs["cwd"], "D:/emu")
        with mock.patch.object(launcher.subprocess, "call", return_value=0) as call:
            launcher.run(["emulatorlauncher"])
        self.assertNotIn("cwd", call.call_args.kwargs)


if __name__ == "__main__":
    unittest.main()
