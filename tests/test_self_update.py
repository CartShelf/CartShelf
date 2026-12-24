"""CartShelf's own update over Wi-Fi, the Knulli check and the fail screens (owner, 2026-12-01; cartshelf/self_update.py,
knulli_check.py, fail_screen.py). A fake GitHub (an opener serving bytes); never the network, never a device."""
import hashlib
import io
import json
import logging
import os
import sys
import tempfile
import threading
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pygame  # noqa: E402

from cartshelf import __version__, art, fail_screen, knulli_check, self_update  # noqa: E402


def make_zip(version="9.9.9", extra=()):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("CartShelf.sh", "#!/bin/bash\n")
        z.writestr("cartshelf/port.json", "{}")
        info = zipfile.ZipInfo("cartshelf/app/main.py")
        info.external_attr = (0o100755) << 16
        z.writestr(info, "print('hi')\n")
        z.writestr("cartshelf/app/cartshelf/__init__.py", f'__version__ = "{version}"\n')
        z.writestr("cartshelf/app/device/knulli/custom.sh", "#!/bin/bash\n")
        for name, data in extra:
            z.writestr(name, data)
    return buf.getvalue()


class FakeGitHub:
    """urls -> bytes; records what was asked."""

    def __init__(self, files):
        self.files, self.asked = files, []

    def __call__(self, url):
        self.asked.append(url)
        if url not in self.files:
            raise OSError("404")
        return io.BytesIO(self.files[url])


def release(version, data, sha=None, tag=None):
    sha = sha or hashlib.sha256(data).hexdigest()
    meta = {"tag_name": tag or f"v{version}", "html_url": "https://github.com/x/releases/tag/v" + version,
            "assets": [{"name": "cartshelf.zip", "size": len(data), "browser_download_url": "https://dl/zip"},
                       {"name": "cartshelf.zip.sha256", "size": 80, "browser_download_url": "https://dl/sha"}]}
    return FakeGitHub({self_update.API: json.dumps(meta).encode(), "https://dl/zip": data,
                       "https://dl/sha": f"{sha}  cartshelf.zip\n".encode()})


class Tmp(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.data = Path(t.name) / "data"
        self.data.mkdir()


class Versions(unittest.TestCase):
    def test_versions(self):
        self.assertEqual(self_update.version_key("v0.9.10"), (0, 9, 10))
        self.assertTrue(self_update.newer("0.9.10", "0.9.9"))
        self.assertFalse(self_update.newer("0.9.3", "0.9.3"))
        self.assertFalse(self_update.newer("nightly", "0.9.3"))
        self.assertFalse(self_update.newer("0.9.4-beta", "0.9.3"))     # never a tag that isn't a plain version


class TestBuilds(Tmp):
    """A release candidate already has the release's number: the final one must still reach it (SP 4, 2026-12-16)"""
    def build(self, name):
        f = self.data / "test_build.txt"
        if name is not None:
            f.write_text(name + "\n", encoding="utf-8")
        p = mock.patch.object(self_update, "TEST_BUILD", f)
        p.start()
        self.addCleanup(p.stop)

    def checked(self, version):
        u = self_update.Updater(self.data, release(version, make_zip(version)))
        u._check()
        return u.state

    def test_a_test_build_is_offered_the_final_of_its_version(self):
        self.build("rc2")
        self.assertEqual(self.checked(__version__), "available")
        self.assertEqual(self.checked("9.9.9"), "available")
        self.assertEqual(self.checked("0.0.1"), "up-to-date")              # never an older one
        self.assertEqual(self_update.name(), f"{__version__} rc2")

    def test_a_release_is_not_offered_itself(self):
        self.build(None)
        self.assertEqual(self.checked(__version__), "up-to-date")
        self.assertEqual(self_update.name(), __version__)

    def test_a_marker_without_a_name_still_counts(self):
        self.build("")
        self.assertEqual(self.checked(__version__), "available")

    def test_what_was_released_is_final_even_when_the_marker_slipped_in(self):
        """else it would be offered to itself at every check"""
        data = make_zip("9.9.9", extra=[("cartshelf/app/cartshelf/test_build.txt", "rc2\n")])
        gh = release("9.9.9", data)
        new = self_update.stage(self_update.download(self_update.latest_release(gh), self.data, opener=gh), self.data, "9.9.9")
        self.assertFalse((new / "cartshelf" / "test_build.txt").exists())
        self.assertTrue((new / "cartshelf" / "__init__.py").exists())

    def test_the_source_has_no_marker(self):
        self.assertFalse(self_update.TEST_BUILD.exists())


class Download(Tmp):
    def test_checked_download_and_stage(self):
        data = make_zip("9.9.9")
        gh = release("9.9.9", data)
        info = self_update.latest_release(gh)
        self.assertEqual((info["version"], info["size"]), ("9.9.9", len(data)))
        seen = []
        z = self_update.download(info, self.data, seen.append, gh)
        self.assertEqual(z.read_bytes(), data)
        self.assertEqual(seen[-1], 1.0)
        new = self_update.stage(z, self.data, "9.9.9")
        self.assertEqual(new, self.data / "app.new")
        self.assertTrue((new / "main.py").is_file())
        self.assertTrue((new / "device" / "knulli" / "custom.sh").is_file())
        self.assertFalse((new / "CartShelf.sh").exists())               # only cartshelf/app/ of the zip
        self.assertEqual(self_update.staged(self.data), "9.9.9")
        self.assertFalse((self.data / "app.new.tmp").exists())
        if os.name != "nt":
            self.assertTrue(os.access(new / "main.py", os.X_OK))

    def test_a_wrong_file_changes_nothing(self):
        data = make_zip("9.9.9")
        gh = release("9.9.9", data, sha="0" * 64)
        with self.assertRaises(ValueError):
            self_update.download(self_update.latest_release(gh), self.data, opener=gh)
        self.assertEqual(sorted(p.name for p in (self.data / "update").iterdir()), [])   # no .part, no zip

    def test_no_space_no_download(self):
        data = make_zip()
        gh = release("9.9.9", data)
        info = self_update.latest_release(gh)
        gh.asked.clear()
        with mock.patch("shutil.disk_usage", return_value=SimpleNamespace(free=1000, total=10**9, used=0)):
            with self.assertRaises(OSError):
                self_update.download(info, self.data, opener=gh)
        self.assertEqual(gh.asked, [])

    def test_names_outside_the_folder_are_refused(self):
        for bad in ("cartshelf/app/../../evil.py", "cartshelf/app/x/../../../evil.py", "cartshelf/app/C:/evil.py",
                    "cartshelf/app/a\\..\\..\\evil.py"):
            with self.subTest(bad=bad):
                z = self.data / "bad.zip"
                z.write_bytes(make_zip("9.9.9", extra=[(bad, "x")]))
                with self.assertRaises(ValueError):
                    self_update.stage(z, self.data, "9.9.9")
                self.assertFalse((self.data / "app.new").exists())
                self.assertFalse((self.data / "app.new.tmp").exists())
                self.assertFalse((self.data.parent / "evil.py").exists())

    def test_the_zip_must_be_that_version(self):
        z = self.data / "z.zip"
        z.write_bytes(make_zip("1.0.0"))
        with self.assertRaises(ValueError):
            self_update.stage(z, self.data, "9.9.9")
        self.assertIsNone(self_update.staged(self.data))

    def test_a_release_without_the_handheld_zip(self):
        gh = FakeGitHub({self_update.API: json.dumps({"tag_name": "v9.9.9", "assets": []}).encode()})
        with self.assertRaises(ValueError):
            self_update.latest_release(gh)


class Row(Tmp):
    def wait(self, u):
        for _ in range(500):
            if not u.busy:
                return
            time.sleep(0.01)
        self.fail("still busy")

    def test_check_download_restart(self):
        data = make_zip("9.9.9")
        u = self_update.Updater(self.data, opener=release("9.9.9", data))
        self.assertEqual(u.words()[0], "Check for update")
        app = SimpleNamespace(state=SimpleNamespace(save=lambda: None), exit_code=0, running=True, reboot=mock.Mock())
        u.press(app)
        self.wait(u)
        self.assertEqual(u.words()[0], "Download update 9.9.9?")             # the shared words (owner, 2026-12-15)
        u.press(app)
        self.wait(u)
        self.assertEqual(u.words()[0], "Restart to use 9.9.9")
        with mock.patch.dict(os.environ, {"CARTSHELF_SWAP": "1"}):
            u.press(app)
        self.assertEqual((app.exit_code, app.running), (self_update.RESTART, False))
        app2 = SimpleNamespace(state=SimpleNamespace(save=lambda: None), exit_code=0, running=True, reboot=mock.Mock())
        with mock.patch.dict(os.environ, {"CARTSHELF_SWAP": ""}):
            self_update.restart(app2)
        app2.reboot.assert_called_once()                                    # an older start script: the handheld restarts
        self.assertEqual(self_update.Updater(self.data).words()[0], "Restart to use 9.9.9")   # still there after a restart

    def test_up_to_date_and_offline(self):
        u = self_update.Updater(self.data, opener=release(__version__, make_zip(__version__)))
        u.press(None)
        self.wait(u)
        self.assertEqual(u.words()[0], f"{__version__} is the latest")
        u = self_update.Updater(self.data, opener=FakeGitHub({}))
        u.press(None)
        self.wait(u)
        self.assertEqual(u.words()[0], "Can't check now")

    def test_no_url_is_logged(self):
        data = make_zip("9.9.9")
        u = self_update.Updater(self.data, opener=release("9.9.9", data))
        with self.assertLogs("cartshelf.self_update", logging.DEBUG) as logs:
            logging.getLogger("cartshelf.self_update").info("start")
            u.press(None)
            self.wait(u)
            u.press(None)
            self.wait(u)
        self.assertEqual(u.state, "ready")
        self.assertFalse([m for m in logs.output if "http" in m or "dl/" in m])


class AfterAStart(Tmp):
    def test_ok_mark_ends_the_trial(self):
        d = self.data / "update"
        d.mkdir()
        (d / "trial").write_text("9.9.9 from 0.9.3\n")
        (d / "cartshelf-9.9.9.zip").write_bytes(b"x")
        (d / ".start").write_text("boot-1-4242\n")                      # the start script's token for this start
        self_update.mark_ok(self.data, "9.9.9")
        self.assertEqual((d / "ok-9.9.9").read_text(), "boot-1-4242\n")   # copied: started_ok compares contents, never times
        self.assertFalse((d / "trial").exists() or (d / "cartshelf-9.9.9.zip").exists())

    def test_fell_back_says_so_once_and_sets_it_aside(self):
        d = self.data / "update"
        d.mkdir()
        (d / "fell-back").write_text("9.9.9 didn't start (exit 1); 0.9.3 running\n")
        note = self_update.notes(self.data)
        self.assertIn("9.9.9 couldn't start after the update", note)
        self.assertIsNone(self_update.notes(self.data))                     # once
        self.assertEqual(self_update.failed_versions(self.data), {"9.9.9"})
        u = self_update.Updater(self.data, opener=release("9.9.9", make_zip("9.9.9")))
        u.press(None)
        for _ in range(500):
            if not u.busy:
                break
            time.sleep(0.01)
        self.assertEqual(u.words()[0], "9.9.9 didn't start")             # never offered again; a newer one would be

    def test_after_start_only_on_the_handheld(self):
        pygame.init()                                                       # as in the app: fonts ready
        art._fonts.clear()
        app = SimpleNamespace(cfg=SimpleNamespace(data_dir=self.data, roms_dir=self.data / "roms", dry_run=False, profile="rg34xx-sp"),
                              notify=mock.Mock())
        with mock.patch("cartshelf.config.on_device", return_value=False):
            self_update.after_start(app)
        self.assertFalse((self.data / "update").exists())
        (self.data / "update").mkdir()
        (self.data / "update" / "fell-back").write_text("9.9.9 didn't start\n")
        with mock.patch("cartshelf.config.on_device", return_value=True), \
                mock.patch.object(fail_screen, "fb_geometry", return_value=(72, 48, 96)), \
                mock.patch.object(self_update, "refresh_scripts") as refresh:
            self_update.after_start(app)
            app._scripts_thread.join(10)
        self.assertTrue((self.data / "update" / f"ok-{__version__}").is_file())
        app.notify.assert_called_once()
        refresh.assert_called_once()
        self.assertFalse((self.data / "fail-update.bgrx").exists())        # not on the main thread (SP 4 2026-12-19)
        app._fail_job.wait()                                               # App._render_live: a step a frame
        self.assertEqual((self.data / "fail-update.bgrx").stat().st_size, 72 * 96 * 4)

    def test_the_fall_back_reaches_the_log_file(self):
        # SP T3 (2026-12-02): set-aside.json was written but the operator found no "fell back" line; a file handler like
        # main.py's gets both the warning and the after-start line, before the slower script refresh
        log_file = self.data / "cartshelf.log"
        handler = logging.FileHandler(log_file, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
        root = logging.getLogger()
        root.addHandler(handler)
        old_level = root.level
        root.setLevel(logging.INFO)
        self.addCleanup(lambda: (root.removeHandler(handler), handler.close(), root.setLevel(old_level)))
        (self.data / "update").mkdir()
        (self.data / "update" / "fell-back").write_text("9.9.9 didn't start (exit 1)\n")
        app = SimpleNamespace(cfg=SimpleNamespace(data_dir=self.data, roms_dir=self.data / "roms", dry_run=False, profile="rg34xx-sp"),
                              notify=mock.Mock())
        with mock.patch("cartshelf.config.on_device", return_value=True), \
                mock.patch.object(fail_screen, "fb_geometry", return_value=None), \
                mock.patch.object(self_update, "refresh_scripts", side_effect=RuntimeError("boom")):
            self_update.after_start(app)
            app._scripts_thread.join(10)
        text = log_file.read_text(encoding="utf-8")
        self.assertIn("WARNING cartshelf.self_update: update: fell back after 9.9.9 didn't start", text)
        self.assertIn(f"update: CartShelf {__version__} started fine after a fall-back (note shown)", text)
        self.assertIn("start scripts not refreshed: boom", text)              # a refresh failure never hides the note
        app.notify.assert_called_once()


class Knulli(Tmp):
    """The Knulli row runs Knulli's own scripts (fakes here: small Python programs printing what Knulli's print)."""

    def script(self, text):
        return [sys.executable, "-c", text]

    def wait(self, c):
        for _ in range(1000):
            if not c.busy:
                return
            time.sleep(0.01)
        self.fail("still busy")

    def checker(self, check, upgrade="", gate=lambda app: None):
        return knulli_check.Checker("scarab 2026/05/11 00:09", check=self.script(check), upgrade=self.script(upgrade),
                                    flag=self.data / "restart.please", gate=gate, pause=self.data / "bs" / "update.pause")

    def test_no_sleep_while_it_updates_and_only_then(self):
        pause, seen = self.data / "bs" / "update.pause", self.data / "seen"
        for code, end in ((0, "Rebooting system..."), (1, "ERROR: Failed to apply patch")):
            with self.subTest(code=code):
                seen.unlink(missing_ok=True)
                upgrade = (f"import os\nopen({str(seen)!r}, 'w').write(str(os.path.exists({str(pause)!r})))\n"
                           f"print({end!r})\nraise SystemExit({code})\n")
                c = self.checker("print('2026/12/15')", upgrade)
                c.press()
                self.wait(c)
                self.assertFalse(pause.exists())                            # no pause before it starts
                c.press(None)
                c.press(None)
                self.wait(c)
                self.assertEqual(seen.read_text(), "True")                  # held while knulli-upgrade ran
                self.assertFalse(pause.exists())                            # and gone when it ended or failed

    def test_check_answers(self):
        for code, words in (("print('No updates available: up to date'); raise SystemExit(2)", "LATEST"),
                            ("print('2026/12/15'); raise SystemExit(0)", "Download update 2026/12/15?"),
                            ("print('ERROR: Failed to download updates list'); raise SystemExit(2)", "Can't check now"),
                            ("raise SystemExit(5)", "Can't check now")):
            with self.subTest(words=words):
                c = self.checker(code)
                self.assertEqual(c.words()[0], "Check for update")
                c.press()
                self.wait(c)
                self.assertEqual(c.words()[0], f"{c.current} is the latest" if words == "LATEST" else words)

    def test_gates_then_its_progress_and_restart(self):
        why = ["Connect the charger"]
        upgrade = ("import sys\n"
                   "for line in ('Knulli Upgrade Tool', 'Downloading patch from https://example.invalid/x', 'Patching: 40.0%',\n"
                   "             'Patching: 100.0%', 'Updating firmware signature file...', 'Update completed successfully!',\n"
                   "             'Rebooting system...'):\n"
                   "    print(line, flush=True)\n")
        c = self.checker("print('2026/12/15')", upgrade, gate=lambda app: why[0])
        c.press()
        self.wait(c)
        c.press(None)
        self.assertEqual(c.words()[0], "Connect the charger")              # not yet: the row says why
        why[0] = None
        self.assertFalse((self.data / "restart.please").exists())
        pages = []                                                          # A on "Download update X?" is the yes (owner, 2026-12-15)
        c.press(SimpleNamespace(open_submenu=pages.append))
        self.assertEqual(pages[0].title, "Updating Knulli")                 # the progress on one page
        self.wait(c)
        self.assertEqual(c.words()[0], "Restarting...")
        self.assertTrue((self.data / "restart.please").exists())            # the boot script won't start EmulationStation
        self.assertFalse(knulli_check.upgrading())

    def test_a_failed_update(self):
        upgrade = "print('Applying rootfs update...'); print('ERROR: Rootfs checksum verification failed'); raise SystemExit(1)"
        c = self.checker("print('2026/12/15')", upgrade)
        c.press()
        self.wait(c)
        c.press(None)
        with self.assertLogs("cartshelf.knulli_check", logging.INFO) as logs:
            c.press(None)
            self.wait(c)
        self.assertEqual(c.words()[0], "Update failed")
        self.assertIn("Rootfs checksum verification failed", c.words()[1])
        self.assertFalse((self.data / "restart.please").exists())          # taken back: a later exit is a normal one
        self.assertFalse([m for m in logs.output if "http" in m])

    def test_no_game_while_it_updates(self):
        from cartshelf import app as app_mod
        fake = SimpleNamespace(notify=mock.Mock(), cpu_boost=mock.Mock(), job=None)   # launch() drops the CPU floor first (cpu_boost.py)
        knulli_check._running.set()
        try:
            with mock.patch("cartshelf.gone.at_start", return_value=False):     # (its file is there)
                app_mod.App.launch(fake, SimpleNamespace(demo=False))
        finally:
            knulli_check._running.clear()
        fake.notify.assert_called_once()

    def test_the_gates(self):
        power = self.data / "power"
        for name, kind, extra in (("usb", "USB", {"online": "0"}), ("bat", "Battery", {"capacity": "80", "status": "Discharging"})):
            (power / name).mkdir(parents=True)
            (power / name / "type").write_text(kind)
            for k, v in extra.items():
                (power / name / k).write_text(v)
        app = SimpleNamespace(device=SimpleNamespace(ip_address=lambda: "192.168.1.50"))
        g = lambda: knulli_check.gates(app, power=power, userdata=self.data, boot=self.data, flags=(self.data / "busy",))
        self.assertEqual(g(), "Connect the charger")
        (power / "usb" / "online").write_text("1")
        (power / "bat" / "capacity").write_text("30")
        self.assertEqual(g(), "Charge to 50% first")
        (power / "bat" / "capacity").write_text("80")
        with mock.patch("shutil.disk_usage", return_value=SimpleNamespace(free=10 * 2**30, total=0, used=0)):
            self.assertIsNone(g())
            (self.data / "busy").write_text("")
            self.assertEqual(g(), "Wait: the handheld is busy")
            (self.data / "busy").unlink()
            app.device.ip_address = lambda: "not connected"
            self.assertEqual(g(), "Turn Wi-Fi on")
        app.device.ip_address = lambda: "192.168.1.50"
        with mock.patch("shutil.disk_usage", return_value=SimpleNamespace(free=2**30, total=0, used=0)):
            self.assertEqual(g(), "Free 3 GB on the games card")


class FailScreens(Tmp):
    def test_raw_is_bgrx_on_every_page(self):
        pygame.init()
        art._fonts.clear()                                                  # fonts of an earlier pygame.init are dead
        s = pygame.Surface((4, 2))
        s.fill((10, 20, 30))
        raw = fail_screen.raw(s, 2)
        self.assertEqual(len(raw), 4 * 2 * 4 * 2)
        self.assertEqual(raw[:4], bytes((30, 20, 10, 255)))

    def test_prepare_writes_once(self):
        pygame.init()
        art._fonts.clear()                                                  # fonts of an earlier pygame.init are dead
        roms = self.data.parent / "roms"
        (roms / "ports" / "cartshelf").mkdir(parents=True)
        first = fail_screen.prepare(self.data, roms, geometry=(720, 480, 960))
        self.assertEqual(len(first), 6)                                     # 4 screens (2 recovery screens, 2026-12-15) + 2 READMEs
        for kind in ("update", "knulli", "recover", "badstart"):
            self.assertEqual((self.data / f"fail-{kind}.bgrx").stat().st_size, 2_764_800)
        text = (roms / "ports" / "cartshelf" / fail_screen.README).read_bytes()
        self.assertIn(b"\r\n", text)
        self.assertNotIn(b"\r\r", text)
        self.assertIn(b"roms/ports/autoinstall", text)
        self.assertEqual(fail_screen.prepare(self.data, roms, geometry=(720, 480, 960)), [])     # unchanged: nothing written
        self.assertFalse(list(self.data.glob("*.tmp")))

    def test_drawn_only_when_something_they_are_made_from_changed(self):
        # owner 2026-12-03 (SP perf.log): drawing, reading back and hashing both screens took one 0.55-0.9 s frame of every start
        pygame.init()
        art._fonts.clear()
        src = self.data.parent / "main.py"
        src.write_text("x")
        geo = (72, 48, 96)
        with mock.patch.object(fail_screen, "SOURCES", (src,)):
            self.assertEqual(len(fail_screen.prepare(self.data, geometry=geo)), 5)
            self.assertTrue((self.data / fail_screen.STAMP).is_file())
            with mock.patch.object(fail_screen, "draw", side_effect=AssertionError("drawn again")):
                self.assertEqual(fail_screen.prepare(self.data, geometry=geo), [])            # the next start: one small read
            redrawn = mock.Mock(wraps=fail_screen.draw)
            with mock.patch.object(fail_screen, "draw", redrawn):
                fail_screen.prepare(self.data, geometry=(72, 48, 48))                           # another screen
                self.assertEqual(redrawn.call_count, 2)
                fail_screen.prepare(self.data, geometry=(72, 48, 48))
                self.assertEqual(redrawn.call_count, 2)
                os.utime(src, ns=(1, 1))                                                        # an install re-dates a file:
                fail_screen.prepare(self.data, geometry=(72, 48, 48))                           # not drawn again (SP 4 12-19)
                self.assertEqual(redrawn.call_count, 2)
                src.write_text("y")                                                             # what it holds changed
                fail_screen.prepare(self.data, geometry=(72, 48, 48))
                self.assertEqual(redrawn.call_count, 4)
                with mock.patch.object(fail_screen, "FOOT", "other words"):                     # new words
                    fail_screen.prepare(self.data, geometry=(72, 48, 48))
                self.assertEqual(redrawn.call_count, 6)
                fail_screen.prepare(self.data, geometry=(72, 48, 48))                           # (the words back)
                self.assertEqual(redrawn.call_count, 8)
                (self.data / "fail-knulli.bgrx").unlink()                                       # a screen gone
                self.assertEqual(fail_screen.prepare(self.data, geometry=(72, 48, 48)), ["fail-knulli.bgrx"])
                self.assertEqual(redrawn.call_count, 10)
                with mock.patch.object(fail_screen, "_write", return_value=False):              # nothing could be written
                    (self.data / "fail-knulli.bgrx").unlink()
                    fail_screen.prepare(self.data, geometry=(72, 48, 48))
                fail_screen.prepare(self.data, geometry=(72, 48, 48))                           # tried again, not stamped as done
                self.assertEqual(redrawn.call_count, 14)
                self.assertTrue((self.data / "fail-knulli.bgrx").is_file())

    def test_an_install_that_re_dates_main_py_draws_nothing(self):
        # owner 2026-12-19, SP 4 perf.log: a 1348 ms frame after an install (install_to_sp re-dates main.py; main.py's time was in
        # the stamp, so all four 2.7 MB screens were drawn, read back, hashed and written on the main thread)
        pygame.init()
        art._fonts.clear()
        geo = (72, 48, 96)
        main_py = Path(fail_screen.__file__).resolve().parent.parent / "main.py"
        self.assertNotIn(main_py, [Path(f).resolve() for f in fail_screen.SOURCES])
        src = self.data.parent / "logo.py"
        src.write_text("x")
        with mock.patch.object(fail_screen, "SOURCES", (src,)):
            fail_screen.prepare(self.data, geometry=geo)
            os.utime(src, ns=(1, 1))                                        # re-dated, same bytes
            self.assertIsNone(fail_screen._plan(self.data, geometry=geo))
            src.write_text("y")                                             # new bytes: drawn again
            self.assertIsNotNone(fail_screen._plan(self.data, geometry=geo))

    def test_the_app_draws_one_screen_a_frame_and_writes_on_a_thread(self):
        pygame.init()
        art._fonts.clear()
        geo = (72, 48, 96)
        main = threading.current_thread()
        drawn_on, written_on = [], []
        real_draw, real_recover, real_write = fail_screen.draw, fail_screen.draw_recover, fail_screen._write

        gate = threading.Event()

        def spy(real, where, wait=False):
            def call(*a, **k):
                if wait:
                    gate.wait(10)
                where.append(threading.current_thread())
                return real(*a, **k)
            return call
        with mock.patch.object(fail_screen, "draw", spy(real_draw, drawn_on)), \
                mock.patch.object(fail_screen, "draw_recover", spy(real_recover, drawn_on)), \
                mock.patch.object(fail_screen, "_write", spy(real_write, written_on, wait=True)):
            with mock.patch.object(fail_screen, "_plan", wraps=fail_screen._plan) as plan:
                job = fail_screen.start(self.data, geometry=geo)
                self.assertIsNotNone(job)
                job.planner.join(10)
            self.assertIsNot(job.planner, main)
            self.assertEqual(plan.call_count, 1)                            # the stamp: on its own thread (SP 4 2026-12-19)
            self.assertEqual(written_on, [])                                # nothing touches the disk yet
            steps = [job.step() for _ in range(4)]
            self.assertEqual(steps, [False, False, False, True])          # one screen a frame, the 4th hands it over
            self.assertEqual(len(drawn_on), 4)
            self.assertTrue(all(t is main for t in drawn_on))              # pygame stays on the main thread
            self.assertIsNone(fail_screen.start(self.data, geometry=geo))  # while it writes: no second writer
            gate.set()
            job.thread.join(10)
        self.assertFalse(job.thread.is_alive())
        self.assertEqual(len(written_on), 5)                               # 4 screens + the README
        self.assertTrue(all(t is not main for t in written_on))
        for kind in ("update", "knulli", "recover", "badstart"):
            p = self.data / f"fail-{kind}.bgrx"
            self.assertEqual(p.stat().st_size, 72 * 96 * 4)
        s = fail_screen.draw("knulli", (72, 48))
        self.assertEqual((self.data / "fail-knulli.bgrx").read_bytes(), fail_screen.raw(s, 2))   # same bytes as the old way
        self.assertTrue((self.data / fail_screen.STAMP).is_file())
        self.assertFalse(fail_screen.busy())
        with mock.patch.object(fail_screen, "draw", side_effect=AssertionError("drawn again")):
            job = fail_screen.start(self.data, geometry=geo)                # done: the next start only looks (on a thread)
            job.planner.join(10)
            self.assertIsNone(job.plan)
            self.assertTrue(job.step())
            self.assertTrue(job.step())                                     # (again: still nothing, no error)
        self.assertFalse(fail_screen.busy())
        self.assertEqual(fail_screen.prepare(self.data, geometry=geo), [])

    def test_a_job_that_fails_lets_the_app_go_on(self):
        pygame.init()
        art._fonts.clear()
        job = fail_screen.start(self.data, geometry=(72, 48, 96))
        job.planner.join(10)
        with mock.patch.object(fail_screen, "draw", side_effect=RuntimeError("no font")):
            self.assertTrue(job.step())                                     # dropped, no exception
        self.assertFalse(fail_screen.busy())
        self.assertFalse((self.data / fail_screen.STAMP).exists())        # tried again next start
        with mock.patch.object(fail_screen, "_plan", side_effect=OSError("SD card gone")):
            job = fail_screen.start(self.data, geometry=(72, 48, 96))      # the look itself fails: logged, let go
            job.planner.join(10)
            self.assertTrue(job.step())
        self.assertFalse(fail_screen.busy())
        job = fail_screen.start(self.data, geometry=(72, 48, 96))
        job.wait()
        self.assertTrue((self.data / fail_screen.STAMP).is_file())

    def test_default_font_without_pkg_resources(self):
        # SP 4 2026-12-19: Font(None) goes through pygame.pkgdata -> pkg_resources (+ typing): 290-480 ms frames making labels
        import pygame.pkgdata
        pygame.font.init()
        art._fonts.clear()
        with mock.patch.object(art, "_FONT_FILE", Path("/none/font.ttf")), \
                mock.patch.object(pygame.pkgdata, "getResource", side_effect=AssertionError("pkgdata asked")) as res:
            art.font(20, True)
            art.font(33)
        res.assert_not_called()
        art._fonts.clear()
        pygame.font.init()
        for size in (6, 11, 17, 20, 33, 47):                                    # the same text as Font(None) at every size
            a, b = art.default_font(size), pygame.font.Font(None, size)
            self.assertEqual(a.get_linesize(), b.get_linesize())
            sa, sb = a.render("CartShelf Wg|y", True, (255, 255, 255)), b.render("CartShelf Wg|y", True, (255, 255, 255))
            self.assertEqual(sa.get_size(), sb.get_size())
            self.assertEqual(pygame.image.tobytes(sa, "RGBA"), pygame.image.tobytes(sb, "RGBA"))

    def test_start_up_work_comes_in_small_steps(self):
        # SP 4 2026-12-19: after_start's imports and file reads in one frame were 200-230 ms; the App runs one chore a frame
        app = SimpleNamespace(cfg=SimpleNamespace(data_dir=self.data, roms_dir=self.data / "roms", dry_run=False, profile="rg34xx-sp"),
                              notify=mock.Mock(), _after=None, whats_new=None)
        done, where = [], []
        with mock.patch("cartshelf.config.on_device", return_value=True), \
                mock.patch("cartshelf.menus.knulli_build", return_value=True), \
                mock.patch("cartshelf.whats_new.start", side_effect=lambda *a: done.append("news")
                           or where.append(threading.current_thread().name)), \
                mock.patch.object(self_update, "mark_ok", side_effect=lambda *a: done.append("ok")), \
                mock.patch("cartshelf.update_check.after_start", side_effect=lambda *a: done.append("check")), \
                mock.patch.object(self_update, "_refresh_quietly", side_effect=lambda: done.append("scripts")), \
                mock.patch("cartshelf.own_helpers.start", side_effect=lambda *a: done.append("helpers")), \
                mock.patch.object(fail_screen, "start", side_effect=lambda *a: done.append("screens")):
            steps = app._start_chores = self_update.chores(app)
            self.assertEqual(done, [])                                      # nothing yet
            n = 0
            while steps and n < 1000:                                       # as App._render_live: one a frame
                steps.pop(0)()
                n += 1
                time.sleep(0.001)
            app._scripts_thread.join(10)
            self.assertEqual(sorted(done), sorted(["news", "ok", "check", "scripts", "helpers", "screens"]))
            self.assertLess(done.index("news"), done.index("ok"))          # what's new before the ok mark
            self.assertEqual(where, ["start-marks"])                        # (its file reads off the frame: round 3)
            app._after = {"code": 0}
            self.assertEqual(len(self_update.chores(app)), 1)               # back after a game: only the ok mark
        with mock.patch("cartshelf.config.on_device", return_value=False):
            self.assertEqual(self_update.chores(app), [])

    def test_lean_start_imports(self):
        import ast
        import cartshelf.whats_new as wn
        tree = ast.parse(Path(wn.__file__).read_text(encoding="utf-8"))
        names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        names |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        self.assertNotIn("typing", names)                                   # typing was in the first drawn frame (SP 4 12-19)
        self.assertEqual(wn.Slide("i", "h", "l"), ("i", "h", "l", "", 2, 0))
        src = Path(fail_screen.__file__).read_text(encoding="utf-8")
        self.assertNotIn(".resolve()", src.split("SOURCES = ", 1)[1].split("#", 1)[0])   # no realpath at import

    def test_the_first_label_opens_few_font_sizes(self):
        # SP 4 2026-12-19: fit_text tried up to ~20 sizes for the first label, each opening the font file (200-540 ms); fonts by
        # path, never from bytes (failfix4: BytesIO made it worse on the SP)
        pygame.font.init()
        art._fonts.clear()
        opened, real = [], pygame.font.Font
        with mock.patch.object(pygame.font, "Font", lambda *a: opened.append(a) or real(*a)):
            lines, f = art.fit_text("The Legend of Zelda The Minish Cap", 140 * 0.86, 200 * 0.60)
        self.assertLessEqual(len(opened), 4)
        self.assertTrue(all(isinstance(a[0], str) or a[0] is None for a in opened))
        art._fonts.clear()

    def test_fit_text_picks_what_the_old_scan_picked(self):
        pygame.font.init()

        def old(text, max_w, max_h, max_lines=3):
            size = int(max_h / 1.6)
            while size > 8:
                f = art.font(size, True)
                lines = art.wrap(text, f, max_w)
                if len(lines) <= max_lines and len(lines) * f.get_linesize() <= max_h and all(f.size(x)[0] <= max_w for x in lines):
                    return lines, size
                size -= 2
            return art.wrap(text, art.font(8, True), max_w)[:max_lines], 8
        import random
        rnd = random.Random(7)
        words = "Zelda Minish Cap Super Mario Advance Pokemon Emerald Castlevania Aria of Sorrow Metroid Fusion Golden Sun X".split()
        sizes = {}
        for _ in range(400):
            t = " ".join(rnd.choice(words) for _ in range(rnd.randint(1, 7)))
            w, h, n = rnd.uniform(30, 400), rnd.uniform(10, 250), rnd.choice((1, 2, 3))
            art._fonts.clear()
            lines, f = art.fit_text(t, w, h, n)
            want_lines, want_size = old(t, w, h, n)
            sizes.setdefault(want_size, f)
            self.assertEqual(lines, want_lines, (t, w, h, n))
            self.assertIs(f, art.font(want_size, True), (t, w, h, n))
        art._fonts.clear()

    def test_start_imports_and_blur_tidy_run_on_threads(self):
        # SP 4 2026-12-19: the first chore frame was mostly imports + wall_scene.start_done's iterdir
        from cartshelf import app as app_mod, wall_scene
        self.assertNotIn("\nimport zipfile", Path(self_update.__file__).read_text(encoding="utf-8"))
        threads = []
        real_thread = threading.Thread

        class Spy(real_thread):                # (a class: a module imported here may define a Thread of its own)
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                threads.append(self)
        with mock.patch.object(threading, "Thread", Spy):
            app_mod._start_imports()
            for t in threads:
                t.join(10)
        self.assertEqual([t.name for t in threads], ["start-imports"])
        for name in app_mod.START_IMPORTS:
            self.assertIn(f"cartshelf.{name}", sys.modules)
        folder = self.data / "blurs"
        folder.mkdir()
        with mock.patch.object(wall_scene, "BLUR_DIR", [folder]), \
                mock.patch.dict(wall_scene._START, {"open": True, "used": {"kept"}}), \
                mock.patch.object(wall_scene, "_tidy") as tidy:
            seen = []
            tidy.side_effect = lambda *a: seen.append(threading.current_thread())
            wall_scene.start_done(background=True)
            for _ in range(200):
                if seen:
                    break
                time.sleep(0.01)
        self.assertEqual(len(seen), 1)
        self.assertIsNot(seen[0], threading.main_thread())

    def test_after_start_leaves_the_screens_to_the_job(self):
        app = SimpleNamespace(cfg=SimpleNamespace(data_dir=self.data, roms_dir=self.data / "roms", dry_run=False, profile="rg34xx-sp"),
                              notify=mock.Mock(), _after=None, whats_new=None)
        with mock.patch("cartshelf.config.on_device", return_value=True), \
                mock.patch("cartshelf.menus.knulli_build", return_value=True), \
                mock.patch.object(self_update, "refresh_scripts", return_value=[]), \
                mock.patch("cartshelf.update_check.after_start"), \
                mock.patch("cartshelf.whats_new.start"), \
                mock.patch.object(fail_screen, "fb_geometry", return_value=(72, 48, 96)), \
                mock.patch.object(fail_screen, "prepare", side_effect=AssertionError("written on the main thread")), \
                mock.patch.object(fail_screen, "_write", side_effect=AssertionError("written on the main thread")):
            self_update.after_start(app)
        self.assertIsInstance(app._fail_job, fail_screen.Job)

    def test_start_scripts_are_refreshed_on_a_thread(self):
        # SP 4 2026-12-19: a 444 ms start-up frame had refresh_scripts > device.boot_script_installed (a file read) in its stack
        app = SimpleNamespace(cfg=SimpleNamespace(data_dir=self.data, roms_dir=self.data / "roms", dry_run=False, profile="rg34xx-sp"),
                              notify=mock.Mock(), _after=None, whats_new=None)
        main, ran_on, go = threading.current_thread(), [], threading.Event()

        def slow():
            go.wait(10)                                                     # a slow SD card / bash -n
            ran_on.append(threading.current_thread())
            return []
        with mock.patch("cartshelf.config.on_device", return_value=True), \
                mock.patch("cartshelf.menus.knulli_build", return_value=True), \
                mock.patch("cartshelf.update_check.after_start"), mock.patch("cartshelf.whats_new.start"), \
                mock.patch.object(fail_screen, "start", return_value=None), \
                mock.patch.object(self_update, "refresh_scripts", side_effect=slow):
            self_update.after_start(app)                                    # returns while the refresh still waits
            self.assertEqual(ran_on, [])
            go.set()
            app._scripts_thread.join(10)
        self.assertEqual(len(ran_on), 1)
        self.assertIsNot(ran_on[0], main)

    def test_after_a_handed_over_game_only_the_ok_mark(self):
        app = SimpleNamespace(cfg=SimpleNamespace(data_dir=self.data, roms_dir=self.data / "roms", dry_run=False, profile="rg34xx-sp"),
                              notify=mock.Mock(), _after={"code": 0})
        with mock.patch("cartshelf.config.on_device", return_value=True), \
                mock.patch.object(fail_screen, "start") as prep, mock.patch.object(self_update, "refresh_scripts") as refresh:
            self_update.after_start(app)
        self.assertTrue((self.data / "update" / f"ok-{__version__}").is_file())
        prep.assert_not_called()
        refresh.assert_not_called()

    def test_fb_geometry(self):
        sysd = self.data / "fb0"
        sysd.mkdir()
        (sysd / "virtual_size").write_text("720,960\n")
        (sysd / "bits_per_pixel").write_text("32\n")
        (sysd / "modes").write_text("U:720x480p-60\n")
        self.assertEqual(fail_screen.fb_geometry(sysd), (720, 480, 960))
        (sysd / "modes").unlink()
        self.assertEqual(fail_screen.fb_geometry(sysd), (720, 480, 960))
        (sysd / "bits_per_pixel").write_text("16\n")
        self.assertIsNone(fail_screen.fb_geometry(sysd))
        self.assertIsNone(fail_screen.fb_geometry(self.data / "none"))


class RowRestart(Tmp):
    """SP T3 (2026-12-02): 9.9.9 was staged after System Information had been opened, the row kept "Check for update" and A ran a
    check (logging nothing). The real App: the page, A on the row, the exit code the start loop gets."""

    def setUp(self):
        super().setUp()
        from cartshelf import rom_setup
        roms = self.data.parent / "roms"
        (roms / "gba").mkdir(parents=True)
        (roms / "gba" / "Amber.gba").write_bytes(b"x")
        for p in (mock.patch.object(rom_setup, "candidates", lambda: []), mock.patch("time.strftime", lambda f, *a: "12:34"),
                  mock.patch("cartshelf.menus.on_device", return_value=True)):
            p.start()
            self.addCleanup(p.stop)
        from cartshelf.app import App
        from cartshelf.config import load_config
        self.app = App(load_config(str(roms), str(self.data), dry_run=False, windowed=True, scale=1, profile="rg34xx-sp"), headless=True)
        self.addCleanup(lambda: self.app.renderer.art.stop(10.0))
        self.app.update(1 / 60, 0)
        self.app.render()

    def stage(self, version="9.9.9"):
        n = self.data / "app.new"
        (n / "cartshelf").mkdir(parents=True)
        (n / "main.py").write_text("import sys\nsys.exit(1)\n")
        (n / "cartshelf" / "__init__.py").write_text(f'__version__ = "{version}"\n')
        (n / ".ready").write_text(json.dumps({"version": version}) + "\n")

    def open_info(self):
        from cartshelf import menus
        page = menus.system_info(self.app)
        page.parent = None
        self.app.menu = page.load()
        self.app.menu.sel = [i.label for i in page.items].index(f"CartShelf {__version__}")
        return self.app.menu.items[self.app.menu.sel]

    def test_staged_after_the_page_was_first_opened(self):
        self.assertEqual(self.open_info().right, "Check for update")      # opened once before anything was staged
        self.stage()
        row = self.open_info()                                              # opened again: it reads app.new
        self.assertEqual(row.right, "Restart to use 9.9.9")
        with mock.patch.dict(os.environ, {"CARTSHELF_SWAP": "1"}), \
                self.assertLogs("cartshelf.self_update", logging.INFO) as logs:
            self.app.menu_action("a")
        self.assertEqual((self.app.running, self.app.exit_code), (False, self_update.RESTART))
        self.assertTrue(any("A on the CartShelf row (ready 9.9.9)" in m for m in logs.output))
        self.assertTrue(any("restarting into the staged version 9.9.9 (exit 76" in m for m in logs.output))

    def test_staged_while_the_page_is_open(self):
        self.open_info()
        self.stage()                                                        # the page stays open; A reads app.new itself
        with mock.patch.dict(os.environ, {"CARTSHELF_SWAP": "1"}), mock.patch.object(self_update, "_opener") as net:
            self.app.menu_action("a")
        net.assert_not_called()                                             # no GitHub check instead of the restart
        self.assertEqual(self.app.exit_code, self_update.RESTART)

    def test_without_the_start_script_s_swap_the_handheld_restarts(self):
        self.stage()
        self.open_info()
        with mock.patch.dict(os.environ, {"CARTSHELF_SWAP": ""}), mock.patch.object(type(self.app), "reboot") as reboot, \
                self.assertLogs("cartshelf.self_update", logging.INFO) as logs:
            self.app.menu_action("a")
        reboot.assert_called_once()
        self.assertTrue(any("can't swap" in m for m in logs.output))

    def test_a_check_logs_its_answer(self):
        u = self_update.Updater(self.data, opener=release(__version__, make_zip(__version__)))
        with self.assertLogs("cartshelf.self_update", logging.INFO) as logs:
            u.press(None)
            for _ in range(500):
                if not u.busy:
                    break
                time.sleep(0.01)
        self.assertTrue(any("update check: up-to-date" in m for m in logs.output))


class Rows(Tmp):
    def test_system_information_on_the_handheld(self):
        from cartshelf import menus
        app = SimpleNamespace(cfg=SimpleNamespace(profile="rg34xx-sp", data_dir=self.data, roms_dir=self.data),
                              device=SimpleNamespace(os_version=lambda: "scarab 2026/05/11 00:09", free_space=lambda p: "1 GB",
                                                     ip_address=lambda: "1.2.3.4"),
                              renderer=SimpleNamespace(battery=lambda: 80), library={})
        with mock.patch.object(menus, "on_device", return_value=True):
            page = menus.system_info(app).load()
        labels = [i.label for i in page.items]
        self.assertEqual(labels[:2], ["Knulli scarab 2026/05/11 00:09", f"CartShelf {__version__}"])
        self.assertEqual(len(labels), 6)                                    # no new rows
        self.assertEqual([page.items[0].right, page.items[1].right], ["Check for update", "Check for update"])
        self.assertTrue(all(menus.choosable(i) for i in page.items[:2]))
        with mock.patch.object(menus, "on_device", return_value=False):
            page = menus.system_info(app).load()
        self.assertEqual([i.label for i in page.items][:2], ["Knulli", "CartShelf"])   # the PC dev run: as before


class Scripts(Tmp):
    def test_refresh_only_our_scripts_and_only_good_ones(self):
        import shutil as sh
        if not sh.which("bash"):
            self.skipTest("needs bash")
        src = self.data / "src"
        src.mkdir()
        good, bad = src / "custom.sh", src / "CartShelf.sh"
        good.write_bytes(b"#!/bin/bash\n# CartShelf: new\necho new\n")
        bad.write_bytes(b"#!/bin/bash\n# CartShelf\nif then fi(\n")
        mine, theirs, broken = self.data / "custom.sh", self.data / "other.sh", self.data / "ports.sh"
        mine.write_bytes(b"#!/bin/bash\n# CartShelf: old\n")
        theirs.write_bytes(b"#!/bin/bash\n# someone else's\n")
        broken.write_bytes(b"#!/bin/bash\n# CartShelf: old\n")
        done = self_update.refresh_scripts(targets=((good, mine), (good, theirs), (bad, broken), (good, self.data / "none.sh")),
                                           bash=sh.which("bash"))
        self.assertEqual(done, ["custom.sh"])
        self.assertEqual(mine.read_bytes(), good.read_bytes())
        self.assertEqual((self.data / "custom.sh.prev").read_bytes(), b"#!/bin/bash\n# CartShelf: old\n")
        self.assertIn(b"someone else", theirs.read_bytes())
        self.assertIn(b"old", broken.read_bytes())                          # bash -n refused the new one
        self.assertFalse((self.data / "ports.sh.new").exists() or (self.data / "none.sh").exists())
        self.assertEqual(self_update.refresh_scripts(targets=((good, mine),), bash=sh.which("bash")), [])   # already the same

    def test_an_update_brings_the_volume_keys_script_too(self):
        import shutil as sh
        if not sh.which("bash"):
            self.skipTest("needs bash")
        from cartshelf import device
        shipped = Path(__file__).resolve().parent.parent / "device" / "knulli" / "volume-key.sh"
        mine = self.data / "volume-key.sh"
        mine.write_bytes(b"#!/bin/sh\n# CartShelf: old\n")
        with mock.patch.object(device, "CUSTOM_SH", self.data / "a"), mock.patch.object(self_update, "PORTS_SH", self.data / "b"), \
                mock.patch.object(self_update, "VOLUME_SH", mine):
            self.assertEqual(self_update.refresh_scripts(bash=sh.which("bash")), ["volume-key.sh"])
        self.assertEqual(mine.read_bytes(), shipped.read_bytes())

    def test_the_shipped_scripts_pass_bash_n(self):
        import shutil as sh
        import subprocess
        if not sh.which("bash"):
            self.skipTest("needs bash")
        for name in ("custom.sh", "CartShelf.sh", "cartshelf-loop.sh", "volume-key.sh"):
            with self.subTest(name=name):
                f = Path(__file__).resolve().parent.parent / "device" / "knulli" / name
                self.assertEqual(subprocess.run([sh.which("bash"), "-n", str(f)]).returncode, 0)


if __name__ == "__main__":
    unittest.main()
