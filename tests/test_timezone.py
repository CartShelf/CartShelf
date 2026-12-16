"""Time zone (timezone.py): Knulli's system.timezone, the row's places, applying, Find my time zone."""
import os
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf import timezone  # noqa: E402
from cartshelf.device import BatoceraConf  # noqa: E402

JAN = 1767225600.0      # 2026-01-01 00:00 UTC (no daylight saving in the north)
JUL = 1782864000.0      # 2026-07-01 00:00 UTC

try:
    from zoneinfo import ZoneInfo
    ZoneInfo("America/New_York")
    HAVE_TZDATA = True
except Exception:       # Windows without the tzdata package
    HAVE_TZDATA = False


class FakeDevice:
    def __init__(self, live=False, answers=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup = tmp.cleanup
        self.conf = BatoceraConf(Path(tmp.name) / "batocera.conf")
        self.conf.path.write_text("# knulli.conf\n", encoding="utf-8")
        self.live = live
        self.answers = answers or {}
        self.ran = []

    def run(self, *cmd, timeout=10):
        self.ran.append(cmd)
        return self.answers.get(cmd[1] if len(cmd) > 1 else cmd[0])


class FakeApp:
    def __init__(self, device):
        self.device = device
        self.said = []

    def notify(self, text, seconds=2.2, whole=False):
        self.said.append(text)


class Names(unittest.TestCase):
    def test_valid_names(self):
        with mock.patch.object(timezone, "ZONEINFO", Path("/no/such/zoneinfo")):
            for good in ("UTC", "Europe/Paris", "America/Argentina/Buenos_Aires", "Etc/GMT+5", "America/Port-au-Prince"):
                self.assertTrue(timezone.valid(good), good)
            for bad in ("", "paris", "Europe/../etc/passwd", "Europe/Paris; reboot", "/etc/localtime", "A/B/C/D",
                        "Europe/Pa\nris", "Europe/ Paris"):
                self.assertFalse(timezone.valid(bad), repr(bad))

    def test_device_needs_a_zoneinfo_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "Europe").mkdir()
            (Path(tmp) / "Europe" / "Paris").write_bytes(b"TZif")
            with mock.patch.object(timezone, "ZONEINFO", Path(tmp)):
                self.assertTrue(timezone.valid("Europe/Paris"))
                self.assertFalse(timezone.valid("Europe/Atlantis"))

    def test_every_listed_place_is_a_zone_once(self):
        zones = [z for z, _ in timezone.ZONES]
        self.assertEqual(len(zones), len(set(zones)))
        with mock.patch.object(timezone, "ZONEINFO", Path("/no/such/zoneinfo")):
            self.assertTrue(all(timezone.valid(z) for z in zones))


@unittest.skipUnless(HAVE_TZDATA, "no tzdata on this PC")
class Labels(unittest.TestCase):
    def test_offsets(self):
        self.assertEqual(timezone.offset("America/New_York", JAN), "UTC-5")
        self.assertEqual(timezone.offset("America/New_York", JUL), "UTC-4")
        self.assertEqual(timezone.offset("Asia/Kolkata", JAN), "UTC+5:30")
        self.assertEqual(timezone.offset("UTC", JAN), "UTC")
        self.assertEqual(timezone.label("America/New_York", JAN), "New York (UTC-5)")
        self.assertEqual(timezone.label("UTC", JAN), "UTC")
        self.assertEqual(timezone.label("America/Port_of_Spain", JAN), "Port of Spain (UTC-4)")

    def test_options_west_to_east_and_current_kept(self):
        dev = FakeDevice()
        dev.conf.set("system.timezone", "America/Port_of_Spain")        # set in EmulationStation: not in the list
        keys = [k for k, _ in timezone.options(dev, JAN)]
        self.assertEqual(keys[0], "Pacific/Honolulu")
        self.assertEqual(keys[-1], "Pacific/Auckland")
        self.assertIn("America/Port_of_Spain", keys)
        mins = [timezone._minutes(k, JAN) for k in keys]
        self.assertEqual(mins, sorted(mins))


class Applying(unittest.TestCase):
    def test_pc_writes_the_conf_only(self):
        dev = FakeDevice(live=False)
        with mock.patch.dict(os.environ, {}, clear=False):
            before = os.environ.get("TZ")
            self.assertTrue(timezone.apply(dev, "Europe/Paris"))
            self.assertEqual(os.environ.get("TZ"), before)
        self.assertEqual(dev.conf.get("system.timezone"), "Europe/Paris")
        self.assertEqual(dev.ran, [])
        self.assertIn("system.timezone=Europe/Paris", dev.conf.path.read_text(encoding="utf-8"))

    def test_device_runs_knullis_tz_and_sets_tz(self):
        dev = FakeDevice(live=True)
        with mock.patch.object(timezone, "ZONEINFO", Path("/no/such/zoneinfo")), \
                mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(timezone.time, "tzset", create=True) as tzset:
            self.assertTrue(timezone.apply(dev, "Asia/Tokyo"))
            self.assertEqual(os.environ["TZ"], "Asia/Tokyo")
            tzset.assert_called_once()
        self.assertEqual(dev.ran[0][1:], ("tz", "Asia/Tokyo"))
        self.assertTrue(dev.ran[0][0].endswith("-config"))

    def test_knulli_config_without_batocera_config(self):
        """The SPs have knulli-config and no batocera-config (SP 4, read 2026-12-16): knulli-config is run."""
        import shutil
        dev = FakeDevice(live=True)
        only_knulli = lambda cmd: f"/usr/bin/{cmd}" if cmd.startswith("knulli-") else None   # noqa: E731
        with mock.patch.object(timezone, "ZONEINFO", Path("/no/such/zoneinfo")), mock.patch.object(shutil, "which", only_knulli), \
                mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(timezone.time, "tzset", create=True):
            self.assertTrue(timezone.apply(dev, "America/New_York"))
            self.assertEqual(dev.ran[0], ("knulli-config", "tz", "America/New_York"))
            dev.answers["detect"] = "America/New_York"
            self.assertEqual(timezone.detect(dev), "America/New_York")
            self.assertEqual(dev.ran[-1][0], "knulli-timezone")

    def test_bad_zone_changes_nothing(self):
        dev = FakeDevice(live=True)
        self.assertFalse(timezone.apply(dev, "Europe/Paris; rm -rf /"))
        self.assertEqual(dev.ran, [])
        self.assertEqual(dev.conf.get("system.timezone"), "")

    def test_current_default(self):
        self.assertEqual(timezone.current(FakeDevice()), "UTC")


class Finding(unittest.TestCase):
    def run_find(self, answer):
        dev = FakeDevice(live=True, answers={"detect": answer})
        app = FakeApp(dev)
        got = []
        with mock.patch.object(timezone, "ZONEINFO", Path("/no/such/zoneinfo")), \
                mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(timezone.time, "tzset", create=True):
            timezone.find(app, done=got.append).join(5)
        return dev, app, got

    def test_found(self):
        dev, app, got = self.run_find("America/Chicago\n")
        self.assertEqual(got, ["America/Chicago"])
        self.assertEqual(dev.conf.get("system.timezone"), "America/Chicago")
        self.assertTrue(app.said[-1].startswith("Time zone: Chicago"))

    def test_found_shows_on_the_open_row(self):
        dev = FakeDevice(live=True, answers={"detect": "America/Chicago\n"})
        app = FakeApp(dev)
        from cartshelf.menus import Menu
        app.menu = Menu("Clock", [timezone.row(app), timezone.find_row(app)])
        app.menu.load()
        with mock.patch.object(timezone, "ZONEINFO", Path("/no/such/zoneinfo")), \
                mock.patch.dict(os.environ, {}, clear=False), mock.patch.object(timezone.time, "tzset", create=True):
            timezone.find(app).join(5)
        row = app.menu.items[0]
        self.assertEqual(row.value, "America/Chicago")   # SP 4 rc4: it kept the old zone until the page was reopened
        self.assertIn("America/Chicago", dict(row.options))

    def test_nothing_found(self):
        for answer in (None, "", "<html>error</html>"):
            dev, app, got = self.run_find(answer)
            self.assertEqual(got, [""])
            self.assertEqual(dev.conf.get("system.timezone"), "")
            self.assertIn("Wi-Fi", app.said[-1])

    def test_find_does_not_block_the_menu(self):
        gate = threading.Event()
        dev = FakeDevice(live=True)
        dev.run = lambda *cmd, timeout=10: gate.wait(5) and "Europe/Rome"
        app = FakeApp(dev)
        t = timezone.find(app)
        self.assertTrue(t.is_alive())               # find() returned while the lookup still waits
        self.assertEqual(app.said, ["Finding your time zone..."])
        gate.set()
        t.join(5)


class Rows(unittest.TestCase):
    def test_rows(self):
        app = FakeApp(FakeDevice())
        r = timezone.row(app)
        self.assertEqual((r.label, r.kind), ("Time zone", "choice"))
        r.set("Europe/Berlin")
        self.assertEqual(app.device.conf.get("system.timezone"), "Europe/Berlin")
        f = timezone.find_row(app)
        self.assertEqual((f.label, f.kind), ("Find my time zone", "action"))


if __name__ == "__main__":
    unittest.main()
