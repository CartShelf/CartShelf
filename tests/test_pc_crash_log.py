"""PC: an uncaught error is written to crash.log and goes on as before."""
import faulthandler
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from cartshelf import __version__  # noqa: E402
from cartshelf.pc import crash_log  # noqa: E402


class CrashLog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.addCleanup(setattr, threading, "excepthook", threading.excepthook)
        self.addCleanup(self.no_faults)
        for p in (mock.patch.object(crash_log, "box", side_effect=AssertionError("a box")),):      # never a real one
            self.box = p.start()
            self.addCleanup(p.stop)
        p = mock.patch("cartshelf.pc.report_zip.write", return_value=self.data / "CartShelf-report.zip")   # (tests/test_pc_report_zip.py: its own)
        self.report = p.start()
        self.addCleanup(p.stop)

    @staticmethod
    def no_faults():
        faulthandler.disable()
        if crash_log._file[0] is not None:
            crash_log._file[0].close()
            crash_log._file[0] = None

    def text(self):
        return (self.data / crash_log.NAME).read_text(encoding="utf-8")

    def boom(self):
        raise ValueError("a wrong thing")

    def test_written_and_raised_again(self):
        with self.assertRaises(ValueError), self.assertLogs("cartshelf.pc.crash_log", "ERROR"):
            crash_log.run(self.data, self.boom)
        for words in (f"CartShelf {__version__},", "ValueError: a wrong thing", "in boom", "source"):
            self.assertIn(words, self.text())

    def test_nothing_wrong_nothing_written(self):
        crash_log.run(self.data, lambda: None)
        with self.assertRaises(SystemExit):
            crash_log.run(self.data, lambda: sys.exit(3))
        self.assertFalse((self.data / crash_log.NAME).exists())

    def test_the_newest_ten_stay(self):
        with self.assertLogs("cartshelf.pc.crash_log", "ERROR"):
            for n in range(13):
                crash_log.write(self.data, ValueError, ValueError(f"number {n}."), None)
        self.assertEqual(self.text().count(crash_log.RULE), 10)
        self.assertNotIn("number 2.", self.text())
        self.assertTrue(self.text().rstrip().endswith("number 12."))

    def test_a_folder_that_can_t_be_written_hides_no_error(self):
        with self.assertRaises(ValueError), self.assertLogs("cartshelf.pc.crash_log", "ERROR"), \
                mock.patch.object(Path, "write_text", side_effect=OSError):
            crash_log.run(self.data, self.boom)

    def test_a_thread_s_error(self):
        crash_log.threads(self.data)
        with self.assertLogs("cartshelf.pc.crash_log", "ERROR"):
            t = threading.Thread(target=self.boom, name="some-thread")
            with mock.patch.object(sys, "stderr", None):              # (the windowed program)
                t.start()
                t.join()
        self.assertIn(", thread some-thread", self.text())

    def test_the_built_program_says_it_once_and_ends(self):
        self.box.side_effect = None
        with mock.patch.object(sys, "frozen", True, create=True), self.assertRaises(SystemExit) as got, self.assertLogs("cartshelf.pc.crash_log", "ERROR"):
            crash_log.run(self.data, self.boom)
        self.assertEqual(got.exception.code, 1)
        self.box.assert_called_once_with(self.data, self.data / "CartShelf-report.zip")
        self.report.assert_called_once_with(self.data, force=True)
        self.assertIn("a wrong thing", self.text())

    def test_the_source_shows_no_box(self):
        with self.assertRaises(ValueError), self.assertLogs("cartshelf.pc.crash_log", "ERROR"):
            crash_log.run(self.data, self.boom)
        self.box.assert_not_called()

    def test_the_last_run_s_fault_file_is_kept(self):
        f, last = self.data / crash_log.FAULTS, self.data / crash_log.LAST
        crash_log.faults(self.data)                                   # (empty: nothing to keep)
        self.no_faults()
        self.assertFalse(last.exists())
        f.write_text("the crash")
        with self.assertLogs("cartshelf.pc.crash_log", "WARNING"):
            crash_log.faults(self.data)
        self.assertEqual((last.read_text(), f.stat().st_size), ("the crash", 0))

    def test_a_second_one_leaves_the_first_s(self):
        with open(self.data / crash_log.FAULTS, "a") as first:
            first.write("x")
            first.flush()
            with self.assertNoLogs("cartshelf.pc.crash_log", "ERROR") if hasattr(self, "assertNoLogs") else mock.patch.object(crash_log.log, "warning"):
                crash_log.faults(self.data)
            first.write("y")
        self.no_faults()
        if sys.platform == "win32":
            self.assertEqual((self.data / crash_log.FAULTS).read_text(), "xy")

    def test_a_folder_that_isn_t_there(self):
        with self.assertLogs("cartshelf.pc.crash_log", "WARNING"):
            crash_log.faults(self.data / "no" / "such")

    def test_closed_at_a_normal_end_only(self):
        for go, said in ((lambda: None, True), (lambda: sys.exit(0), True), (self.boom, False)):
            with self.assertLogs("cartshelf.pc.crash_log", "INFO") as got:
                crash_log.log.info("so that there is one")
                try:
                    crash_log.run(self.data, go)
                except (SystemExit, ValueError):
                    pass
            self.no_faults()
            self.assertEqual(any(r.getMessage() == "closed" for r in got.records), said)

    def cleaned(self, error) -> str:
        with self.assertLogs("cartshelf.pc.crash_log", "ERROR") as got:
            try:
                raise error
            except type(error) as exc:
                crash_log.write(self.data, type(exc), exc, exc.__traceback__)
        self.assertEqual(got.records[0].getMessage().split("\n", 1)[1].strip(), self.text().split(crash_log.RULE + "\n")[-1].split("\n", 1)[1].strip())
        return self.text()

    def test_no_log_in_gets_into_it(self):
        (self.data / "accounts.json").write_text(json.dumps({"ss_user": "plumuser", "ss_password": "horse staple&1", "tgdb_key": "k9k9", "n": 3}))
        url = "/api2/jeuInfos.php?devid=dev7&devpassword=devsecret&ssid=plumuser&sspassword=horse staple&1&output=json"
        bad = ("plumuser", "horse", "staple", "k9k9", "devsecret", "dev7", "hunter2", "tok123")
        for words in (url, f"https://x.test{url}", "password: hunter2", "'api_key': 'tok123'", "Authorization=Bearer tok123", "plumuser said k9k9",
                      "sspassword=horse+staple%261", "a\n  ssid = plumuser\nb"):
            got = self.cleaned(RuntimeError(words))
            self.assertIn("RuntimeError", got)
            for b in bad:
                self.assertNotIn(b, got.split("RuntimeError", 1)[1], words)

    def test_the_real_error_of_a_bad_address(self):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", 1)
        try:
            conn.putrequest("GET", "/api2/x.php?devpassword=dev secret&sspassword=my pass")
            self.fail("a control character was let through")
        except http.client.InvalidURL as exc:
            error = exc
        got = self.cleaned(error)
        self.assertIn("InvalidURL", got)
        for b in ("dev secret", "my pass", "secret&"):              # (above it stands this test's own source line)
            self.assertNotIn(b, got.split("InvalidURL: ", 1)[1])

    def test_a_saved_one_in_json_s_form(self):
        (self.data / "accounts.json").write_text(json.dumps({"ss_password": "h\u00fcnter&2\u20ac"}))
        for words in ("h\u00fcnter&2\u20ac", json.dumps({"x": "h\u00fcnter&2\u20ac"})):
            self.assertNotIn("nter&2", self.cleaned(RuntimeError(words)).split("RuntimeError: ", 1)[1])

    def test_an_address_s_user_is_cut(self):
        got = self.cleaned(RuntimeError("no answer from https://joe:hunter2@example.com/a"))
        self.assertIn("https://***@example.com/a", got.split("RuntimeError: ", 1)[1])

    def test_an_address_s_query_is_cut(self):
        got = self.cleaned(RuntimeError("no answer from https://x.test/find?name=Some Private Words&n=2"))
        self.assertIn("https://x.test/find?***", got)
        self.assertNotIn("Private", got.split("RuntimeError: ", 1)[1])

    def test_an_ordinary_error_is_still_told(self):
        for error, said in ((KeyError("snes"), "KeyError: 'snes'"), (IndexError("list index out of range"), "IndexError: list index out of range"),
                            (TypeError("f() missing 1 required positional argument: 'game'"), "missing 1 required positional argument: 'game'")):
            self.assertIn(said, self.cleaned(error))

    def test_the_error_it_came_from_is_cleaned_too(self):
        try:
            try:
                raise ValueError("token=tok123")
            except ValueError as exc:
                raise KeyError("password=hunter2") from exc
        except KeyError as exc:
            with self.assertLogs("cartshelf.pc.crash_log", "ERROR"):
                crash_log.write(self.data, KeyError, exc, exc.__traceback__)
        words = [x for x in self.text().split("\n") if not x.startswith(" ")]          # (the source lines of this test have them)
        self.assertFalse([x for x in words if "tok123" in x or "hunter2" in x])

    def test_the_home_folder_is_not_named(self):
        home = str(Path.home())
        got = self.cleaned(FileNotFoundError(2, "No such file", home + "\\games\\a.gba"))
        self.assertNotIn(Path.home().name.lower(), got.split("FileNotFoundError", 1)[1].lower())

    def test_http_get_says_only_the_kind(self):
        from cartshelf import scraper
        import http.client
        with mock.patch("cartshelf.net_open.urlopen", side_effect=http.client.InvalidURL("/x?sspassword=hunter2")):
            with self.assertRaises(scraper.ScrapeError) as got:
                scraper.http_get("https://api.test/x?sspassword=hunter2")
        self.assertNotIn("hunter2", str(got.exception))
        self.assertIn("InvalidURL", str(got.exception))

    def test_a_hard_crash_is_in_it(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1])\n"
                "from cartshelf.pc import crash_log\n"
                "import faulthandler\n"
                "crash_log.run(sys.argv[2], lambda: faulthandler._sigsegv())\n")
        got = subprocess.run([sys.executable, "-c", code, str(ROOT), str(self.data)], capture_output=True, timeout=60)
        self.assertNotEqual(got.returncode, 0)
        text = (self.data / crash_log.FAULTS).read_text(encoding="utf-8")
        self.assertIn("in run", text)
        self.assertRegex(text, "Segmentation fault|access violation")

    def go(self, profile):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); sys.argv[1:] = ['--data', sys.argv[2], '--roms', sys.argv[2], '--windowed', '--dry-run']\n"
                "import main, cartshelf.app\n"
                "def bad(*a, **k): raise RuntimeError('at the start')\n"
                "cartshelf.app.App = bad\n"
                "import cartshelf.pc.running as running; running.second = lambda: False\n"   # (never the owner's own CartShelf: no window of theirs brought forward)
                "main.main()\n")
        env = {**os.environ, "CARTSHELF_PROFILE": profile, "PYTHONPATH": str(Path(pygame.__file__).parent.parent), "APPDATA": str(self.data / "appdata")}
        return subprocess.run([sys.executable, "-c", code, str(ROOT), str(self.data)], capture_output=True, text=True, env=env, timeout=60)

    def test_the_real_start(self):
        got = self.go("pc")
        self.assertNotEqual(got.returncode, 0)
        self.assertIn("RuntimeError: at the start", got.stderr)                 # as before
        self.assertIn("RuntimeError: at the start", self.text())
        self.assertIn("RuntimeError: at the start", (self.data / "cartshelf.log").read_text(encoding="utf-8"))

    def test_not_on_the_other_builds(self):
        got = self.go("desktop-dev")
        self.assertIn("RuntimeError: at the start", got.stderr)
        self.assertFalse((self.data / crash_log.NAME).exists())
        self.assertNotIn("cartshelf.pc", got.stderr)


if __name__ == "__main__":
    unittest.main()
