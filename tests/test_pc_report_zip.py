"""pc/report_zip.py (owner, 2026-11-25): RetroShelf-report.zip, kept up to date by itself, beside the program for the zip / friend build, else in the  [RENAME-STEP2]
data folder. The test opens the zip and fails on any absolute path, the user's name, a folder's name from a path, or a key / password / token.
Everything is made up in a temporary folder; the zip is never written anywhere else (the program's folder is a made-up one too)."""
import faulthandler
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from cartshelf import __version__
from cartshelf.pc import crash_log, demo_games, report_zip as rz

USER = "zelmabranwen"
FOLDERS = ("Zelmas Secret Stuff", "OneDrive - Branwen Family", "Hidden Archive Folder", "bigserver", "privshare")
KEYS = ("abc123SECRETtoken", "hunter2pass", "sk_live_51HzzQ", "Zelma.Login@example.com", "s3ss10nId")


def log_text(home: str) -> str:
    return "\n".join((
        f"2026-11-25 INFO root: roms={home}\\{FOLDERS[0]}\\ROMS data={home}\\AppData\\Roaming\\RetroShelf dry_run=False",  # RENAME-STEP2
        f"2026-11-25 INFO library: scanned D:\\{FOLDERS[1]}\\Games\\Amber Coast.sfc found 3 games",
        f"2026-11-25 INFO x: forward {home.replace(chr(92), '/')}/{FOLDERS[2]}/b.iso and \\\\{FOLDERS[3]}\\{FOLDERS[4]}\\c.iso",
        f"2026-11-25 WARNING steam: token={KEYS[0]}",
        f"2026-11-25 WARNING x: password: {KEYS[1]}",
        f"2026-11-25 INFO net: GET https://example.com/api?key={KEYS[2]}&x=1",
        f"2026-11-25 INFO epic: signed in as {KEYS[3]}",
        f"2026-11-25 INFO y: cookie session = {KEYS[4]}",
        f"2026-11-25 INFO z: the user {USER.upper()} started CartShelf",
        "2026-11-25 INFO closed",
    )) + "\n"


class Zip(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / "Users" / USER
        self.data = self.home / "AppData" / "Roaming" / "RetroShelf"  # RENAME-STEP2
        self.data.mkdir(parents=True)
        self.prog = self.base / "Downloads" / "RetroShelf-PC"  # RENAME-STEP2
        self.prog.mkdir(parents=True)
        for p in (mock.patch.dict(os.environ, {"USERNAME": USER, "USERPROFILE": str(self.home)}), mock.patch.dict(rz._last, {"sig": None})):
            p.start()
            self.addCleanup(p.stop)
        text = log_text(str(self.home))
        (self.data / "cartshelf.log").write_text(text, encoding="utf-8")
        (self.data / "crash.log").write_text("Traceback:\n  File \"" + str(self.home) + "\\x.py\", line 3\nValueError: " + KEYS[3] + "\n", encoding="utf-8")
        (self.data / "fault-last.log").write_text(f"Fatal Python error\n  File \"C:\\Users\\{USER}\\y.py\"\n", encoding="utf-8")
        (self.data / "scan-report.txt").write_text("CartShelf - scan report\n  Amber Coast.sfc\n", encoding="utf-8")
        (self.data / "config.json").write_text(json.dumps({"steam_api_key": KEYS[2], "roms_dir": str(self.home / FOLDERS[0])}), encoding="utf-8")
        (self.data / "accounts.json").write_text(json.dumps({"epic_login": KEYS[3]}), encoding="utf-8")       # (made up: crash_log hides its values)
        (self.data / "selftest.txt").write_text("x", encoding="utf-8")

    def opened(self, path):
        with zipfile.ZipFile(path) as z:
            return {n: z.read(n).decode("utf-8") for n in z.namelist()}

    def assert_clean(self, files: dict):
        for name, text in files.items():
            self.assertIsNone(re.search(r"(?<![A-Za-z])[A-Za-z]:[\\/]", text), (name, "a drive"))
            self.assertNotIn("\\\\", text, name)
            self.assertNotIn(USER, text.casefold(), name)
            for s in FOLDERS + KEYS + (str(self.base), "Users", "AppData", "Roaming"):
                self.assertNotIn(s.casefold(), text.casefold(), (name, s))

    def test_what_is_in_it_and_nothing_secret(self):
        got = rz.write(self.data, self.prog, "zip")
        self.assertEqual(got, self.prog / rz.NAME)
        files = self.opened(got)
        self.assertEqual(sorted(files), ["about.txt", "cartshelf.log", "crash.log", "fault-last.log", "scan-report.txt"])   # never the settings
        self.assert_clean(files)
        log = files["cartshelf.log"]
        for want in ("roms=...\\ROMS data=...\\RetroShelf dry_run=False", "scanned ...\\Amber Coast.sfc found 3 games", "forward ...\\c.iso",            # (two paths in one line: one "...\", nothing of either folder kept)  # RENAME-STEP2
                     "the user <user> started CartShelf", "INFO closed", "?***"):
            self.assertIn(want, log)
        self.assertNotIn("\r", log)
        about = files["about.txt"]
        for want in (f"CartShelf {__version__}", "build: zip", "Windows: ", "screen: "):
            self.assertIn(want, about)
        self.assertIn("  Amber Coast.sfc", files["scan-report.txt"])

    def test_about_is_scrubbed_too(self):
        with mock.patch("platform.version", return_value=f"10.0 {self.home}\\{FOLDERS[0]}\\odd.dll"):
            files = self.opened(rz.write(self.data, self.prog, "zip"))
        self.assert_clean(files)
        self.assertIn("...\\odd.dll", files["about.txt"])

    def test_a_big_log_its_newest_part(self):
        (self.data / "cartshelf.log").write_text("old line\n" * 400000 + log_text(str(self.home)), encoding="utf-8")
        with mock.patch.object(rz, "MOST_LOG", 4096):
            files = self.opened(rz.write(self.data, self.prog, "zip"))
        self.assertTrue(files["cartshelf.log"].startswith("(the start of this log was left out"))
        self.assertIn("INFO closed", files["cartshelf.log"])
        self.assert_clean(files)

    def run_text(self, n, version, extra=()):
        return "\n".join((f"2026-11-2{n} 10:00:00,000 INFO root: roms={self.home}\\{FOLDERS[0]}\\ROMS data={self.home}\\AppData\\Roaming\\RetroShelf "  # RENAME-STEP2
                          f"dry_run=False version={version}", f"2026-11-2{n} 10:00:01,000 INFO cartshelf: run {n}", *extra)) + "\n"

    def test_only_the_last_three_runs_from_both_files(self):
        """Friend report 2026-11-28: the last 3 runs only, split at main.py's "roms=... data=..." line; cartshelf.log.1 (the file before) too."""
        (self.data / "cartshelf.log.1").write_text("2026-11-20 INFO x: the end of a run whose start was turned over\n" + self.run_text(1, "0.9.0")
                                                     + self.run_text(2, "0.9.1", ("2026-11-22 10:00:02,000 ERROR x: an old error",)), encoding="utf-8")
        (self.data / "cartshelf.log").write_text(self.run_text(3, "0.9.1", (
            "2026-11-23 10:00:02,000 INFO cartshelf: controllers at start: Xbox Wireless Controller (SDL layout)",
            f"2026-11-23 10:00:03,000 ERROR cartshelf: launch failed: {self.home}\\{FOLDERS[2]}\\Game.iso",
            "Traceback (most recent call last):",
            "2026-11-23 10:00:04,000 INFO cartshelf: controllers changed: plugged in 8BitDo Pro 3 (no SDL layout) | gone none | now 2: "
            "8BitDo Pro 3 (no SDL layout); Xbox Wireless Controller (SDL layout)")) + self.run_text(4, "0.9.2"), encoding="utf-8")
        files = self.opened(rz.write(self.data, self.prog, "zip"))
        self.assert_clean(files)
        self.assertNotIn("cartshelf.log.1", files)                                          # (its runs are in cartshelf.log)
        log = files["cartshelf.log"]
        self.assertTrue(log.startswith("(only the last 3 runs of CartShelf: 2 older left out)\n"), log[:120])
        self.assertNotIn("run 1", log)
        self.assertNotIn("turned over", log)
        for want in ("run 2", "an old error", "run 3", "run 4"):
            self.assertIn(want, log)
        self.assertLess(log.index("run 2"), log.index("run 3"))
        about = files["about.txt"].split("\n")
        self.assertEqual(about[0], "last error: 2026-11-23 10:00:03,000 ERROR cartshelf: launch failed: ...\\Game.iso")   # on top, scrubbed
        self.assertIn("controllers: 8BitDo Pro 3 (no SDL layout); Xbox Wireless Controller (SDL layout)", about)
        self.assertIn("runs in this report: 3 (first: 0.9.1, last: 0.9.2)", about)

    def test_capped_at_512_kb(self):
        filler = tuple(f"2026-11-23 INFO x: line {i:06d} " + "z" * 80 for i in range(9000))           # ~0.9 MB in one run
        (self.data / "cartshelf.log").write_text(self.run_text(3, "0.9.2", filler), encoding="utf-8")
        log = self.opened(rz.write(self.data, self.prog, "zip"))["cartshelf.log"]
        self.assertLessEqual(len(log.encode("utf-8")), rz.LOG_CAP + 200)
        self.assertTrue(log.startswith("(the start of this log was left out: only its newest part)\n"))
        self.assertTrue(log.rstrip("\n").endswith("line 008999 " + "z" * 80))
        self.assertNotIn("line 000000", log)

    def test_about_without_runs_or_names(self):
        (self.data / "cartshelf.log").write_text("2026-11-23 INFO x: an old version's log\n", encoding="utf-8")
        about = self.opened(rz.write(self.data, self.prog, "zip"))["about.txt"]
        self.assertTrue(about.startswith("last error: none in these runs\n"))
        self.assertIn("controllers: not named in the log\nruns in this report: 1\n", about)
        (self.data / "cartshelf.log").unlink()
        files = self.opened(rz.write(self.data, self.prog, "zip"))
        self.assertNotIn("cartshelf.log", files)
        self.assertIn("runs in this report: 0", files["about.txt"])

    def test_where(self):
        self.assertEqual(rz.where(self.data, self.prog, "zip"), self.prog)
        self.assertEqual(rz.where(self.data, self.prog, "friend"), self.prog)
        self.assertEqual(rz.where(self.data, self.prog, "installed"), self.data)
        self.assertEqual(rz.where(self.data, None, "source"), self.data)
        with mock.patch.object(Path, "write_bytes", side_effect=PermissionError("Controlled folder access")), \
                self.assertLogs("cartshelf.pc.report_zip", "INFO") as said:
            self.assertEqual(rz.where(self.data, self.prog, "zip"), self.data)                 # (Program Files, read-only, blocked)
        self.assertIn("can't be written", said.output[0])
        from cartshelf.pc import rom_places
        real = rom_places._attributes
        for attr in (0x400000, 0x40000, 0x1000):                                             # only in the cloud
            with mock.patch.object(rom_places, "_attributes", lambda p, a=attr: a if Path(p) == self.prog else real(p)):
                self.assertEqual(rz.where(self.data, self.prog, "friend"), self.data, hex(attr))
        self.assertEqual(sorted(p.name for p in self.prog.iterdir()), [])                     # (the probe is gone)

    def test_both_places_written(self):
        self.assertEqual(rz.write(self.data, self.prog, "friend"), self.prog / rz.NAME)
        self.assertEqual(rz.write(self.data, self.prog, "installed"), self.data / rz.NAME)
        self.assertTrue((self.prog / rz.NAME).is_file() and (self.data / rz.NAME).is_file())
        self.assertFalse(list(self.prog.glob("*.part")) + list(self.data.glob("*.part")))

    def test_build_kind(self):
        self.assertEqual(rz.build_kind(self.prog), "zip")
        (self.prog / demo_games.MARKER).write_text("x")
        self.assertEqual(rz.build_kind(self.prog), "friend")
        (self.prog / "unins000.exe").write_bytes(b"MZ")
        self.assertEqual(rz.build_kind(self.prog), "installed")
        with mock.patch.object(sys, "frozen", False, create=True):
            self.assertEqual(rz.build_kind(), "source")
            self.assertIsNone(rz.program_dir())

    def test_only_when_something_changed(self):
        first = rz.write(self.data, self.prog, "zip")
        with mock.patch.object(rz.zipfile, "ZipFile", side_effect=AssertionError("written again")):
            self.assertEqual(rz.write(self.data, self.prog, "zip"), first)
        with open(self.data / "cartshelf.log", "a", encoding="utf-8") as f:
            f.write("2026-11-25 INFO more\n")
        self.assertIn("INFO more", self.opened(rz.write(self.data, self.prog, "zip"))["cartshelf.log"])
        (self.prog / rz.NAME).unlink()
        self.assertTrue(rz.write(self.data, self.prog, "zip").is_file())                     # (gone: made again)

    def test_never_raises(self):
        with mock.patch.object(rz, "_sources", side_effect=RuntimeError("odd")), self.assertLogs("cartshelf.pc.report_zip", "ERROR"):
            self.assertIsNone(rz.write(self.data, self.prog, "zip"))

    def test_its_own_thread_and_not_during_a_game(self):
        self.assertIsNone(rz.refresh(self.data, playing=True))
        with mock.patch.object(rz, "write") as w:
            t = rz.refresh(self.data)
            t.join(5)
        self.assertIsNot(t, threading.current_thread())
        w.assert_called_once_with(self.data)

    def test_the_end_waits_for_the_writers(self):
        """2026-11-27: a test's folder was removed while a rescan's zip was still being written (rmtree failed on RetroShelf-report.zip.part)."""  # RENAME-STEP2
        go, done = threading.Event(), []

        def slow(data):
            go.wait(5)
            done.append(rz.write(data, self.prog, "zip"))
        rz.start(slow, "report-zip", self.data)
        threading.Timer(0.2, go.set).start()
        self.assertTrue(rz.wait(5))
        self.assertEqual(done, [self.prog / rz.NAME])
        self.assertFalse((self.prog / (rz.NAME + ".part")).exists())

    def test_wait_has_an_end(self):
        stop = threading.Event()
        self.addCleanup(stop.set)
        rz.start(lambda: stop.wait(10), "report-zip")
        with self.assertLogs("cartshelf.pc.report_zip", "WARNING"):
            self.assertFalse(rz.wait(0.1))
        stop.set()
        self.assertTrue(rz.wait(5))

    def test_app_run_waits_for_them_on_the_pc(self):
        src = Path(__file__).resolve().parent.parent.joinpath("cartshelf", "app.py").read_text(encoding="utf-8")
        end = src[src.index("    def run(self):"):src.index("    PC_IDLE_FPS")]
        self.assertLess(end.index("report_zip.wait("), end.index("pygame.quit()"))
        self.assertIn('report_zip.start(both, "scan-report")', src)


class Hooks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)

    def test_after_a_scan(self):
        from types import SimpleNamespace
        from cartshelf.app import App
        order = []
        for playing, want in ((None, 1), (object(), 0)):
            me = SimpleNamespace(build="pc", cfg=SimpleNamespace(dry_run=False, data_dir=self.data), playing=playing)
            with mock.patch("cartshelf.pc.scan_report.write", side_effect=lambda *a: order.append("report")), \
                    mock.patch.object(rz, "write", side_effect=lambda *a: order.append("zip")) as w:
                App._scan_report(me, {}, 1)
                for t in threading.enumerate():
                    if t.name == "scan-report":
                        t.join(5)
            self.assertEqual(w.call_count, want, playing)
        self.assertEqual(order, ["report", "zip", "report"])                                 # (the zip after the report: it holds the new one)

    def test_at_start_on_the_pc(self):
        src = Path(__file__).resolve().parent.parent.joinpath("main.py").read_text(encoding="utf-8")
        pc = src[src.index('== "pc":'):src.index("else:\n        _fault_log(")]
        self.assertIn("report_zip.refresh(cfg.data_dir)", pc)
        self.assertLess(pc.index("report_zip.refresh"), pc.index("crash_log.run"))

    def test_after_a_crash(self):
        self.addCleanup(faulthandler.disable)
        self.addCleanup(lambda: crash_log._file[0] and (crash_log._file[0].close(), crash_log._file.__setitem__(0, None)))
        self.addCleanup(setattr, threading, "excepthook", threading.excepthook)
        (self.data / "cartshelf.log").write_text("INFO start\n", encoding="utf-8")

        def boom():
            raise ValueError("a wrong thing")
        with mock.patch.object(sys, "frozen", True, create=True), mock.patch.object(rz, "program_dir", return_value=None), \
                mock.patch.object(crash_log, "box") as box, self.assertRaises(SystemExit), self.assertLogs("cartshelf.pc.crash_log", "ERROR"):
            crash_log.run(self.data, boom)
        self.assertEqual(box.call_args[0], (self.data, self.data / rz.NAME))
        with zipfile.ZipFile(self.data / rz.NAME) as z:
            self.assertIn("ValueError: a wrong thing", z.read("crash.log").decode("utf-8"))


if __name__ == "__main__":
    unittest.main()
