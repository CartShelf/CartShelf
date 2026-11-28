"""moonlight.py (2026-11-22): settings, parsing, commands, the cache, pairing with a fake `moonlight` program,
the shelf's games and the launch plan. No real moonlight, host or network."""
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from cartshelf import config, launcher, moonlight, systems
from cartshelf.library import LinkGame

FAKE = r'''
import sys, time
args = sys.argv[1:]
mode = args[0]
host = args[1] if len(args) > 1 else ""
if host == "badhost":
    print("Unable to connect to badhost"); sys.exit(1)
if mode == "pair":
    print("Moonlight Embedded 2.7.0")
    print("Please enter the following PIN on the target PC: 4821", flush=True)
    time.sleep(0.3)
    print("Succesfully paired")
elif mode == "list":
    print("1. Desktop"); print("2. Steam Big Picture"); print("3. Example Game")
'''


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.fake = self.dir / "fake_moonlight.py"
        self.fake.write_text(FAKE, encoding="utf-8")
        self.addCleanup(systems.EXTRA.pop, "moonlight", None)

    def runner(self, cmd, timeout):
        done = subprocess.run([sys.executable, str(self.fake)] + cmd[1:], capture_output=True, text=True, timeout=10)
        return done.returncode, done.stdout + done.stderr

    def popen(self, cmd, **kw):
        return subprocess.Popen([sys.executable, str(self.fake)] + cmd[1:], **kw)

    def paired(self, host="192.168.1.50", **extra):
        moonlight.save(self.dir, {"host": host, "paired": True, **extra})


class SettingsTests(Base):
    def test_defaults_when_nothing_saved(self):
        s = moonlight.load(self.dir)
        self.assertEqual((s["host"], s["paired"], s["quality"]), ("", False, "720p30"))
        self.assertFalse(moonlight.is_set_up(self.dir))

    def test_round_trip_and_paired_needs_a_host(self):
        self.paired("192.168.1.70", quality="480p30", bitrate=3)
        s = moonlight.load(self.dir)
        self.assertEqual((s["host"], s["quality"], s["bitrate"], s["paired"]), ("192.168.1.70", "480p30", 3, True))
        moonlight.save(self.dir, {"host": "", "paired": True})
        self.assertFalse(moonlight.load(self.dir)["paired"])

    def test_damaged_file_means_not_set_up(self):
        (self.dir / "moonlight.json").write_text("{not json", encoding="utf-8")
        self.assertFalse(moonlight.is_set_up(self.dir))

    def test_host_must_be_an_address(self):
        self.assertEqual(moonlight.clean_host(" 192.168.1.5 "), "192.168.1.5")
        self.assertEqual(moonlight.clean_host("my-pc.local"), "my-pc.local")
        for bad in ("", "a b", "x; rm -rf /", "-evil", "$(id)", "a" * 300):
            self.assertEqual(moonlight.clean_host(bad), "", bad)

    def test_unknown_quality_falls_back(self):
        (self.dir / "moonlight.json").write_text(json.dumps({"host": "h", "paired": True, "quality": "8k240"}), encoding="utf-8")
        self.assertEqual(moonlight.load(self.dir)["quality"], "720p30")


class ParseTests(unittest.TestCase):
    def test_pin(self):
        self.assertEqual(moonlight.parse_pin("Please enter the following PIN on the target PC: 0427"), "0427")
        self.assertEqual(moonlight.parse_pin("nothing here"), "")
        self.assertEqual(moonlight.parse_pin("version 2.7.0 build 12345"), "")

    def test_apps(self):
        text = "Searching...\n1. Desktop\n2. Steam Big Picture\n 3.  Example Game \n2. Desktop\nnoise"
        self.assertEqual(moonlight.parse_apps(text), ["Desktop", "Steam Big Picture", "Example Game"])
        self.assertEqual(moonlight.parse_apps(""), [])

    def test_explain_never_returns_raw_output(self):
        self.assertIn("isn't installed", moonlight.explain(-1, ""))
        self.assertIn("in time", moonlight.explain(-2, ""))
        self.assertIn("Can't reach", moonlight.explain(1, "Unable to connect to x"))
        self.assertIn("Not paired", moonlight.explain(1, "You must pair with the PC first"))
        self.assertNotIn("SECRET", moonlight.explain(3, "SECRET stuff"))


class CommandTests(Base):
    def test_stream_command_is_an_argument_list_with_the_app_as_one_argument(self):
        self.paired()
        cmd = moonlight.stream_command("/usr/bin/moonlight", self.dir, moonlight.load(self.dir), 'Evil "App"; ls')
        self.assertEqual(cmd[:3], ["/usr/bin/moonlight", "stream", "192.168.1.50"])
        self.assertEqual(cmd[cmd.index("-app") + 1], 'Evil "App"; ls')
        for flag, value in (("-width", "1280"), ("-height", "720"), ("-fps", "30"), ("-bitrate", "5000"),
                            ("-codec", "h264"), ("-platform", "sdl")):
            self.assertEqual(cmd[cmd.index(flag) + 1], value)
        self.assertEqual(cmd[cmd.index("-keydir") + 1], str(self.dir / "moonlight"))

    def test_quality_and_bitrate_choices(self):
        self.paired(quality="720p60", bitrate=10)
        opts = moonlight.stream_options(moonlight.load(self.dir))
        self.assertEqual(opts[opts.index("-fps") + 1], "60")
        self.assertEqual(opts[opts.index("-bitrate") + 1], "10000")
        self.paired(quality="480p30")
        opts = moonlight.stream_options(moonlight.load(self.dir))
        self.assertEqual((opts[opts.index("-width") + 1], opts[opts.index("-bitrate") + 1]), ("854", "3000"))

    def test_find_client(self):
        self.assertEqual(moonlight.find_client({}, which=lambda n: "/bin/moonlight", exists=lambda p: False), "/bin/moonlight")
        self.assertEqual(moonlight.find_client({}, which=lambda n: None, exists=lambda p: p == "/usr/bin/moonlight"),
                         "/usr/bin/moonlight")
        self.assertEqual(moonlight.find_client({}, which=lambda n: None, exists=lambda p: False), "")
        self.assertEqual(moonlight.find_client({"client": "/opt/ml"}, which=lambda n: None, exists=lambda p: p == "/opt/ml"),
                         "/opt/ml")

    def test_real_runner_reports_missing_program(self):
        code, _ = moonlight.real_runner(["/definitely/not/here"], 2)
        self.assertEqual(code, -1)


class ListTests(Base):
    def test_list_apps_with_the_fake(self):
        self.paired()
        ok, apps = moonlight.list_apps(self.dir, runner=self.runner, client="x")
        self.assertTrue(ok)
        self.assertEqual(apps, ["Desktop", "Steam Big Picture", "Example Game"])

    def test_unreachable_host_gives_a_message(self):
        self.paired("badhost")
        ok, msg = moonlight.list_apps(self.dir, runner=self.runner, client="x")
        self.assertFalse(ok)
        self.assertIn("Can't reach", msg)

    def test_no_host_or_no_client(self):
        ok, msg = moonlight.list_apps(self.dir, runner=self.runner, client="x")
        self.assertFalse(ok)
        self.paired()
        with mock.patch.object(moonlight, "find_client", lambda *a, **k: ""):
            ok, msg = moonlight.list_apps(self.dir, runner=self.runner)
        self.assertIn("isn't installed", msg)


class PairingTests(Base):
    def test_pair_shows_the_pin_then_succeeds(self):
        p = moonlight.Pairing(self.dir, "192.168.1.50", "x", popen=self.popen)
        p.start()
        deadline = time.monotonic() + 10
        while not p.pin and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(p.pin, "4821")
        while not p.done and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(p.done and p.ok)
        self.assertTrue((self.dir / "moonlight").is_dir())      # the key folder exists

    def test_pair_failure_is_a_message(self):
        p = moonlight.Pairing(self.dir, "badhost", "x", popen=self.popen)
        p.start()
        deadline = time.monotonic() + 10
        while not p.done and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(p.done)
        self.assertFalse(p.ok)
        self.assertIn("Can't reach", p.text)

    def test_missing_client(self):
        def boom(*a, **k):
            raise FileNotFoundError()
        p = moonlight.Pairing(self.dir, "h", "x", popen=boom)
        p.start()
        deadline = time.monotonic() + 5
        while not p.done and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertFalse(p.ok)
        self.assertIn("isn't installed", p.text)


class CacheAndShelfTests(Base):
    def cfg(self):
        return mock.Mock(data_dir=self.dir)

    def test_not_set_up_changes_nothing(self):
        self.assertEqual(moonlight.games(self.dir), {})
        base = systems.SYSTEMS
        self.assertEqual(moonlight.visible_systems(base, self.dir), tuple(base))
        self.assertFalse(moonlight.setup(self.cfg()))
        self.assertNotIn("moonlight", systems.EXTRA)

    def test_set_up_adds_the_shelf_last_and_registers_it(self):
        self.paired()
        base = systems.SYSTEMS
        vis = moonlight.visible_systems(base, self.dir)
        self.assertEqual(vis[:-1], tuple(base))
        self.assertEqual(vis[-1].id, "moonlight")
        self.assertEqual(moonlight.visible_systems(vis, self.dir), vis)     # no duplicate
        self.assertTrue(moonlight.setup(self.cfg()))
        self.assertIn("moonlight", systems.EXTRA)

    def test_games_come_from_the_cache_only(self):
        self.paired()
        self.assertEqual(moonlight.games(self.dir), {})                       # nothing cached yet
        moonlight.save_apps(self.dir, "192.168.1.50", ["Steam Big Picture", "Desktop"])
        found = moonlight.games(self.dir)["moonlight"]
        self.assertEqual([g.title for g in found], ["Desktop", "Steam Big Picture"])
        self.assertTrue(all(isinstance(g, LinkGame) and g.key.startswith("moonlight:") for g in found))
        self.assertEqual(found[0].system.id, "moonlight")

    def test_cache_for_another_host_is_ignored(self):
        self.paired("192.168.1.80")
        moonlight.save_apps(self.dir, "192.168.1.50", ["Desktop"])
        self.assertEqual(moonlight.games(self.dir), {})

    def test_odd_app_names_get_safe_paths(self):
        self.paired()
        moonlight.save_apps(self.dir, "192.168.1.50", ['A:B/C "x"'])
        g = moonlight.games(self.dir)["moonlight"][0]
        self.assertNotIn(":", g.path.name)
        self.assertEqual(moonlight.app_name(g), 'A:B/C "x"')

    def test_stale(self):
        self.paired()
        self.assertTrue(moonlight.stale(self.dir))
        moonlight.save_apps(self.dir, "h", ["x"], now=1000.0)
        self.assertFalse(moonlight.stale(self.dir, now=1100.0))
        self.assertTrue(moonlight.stale(self.dir, now=1000.0 + moonlight.REFRESH_EVERY + 1))

    def test_forget_removes_everything_and_the_shelf(self):
        self.paired()
        moonlight.save_apps(self.dir, "192.168.1.50", ["Desktop"])
        (self.dir / "moonlight").mkdir(exist_ok=True)
        (self.dir / "moonlight" / "key.pem").write_text("x")
        moonlight.setup(self.cfg())
        moonlight.forget(self.dir)
        self.assertFalse(moonlight.is_set_up(self.dir))
        self.assertFalse((self.dir / "moonlight").exists())
        self.assertFalse((self.dir / "moonlight_apps.json").exists())
        self.assertNotIn("moonlight", systems.EXTRA)

    def test_library_cache_reads_moonlight_games_back(self):
        from cartshelf import library_cache
        self.paired()
        moonlight.save_apps(self.dir, "192.168.1.50", ["Desktop"])
        moonlight.setup(self.cfg())
        lib = moonlight.games(self.dir)
        cache = self.dir / "cache.json"
        library_cache.save(cache, lib, self.dir / "roms", self.dir / "labels")
        back = library_cache.load(cache, self.dir / "roms", self.dir / "labels")
        self.assertEqual([g.key for g in back["moonlight"]], ["moonlight:Desktop"])


class PlanTests(Base):
    def setUp(self):
        super().setUp()
        with mock.patch.object(config, "on_device", lambda: True):
            self.cfg = config.load_config(data=str(self.dir))
        moonlight.save_apps(self.dir, "192.168.1.50", ["Example Game"])
        self.game = LinkGame(systems.MOONLIGHT_SYSTEM, self.dir / "x.moonlight", "Example Game", None,
                             "moonlight:Example Game")

    def test_launch_command(self):
        self.paired()
        with mock.patch.object(moonlight, "find_client", lambda *a, **k: "/usr/bin/moonlight"), \
                mock.patch.object(moonlight, "reachable", lambda *a, **k: True):
            cmd = launcher.plan(self.cfg, self.game)
        self.assertEqual(cmd[:4], ["/usr/bin/moonlight", "stream", "192.168.1.50", "-app"])
        self.assertEqual(cmd[4], "Example Game")
        self.assertFalse(launcher.is_uri(cmd))

    def test_not_paired_client_missing_and_pc_off_are_messages(self):
        cmd = launcher.plan(self.cfg, self.game)
        self.assertEqual(cmd[0], launcher.NO_EMULATOR)
        self.paired()
        with mock.patch.object(moonlight, "find_client", lambda *a, **k: ""):
            self.assertEqual(launcher.plan(self.cfg, self.game)[0], launcher.NO_EMULATOR)
        with mock.patch.object(moonlight, "find_client", lambda *a, **k: "/usr/bin/moonlight"), \
                mock.patch.object(moonlight, "reachable", lambda *a, **k: False):
            cmd = launcher.plan(self.cfg, self.game)
        self.assertEqual(cmd[0], launcher.NO_EMULATOR)
        self.assertIn("Can't reach", cmd[1])

    def test_other_systems_are_untouched(self):
        from cartshelf.library import Game
        g = Game(next(s for s in systems.SYSTEMS if s.id == "gba"), Path("/userdata/roms/gba/G.zip"), "G", None, "gba:G.zip")
        self.assertEqual(launcher.plan(self.cfg, g), launcher.build_command(self.cfg, g))

    def test_reachable_uses_the_connect_hook(self):
        calls = []

        class Sock:
            def close(self):
                calls.append("close")
        self.assertTrue(moonlight.reachable("h", connect=lambda addr, t: Sock()))

        def refuse(addr, t):
            raise OSError("no")
        self.assertFalse(moonlight.reachable("h", connect=refuse))


if __name__ == "__main__":
    unittest.main()
