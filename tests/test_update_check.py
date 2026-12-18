"""The quiet CartShelf update check at every start (owner, 2026-12-15; cartshelf/update_check.py). A fake GitHub and a fake route
table: never the network, never a device."""
import hashlib
import io
import json
import os
import sys
import tempfile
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

from cartshelf import __version__, self_update, update_check  # noqa: E402

UP = "Iface\tDestination\tGateway\tFlags\nwlan0\t00000000\t0101A8C0\t0003\nwlan0\t0001A8C0\t00000000\t0001\n"
DOWN = "Iface\tDestination\tGateway\tFlags\nlo\t00000000\t00000000\t0001\n"


def make_zip(version):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("cartshelf/app/main.py", "print('hi')\n")
        z.writestr("cartshelf/app/cartshelf/__init__.py", f'__version__ = "{version}"\n')
    return buf.getvalue()


class FakeGitHub:
    def __init__(self, version, broken=False):
        self.data = make_zip(version)
        meta = {"tag_name": f"v{version}", "assets": [
            {"name": "cartshelf.zip", "size": len(self.data), "browser_download_url": "https://dl/zip"},
            {"name": "cartshelf.zip.sha256", "size": 80, "browser_download_url": "https://dl/sha"}]}
        self.files = {self_update.API: json.dumps(meta).encode(), "https://dl/zip": self.data,
                      "https://dl/sha": f"{hashlib.sha256(self.data).hexdigest()}  cartshelf.zip\n".encode()}
        self.asked, self.broken = [], broken

    def __call__(self, url):
        self.asked.append(url)
        if self.broken or url not in self.files:
            raise OSError("no answer")
        return io.BytesIO(self.files[url])


class Fx:
    def blocking(self, t):
        return False


class FakeApp:
    def __init__(self, data):
        self.cfg = SimpleNamespace(data_dir=data, dry_run=False)
        self.mode, self.t, self.fx = "shelf", 0.0, Fx()
        self.running, self.game_running, self.scanning, self.loading = True, False, None, None
        self.resume_prompt, self.notes, self.exit_code = None, [], None
        self.state = SimpleNamespace(save=lambda: None)
        self.open = False

    def covered(self):
        return self.open or self.resume_prompt is not None

    def notify(self, text, seconds=2.2, whole=False):
        self.notes.append(text)


def newer_version():
    parts = [int(p) for p in __version__.split(".")]
    parts[-1] += 1
    return ".".join(map(str, parts))


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.dir = Path(t.name)
        self.data = self.dir / "data"
        self.data.mkdir()
        self.routes = self.dir / "route"
        self.routes.write_text(UP)
        self.app = FakeApp(self.data)

    def run_check(self, gh, wait_max=30.0, sleeps=None, boot="boot-1", now=None):
        def sleep(s):
            if sleeps is not None:
                sleeps.append(s)
                if len(sleeps) == 3:
                    self.routes.write_text(UP)     # Wi-Fi comes up while it waits
        bp = self.dir / "boot_id"
        bp.write_text(boot + "\n")
        update_check.after_start(self.app, opener=gh, routes=self.routes, sleep=sleep, step=1.0, wait_max=wait_max,
                                 boot_path=bp, clock=(lambda: now) if now is not None else time.time)
        job = getattr(self.app, "_update_check", None)
        if job is None:
            return None
        for _ in range(200):
            if job["done"]:
                return job
            time.sleep(0.01)
        self.fail("the check didn't finish")

    def restart(self):
        """CartShelf starts again (a crash, after Melee): a new App, the same data folder."""
        self.app = FakeApp(self.data)


class Online(unittest.TestCase):
    def test_default_route_means_online(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "route"
            p.write_text(UP)
            self.assertTrue(update_check.online(p))
            p.write_text(DOWN)
            self.assertFalse(update_check.online(p))
            self.assertFalse(update_check.online(Path(d) / "missing"))


class Check(Base):
    def test_nothing_new_shows_nothing(self):
        gh = FakeGitHub(__version__)
        job = self.run_check(gh)
        self.assertIsNone(job["offer"])
        update_check.tick(self.app)
        self.assertIsNone(self.app.resume_prompt)
        self.assertEqual(self.app.notes, [])
        self.assertEqual(gh.asked, [self_update.API])                # one look, nothing downloaded

    def test_a_test_build_is_offered_the_final_of_its_version(self):
        marker = self.dir / "test_build.txt"
        marker.write_text("rc2\n")
        with mock.patch.object(self_update, "TEST_BUILD", marker):
            job = self.run_check(FakeGitHub(__version__))
        self.assertEqual(job["offer"]["version"], __version__)

    def test_no_answer_shows_nothing(self):
        job = self.run_check(FakeGitHub(newer_version(), broken=True))
        self.assertIsNone(job["offer"])
        update_check.tick(self.app)
        self.assertEqual((self.app.resume_prompt, self.app.notes), (None, []))

    def test_waits_for_wifi_first(self):
        self.routes.write_text(DOWN)
        gh, sleeps = FakeGitHub(newer_version()), []
        job = self.run_check(gh, sleeps=sleeps)
        self.assertEqual(len(sleeps), 3)
        self.assertEqual(job["offer"]["version"], newer_version())

    def test_no_wifi_no_check(self):
        self.routes.write_text(DOWN)
        gh = FakeGitHub(newer_version())
        job = self.run_check(gh, wait_max=3.0, sleeps=[0, 0, 0, 0])   # (already "3 sleeps": Wi-Fi never comes)
        self.assertIsNone(job["offer"])
        self.assertEqual(gh.asked, [])

    def test_set_aside_version_is_not_offered(self):
        (self.data / "update").mkdir()
        (self.data / "update" / "set-aside.json").write_text(json.dumps([newer_version()]))
        self.assertIsNone(self.run_check(FakeGitHub(newer_version()))["offer"])

    def test_once_per_start(self):
        gh = FakeGitHub(__version__)
        self.run_check(gh)
        update_check.after_start(self.app, opener=gh, routes=self.routes)
        self.assertEqual(gh.asked, [self_update.API])

    def test_off_in_config(self):
        self.app.cfg.update_check = False
        update_check.after_start(self.app, opener=FakeGitHub(newer_version()), routes=self.routes)
        self.assertIsNone(getattr(self.app, "_update_check", None))


class OncePerPowerOn(Base):
    def test_a_restart_in_the_same_boot_never_checks_again(self):
        gh = FakeGitHub(__version__)
        self.run_check(gh, boot="A")
        self.restart()
        self.assertIsNone(self.run_check(gh, boot="A"))
        self.assertEqual(gh.asked, [self_update.API])

    def test_a_new_boot_within_6_hours_doesnt_look(self):
        gh = FakeGitHub(__version__)
        self.run_check(gh, boot="A", now=1_000_000)
        self.restart()
        self.run_check(gh, boot="B", now=1_000_000 + 5 * 3600)
        self.assertEqual(gh.asked, [self_update.API])
        self.restart()
        self.run_check(gh, boot="C", now=1_000_000 + 7 * 3600)
        self.assertEqual(gh.asked, [self_update.API] * 2)

    def test_a_last_check_in_the_future_is_stale(self):
        (self.data / "update").mkdir()
        (self.data / "update" / "last-check").write_text("9999999999\n")
        gh = FakeGitHub(__version__)
        self.run_check(gh, now=1_000_000)
        self.assertEqual(gh.asked, [self_update.API])

    def test_no_answer_isnt_a_last_check(self):
        self.run_check(FakeGitHub(newer_version(), broken=True), boot="A", now=1_000_000)
        self.restart()
        gh = FakeGitHub(newer_version())
        job = self.run_check(gh, boot="B", now=1_000_100)
        self.assertEqual(job["offer"]["version"], newer_version())

    def test_no_wifi_this_boot_gives_up_until_the_next(self):
        self.routes.write_text(DOWN)
        gh = FakeGitHub(newer_version())
        self.run_check(gh, wait_max=3.0, sleeps=[0, 0, 0, 0], boot="A")
        self.restart()
        self.routes.write_text(UP)
        self.assertIsNone(self.run_check(gh, boot="A"))
        self.assertEqual(gh.asked, [])

    def test_wifi_off_in_settings_does_nothing(self):
        self.app.device = SimpleNamespace(conf={"wifi.enabled": "0"})
        gh = FakeGitHub(newer_version())
        job = self.run_check(gh)
        self.assertTrue(job["done"])
        self.assertIsNone(job["offer"])
        self.assertEqual(gh.asked, [])


class PopUp(Base):
    def offer(self):
        gh = FakeGitHub(newer_version())
        self.run_check(gh)
        self.app._updates = (None, self_update.Updater(self.data, opener=gh))
        return gh

    def test_waits_until_nothing_is_open(self):
        self.offer()
        self.app.open = True
        update_check.tick(self.app)
        self.assertIsNone(self.app.resume_prompt)
        self.app.open, self.app.mode = False, "game"
        update_check.tick(self.app)
        self.assertIsNone(self.app.resume_prompt)
        self.app.mode = "home"
        update_check.tick(self.app)
        mark, prompt = self.app.resume_prompt
        self.assertEqual(mark, update_check.MARK)
        self.assertEqual(prompt.words()[2], ("Install", "Not now"))

    def test_early_press_ignored_then_b_is_not_now(self):
        self.offer()
        update_check.tick(self.app)
        _, prompt = self.app.resume_prompt
        self.assertIsNone(prompt.handle("a", now=prompt.since + 0.1))
        self.assertEqual(prompt.handle("b", now=prompt.since + 1), update_check.LATER)
        self.app.resume_prompt = None
        update_check.answer(self.app, update_check.LATER)
        update_check.tick(self.app)
        self.assertIsNone(self.app.resume_prompt)                      # asked once per start
        self.assertIsNone(self_update.staged(self.data))

    def test_install_downloads_then_restarts_when_free(self):
        self.offer()
        update_check.tick(self.app)
        _, prompt = self.app.resume_prompt
        self.assertEqual(prompt.handle("a", now=prompt.since + 1), update_check.INSTALL)
        self.app.resume_prompt = None
        os.environ["CARTSHELF_SWAP"] = "1"
        self.addCleanup(os.environ.pop, "CARTSHELF_SWAP", None)
        update_check.answer(self.app, update_check.INSTALL)
        up = self.app._updates[1]
        for _ in range(300):
            if not up.busy:
                break
            time.sleep(0.01)
        self.assertEqual(self_update.staged(self.data), newer_version())
        self.app.open = True                                           # a menu is open: no restart yet
        update_check.tick(self.app)
        self.assertTrue(self.app.running)
        self.app.open = False
        update_check.tick(self.app)
        self.assertEqual((self.app.running, self.app.exit_code), (False, self_update.RESTART))
        self.assertTrue(any("Restarting into" in n for n in self.app.notes))

    def test_already_downloaded_asks_restart(self):
        p = update_check.UpdatePrompt("1.2.3", staged=True)
        self.assertEqual(p.words()[2], ("Restart", "Not now"))

    def test_draws(self):
        from cartshelf import art
        pygame.init()
        art._fonts.clear()                       # an earlier test may have quit pygame, leaving dead cached fonts
        art._texts.clear()
        pygame.init()
        c = pygame.Surface((720, 480))
        update_check.draw_prompt(c, update_check.UpdatePrompt("1.2.3", size=1_700_000))
        update_check.draw_prompt(c, update_check.UpdatePrompt("1.2.3", staged=True))


if __name__ == "__main__":
    unittest.main()
