"""launcher.plan / open_uri (PC/Lite split step 2, 2026-11-22): ROM games keep the exact
emulatorlauncher command; games with a link are opened, never run as a program."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import config, launcher
from cartshelf.library import Game
from cartshelf.systems import SYSTEMS


def game(sid="gba", path="/userdata/roms/gba/Game.zip", uri=None):
    system = next(s for s in SYSTEMS if s.id == sid)
    g = Game(system, Path(path), "Game", None, path)
    if uri:
        g.uri = uri
    return g


class PlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch.object(config, "on_device", lambda: True):
            self.cfg = config.load_config(data=tmp.name)

    def test_rom_game_is_build_command(self):
        pads = [{"index": 0, "guid": "g", "name": "n", "devicepath": None, "buttons": 1, "hats": 0, "axes": 0}]
        for g in (game(), game("ports", "/userdata/roms/ports/X.sh")):
            self.assertEqual(launcher.plan(self.cfg, g, pads), launcher.build_command(self.cfg, g, pads))
            self.assertFalse(launcher.is_uri(launcher.plan(self.cfg, g, pads)))

    def test_uri_game_opens_link(self):
        g = game(uri="steam://rungameid/70")
        cmd = launcher.plan(self.cfg, g)
        self.assertEqual(cmd, [launcher.OPEN_URI, "steam://rungameid/70"])
        self.assertTrue(launcher.is_uri(cmd))

    def test_open_uri_uses_opener(self):
        seen = []
        self.assertEqual(launcher.open_uri("steam://rungameid/70", opener=seen.append), (True, ""))
        self.assertEqual(seen, ["steam://rungameid/70"])

    def test_open_uri_failure_is_a_message(self):
        def boom(uri):
            raise OSError("no handler")
        ok, msg = launcher.open_uri("x://y", opener=boom)
        self.assertFalse(ok)
        self.assertEqual(msg, "Couldn't open the launcher: is it still installed?")
        self.assertEqual(launcher.open_uri("steam://rungameid/70", opener=boom)[1],
                         "Couldn't open Steam: is it still installed?")

    def test_link_owner_names(self):
        self.assertEqual(launcher.link_owner("com.epicgames.launcher://apps/x?action=launch"),
                         "the Epic Games Launcher")
        self.assertEqual(launcher.link_owner(r"shell:AppsFolder\Microsoft.4297127D64EC6_8wekyb3d8bbwe!Minecraft"),
                         "the Minecraft Launcher")
        self.assertEqual(launcher.link_owner("C:/ROMs/switch/Game.LNK"), "this shortcut")
        self.assertEqual(launcher.link_owner(r"C:/ProgramData/Microsoft/Windows/Start Menu/Programs/Riot Games/VALORANT.lnk"), "this shortcut")
        self.assertEqual(launcher.link_owner("riot:valorant.live"), "the Riot Client")

    def test_a_program_starts_in_its_own_folder(self):
        for uri, want in (("C:\\Games\\My Recomp\\game.exe", "C:\\Games\\My Recomp"), ("D:/a/b.BAT", "D:\\a"), ("C:\\x.cmd", "C:\\"),
                          ("\\\\pc\\share\\dir\\g.exe", "\\\\pc\\share\\dir"), ("C:\\Games\\a..b\\game.exe", "C:\\Games\\a..b"),
                          ("C:\\Games\\game.lnk", None), ("C:\\Games\\read.me.txt", None), ("C:game.exe", None), ("game.exe", None),
                          ("steam://rungameid/70", None), ("steam://run/x.exe", None), ("com.epicgames.launcher://apps/a.exe", None),
                          ("shell:AppsFolder\\x.exe", None)):
            self.assertEqual(launcher.program_folder(uri), want, uri)
            with mock.patch("os.startfile", create=True) as started:
                self.assertEqual(launcher.open_uri(uri, platform="win32"), (True, ""))
            started.assert_called_once_with(uri, **({} if want is None else {"cwd": want}))

    def test_an_older_python_has_no_cwd(self):
        with mock.patch("os.startfile", create=True) as started, mock.patch("sys.version_info", (3, 9, 13)):
            self.assertEqual(launcher.open_uri("C:\\Games\\game.exe", platform="win32"), (True, ""))
        started.assert_called_once_with("C:\\Games\\game.exe")

    def test_open_uri_linux_and_mac_commands(self):
        with mock.patch.object(launcher.subprocess, "Popen") as popen:
            launcher.open_uri("steam://x", platform="linux")
            launcher.open_uri("steam://x", platform="darwin")
        self.assertEqual([c.args[0][0] for c in popen.call_args_list], ["xdg-open", "open"])


if __name__ == "__main__":
    unittest.main()
