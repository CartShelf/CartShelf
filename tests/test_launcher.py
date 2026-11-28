"""Launch command tests: controller details passed like EmulationStation does."""
import sys
import unittest
from pathlib import Path, PurePosixPath
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import launcher  # noqa: E402
from cartshelf.config import Config as _Config  # noqa: E402
from cartshelf.library import Game  # noqa: E402
from cartshelf.systems import BY_ID  # noqa: E402


def Config():
    return _Config(roms_dir=Path("/userdata/roms"), data_dir=Path("/tmp"), dry_run=False, fullscreen=True)

PAD = {"index": 0, "guid": "19000000010000000100000000010000", "name": "Anbernic RG34XX-SP Controller",
       "devicepath": "/dev/input/event1", "buttons": 17, "hats": 1, "axes": 4}

PROC = """I: Bus=0019 Vendor=0001 Product=0001 Version=0100
N: Name="axp2202-pek"
H: Handlers=kbd event0

I: Bus=0019 Vendor=0001 Product=0001 Version=0100
N: Name="Anbernic RG34XX-SP Controller"
P: Phys=
H: Handlers=event1 js0
"""


def game(system="ports", path="/userdata/roms/ports/Example Port.sh"):
    return Game(system=BY_ID[system], path=PurePosixPath(path), title="Example Port", label=None, key="k", label_kind=None)


class LauncherTests(unittest.TestCase):
    def test_controller_args_match_es(self):
        args = launcher.controller_args([PAD])
        self.assertEqual(args, ["-p1index", "0", "-p1guid", PAD["guid"], "-p1name", PAD["name"],
                                "-p1devicepath", "/dev/input/event1",
                                "-p1nbbuttons", "17", "-p1nbhats", "1", "-p1nbaxes", "4"])

    def test_second_pad_is_player_two_and_missing_path_is_left_out(self):
        two = dict(PAD, index=1, devicepath=None, name="8BitDo Pro 2")
        args = launcher.controller_args([PAD, two])
        self.assertIn("-p2name", args)
        self.assertNotIn("-p2devicepath", args)

    def test_command_puts_pads_before_system(self):
        cmd = launcher.build_command(Config(), game(), [PAD])
        self.assertEqual(cmd[0], "emulatorlauncher")
        self.assertEqual(cmd[1:3], ["-p1index", "0"])
        self.assertEqual(cmd[-4:], ["-system", "ports", "-rom", "/userdata/roms/ports/Example Port.sh"])

    def test_other_commands_get_no_pad_args(self):
        cfg = Config()
        cfg.launch_overrides = {"ports": ["/bin/bash", "{rom}"]}
        self.assertEqual(launcher.build_command(cfg, game(), [PAD]), ["/bin/bash", "/userdata/roms/ports/Example Port.sh"])
        self.assertNotIn("-p1index", launcher.build_command(Config(), game(), []))

    def test_port_script_on_n64_shelf_starts_as_a_port(self):
        soh = game("n64", "/userdata/roms/n64/Ship of Harkinian.sh")
        self.assertEqual(launcher.build_command(Config(), soh)[-4:],
                         ["-system", "ports", "-rom", "/userdata/roms/n64/Ship of Harkinian.sh"])
        rom = game("n64", "/userdata/roms/n64/Super Mario 64 (USA).z64")
        self.assertEqual(launcher.build_command(Config(), rom)[2], "n64")
        cfg = Config()
        cfg.launch_overrides = {"ports": ["/bin/bash", "{rom}"]}
        self.assertEqual(launcher.build_command(cfg, soh), ["/bin/bash", "/userdata/roms/n64/Ship of Harkinian.sh"])

    def test_event_devices(self):
        self.assertEqual(launcher.event_devices(PROC)["Anbernic RG34XX-SP Controller"], "/dev/input/event1")

    def test_refused_pad_args_retry_without_them(self):
        cmd = launcher.build_command(Config(), game(), [PAD])
        calls = []

        def fake_call(c, env=None):
            calls.append(c)
            return 2 if "-p1index" in c else 0
        with mock.patch.object(launcher.subprocess, "call", fake_call):
            ok, _ = launcher.run(cmd)
        self.assertTrue(ok)
        self.assertEqual(calls[1], ["emulatorlauncher", "-system", "ports", "-rom", "/userdata/roms/ports/Example Port.sh"])

    def test_game_env_fills_knulli_values_on_device(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            env = launcher.game_env({"HOME": "/", "PATH": "/usr/bin"}, device_home=Path(tmp))
        self.assertEqual(env["HOME"], "/userdata/system")
        self.assertEqual(env["LANG"], "en_US.UTF-8")
        self.assertEqual(env["PATH"], "/usr/bin")

    def test_game_env_leaves_pc_alone(self):
        env = launcher.game_env({"HOME": "/"}, device_home=Path("/no/such/folder"))
        self.assertEqual(env, {"HOME": "/"})


if __name__ == "__main__":
    unittest.main()
