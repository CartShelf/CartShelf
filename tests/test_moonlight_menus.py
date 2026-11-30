"""moonlight_menus.py (2026-11-22): the setup page, pairing and refresh jobs, the shelf swap and the status card,
driven with a fake App and a fake `moonlight` program (no device, host or network)."""
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

from cartshelf import moonlight, moonlight_menus as mm, systems  # noqa: E402
from cartshelf.systems import SYSTEMS  # noqa: E402

FAKE = r'''
import sys, time
args = sys.argv[1:]
mode, host = args[0], (args[1] if len(args) > 1 else "")
if host == "badhost":
    print("Unable to connect to badhost"); sys.exit(1)
if mode == "pair":
    print("Please enter the following PIN on the target PC: 4821", flush=True)
    time.sleep(30 if host == "slow" else 0.3)
    print("Succesfully paired")
elif mode == "list":
    print("1. Desktop"); print("2. Example Game")
'''


class FakeApp:
    def __init__(self, data_dir, profile="rg34xx-sp"):
        self.cfg = SimpleNamespace(data_dir=Path(data_dir), profile=profile)
        self.systems = tuple(SYSTEMS)
        self.sources = ()
        self.library = {"nes": []}
        self.notes = []
        self.changed = 0

    def notify(self, text, seconds=2.2):
        self.notes.append(text)

    def _library_changed(self, initial=False):
        self.changed += 1


def wait(cond, seconds=10):
    end = time.monotonic() + seconds
    while not cond() and time.monotonic() < end:
        time.sleep(0.02)
    return cond()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        fake = self.dir / "fake.py"
        fake.write_text(FAKE, encoding="utf-8")
        self.fake = fake
        self.app = FakeApp(self.dir)
        self.app.moonlight = mm.Controller(self.dir, runner=self.runner, popen=self.popen)
        for p in (mock.patch.object(moonlight, "find_client", lambda *a, **k: "x"),):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(systems.EXTRA.pop, "moonlight", None)

    def runner(self, cmd, timeout):
        done = subprocess.run([sys.executable, str(self.fake)] + cmd[1:], capture_output=True, text=True, timeout=10)
        return done.returncode, done.stdout + done.stderr

    def popen(self, cmd, **kw):
        return subprocess.Popen([sys.executable, str(self.fake)] + cmd[1:], **kw)

    def item(self, menu, label):
        return next(i for i in menu.items if i.label == label)

    def set_host(self, menu, host):
        self.item(menu, "Host PC").set(host)

    def do_pair(self, host="192.168.1.50"):
        menu = mm.page(self.app)
        self.set_host(menu, host)
        self.item(menu, "Pair with PC").action()
        ctl = self.app.moonlight
        self.assertTrue(wait(lambda: ctl.pairing.done))
        mm.poll(self.app, menu)
        mm.finish(self.app)
        return menu


class PageTests(Base):
    def test_rows(self):
        menu = mm.page(self.app)
        self.assertEqual([i.label for i in menu.items],
                         ["Host PC", "Pair with PC", "Test connection", "Stream quality", "Bitrate", "Remove Moonlight"])
        self.assertLessEqual(len(menu.items), 7)                 # test_menu_layout: 7 rows per page
        self.assertTrue(menu.ml_page)
        for it in menu.items:
            it.load()

    def test_quality_and_bitrate_are_saved(self):
        menu = mm.page(self.app)
        self.item(menu, "Stream quality").change("720p60")
        self.item(menu, "Bitrate").change("10")
        s = moonlight.load(self.dir)
        self.assertEqual((s["quality"], s["bitrate"]), ("720p60", 10))

    def test_bad_host_is_refused(self):
        menu = mm.page(self.app)
        self.set_host(menu, "x; reboot")
        self.assertEqual(moonlight.load(self.dir)["host"], "")
        self.assertTrue(any("isn't an address" in n for n in self.app.notes))

    def test_pair_and_test_dim_until_the_address_is_in(self):
        # owner's pick A, 2026-11-30 (review-moonlight-steps-before-after.png): they looked ready and only said what was missing when pressed
        from cartshelf.menus import choosable
        menu = mm.page(self.app).load()
        pair, test = self.item(menu, "Pair with PC"), self.item(menu, "Test connection")
        self.assertEqual([choosable(i) for i in menu.items], [True, False, False, True, True, True])   # quality, bitrate: any time
        self.set_host(menu, "x; reboot")                                     # refused: still dim
        self.assertFalse(choosable(pair))
        self.set_host(menu, "192.168.1.50")
        self.assertTrue(choosable(pair) and choosable(test))
        self.assertTrue(choosable(self.item(mm.page(self.app).load(), "Pair with PC")))   # and when the page opens again
        mm._remove(self.app, menu)                                           # Remove Moonlight: the address is gone, dim again
        self.assertFalse(choosable(pair))

    def test_pair_and_test_need_a_host_and_pairing(self):
        menu = mm.page(self.app)
        self.item(menu, "Pair with PC").action()
        self.item(menu, "Test connection").action()
        self.assertEqual(len(self.app.notes), 2)
        self.assertFalse(self.app.moonlight.pairing_busy)
        self.set_host(menu, "192.168.1.50")
        self.item(menu, "Test connection").action()
        self.assertIn("Pair with the PC first", self.app.notes[-1])


class FlowTests(Base):
    def test_full_pairing_puts_the_shelf_on(self):
        self.app.systems = tuple(SYSTEMS)
        menu = mm.page(self.app)
        self.set_host(menu, "192.168.1.50")
        self.item(menu, "Pair with PC").action()
        ctl = self.app.moonlight
        self.assertTrue(wait(lambda: ctl.pairing.pin))
        mm.poll(self.app, menu)
        self.assertEqual(menu.ml_status["pin"], "4821")
        self.assertIn("4821", mm.card_lines(menu.ml_status)[0])
        self.assertTrue(wait(lambda: ctl.pairing.done))
        mm.finish(self.app)
        self.assertTrue(moonlight.load(self.dir)["paired"])
        self.assertTrue(wait(lambda: ctl.job is not None and ctl.job.done))
        mm.finish(self.app)
        self.assertEqual(self.app.systems[-1].id, "moonlight")
        self.assertEqual([g.title for g in self.app.library["moonlight"]], ["Desktop", "Example Game"])
        self.assertTrue(any(getattr(s, "__name__", "") == "moonlight_games" for s in self.app.sources))
        self.assertGreater(self.app.changed, 0)
        self.assertIn("2 games", ctl.last["message"])

    def test_pairing_failure_is_a_message_and_no_shelf(self):
        menu = self.do_pair("badhost")
        self.assertFalse(moonlight.load(self.dir)["paired"])
        self.assertEqual(self.app.systems, tuple(SYSTEMS))
        self.assertIn("Can't reach", self.app.moonlight.last["message"])

    def test_changing_the_host_unpairs_and_hides(self):
        menu = self.do_pair()
        wait(lambda: self.app.moonlight.job is not None and self.app.moonlight.job.done)
        mm.finish(self.app)
        self.assertEqual(self.app.systems[-1].id, "moonlight")
        self.set_host(menu, "192.168.1.60")
        self.assertFalse(moonlight.load(self.dir)["paired"])
        self.assertNotIn("moonlight", [s.id for s in self.app.systems])
        self.assertNotIn("moonlight", self.app.library)

    def test_remove_clears_everything(self):
        menu = self.do_pair()
        wait(lambda: self.app.moonlight.job is not None and self.app.moonlight.job.done)
        mm.finish(self.app)
        question = self.item(menu, "Remove Moonlight").action()
        self.assertTrue(moonlight.is_set_up(self.dir))                     # it asks first
        self.item(question, "Remove Moonlight").action()
        self.assertFalse(moonlight.is_set_up(self.dir))
        self.assertNotIn("moonlight", [s.id for s in self.app.systems])
        self.assertNotIn("moonlight", self.app.library)
        self.assertFalse((self.dir / "moonlight_apps.json").exists())
        self.assertFalse(any(getattr(s, "__name__", "") == "moonlight_games" for s in self.app.sources))

    def test_test_connection_reports_failure_and_keeps_the_cache(self):
        moonlight.save(self.dir, {"host": "badhost", "paired": True})
        moonlight.save_apps(self.dir, "badhost", ["Old Game"])
        menu = mm.page(self.app)
        self.item(menu, "Test connection").action()
        self.assertTrue(wait(lambda: self.app.moonlight.job.done))
        mm.finish(self.app)
        self.assertEqual(moonlight.load_apps(self.dir)["apps"], ["Old Game"])
        self.assertIn("Can't reach", self.app.notes[-1])

    def test_cancel_stops_a_waiting_pairing(self):
        menu = mm.page(self.app)
        self.set_host(menu, "slow")
        self.item(menu, "Pair with PC").action()
        ctl = self.app.moonlight
        self.assertTrue(wait(lambda: ctl.pairing.pin))
        mm.cancel(self.app)
        self.assertTrue(wait(lambda: ctl.pairing.done, 10))
        self.assertFalse(ctl.pairing.ok)


class HookTests(Base):
    def test_startup_without_pairing_changes_nothing(self):
        self.assertFalse(mm.startup(self.app))
        self.assertEqual((self.app.systems, self.app.sources), (tuple(SYSTEMS), ()))
        self.assertFalse(mm.start(self.app))

    def test_startup_with_pairing_adds_shelf_and_source(self):
        moonlight.save(self.dir, {"host": "192.168.1.50", "paired": True})
        moonlight.save_apps(self.dir, "192.168.1.50", ["Desktop"])
        self.assertTrue(mm.startup(self.app))
        self.assertEqual(self.app.systems[-1].id, "moonlight")
        found = self.app.sources[-1]()
        self.assertEqual([g.title for g in found["moonlight"]], ["Desktop"])
        self.assertIn("moonlight", systems.EXTRA)

    def test_start_refreshes_only_when_old(self):
        moonlight.save(self.dir, {"host": "192.168.1.50", "paired": True})
        moonlight.save_apps(self.dir, "192.168.1.50", ["Desktop"])
        self.assertFalse(mm.start(self.app))                     # fresh cache
        self.assertTrue(mm.start(self.app, force=True))
        self.assertTrue(wait(lambda: self.app.moonlight.job.done))
        mm.finish(self.app)
        self.assertEqual(moonlight.load_apps(self.dir)["apps"], ["Desktop", "Example Game"])

    def test_pc_build_does_nothing(self):
        pc = FakeApp(self.dir, profile="pc")
        moonlight.save(self.dir, {"host": "192.168.1.50", "paired": True})
        self.assertFalse(mm.startup(pc))
        self.assertFalse(mm.start(pc, force=True))
        mm.cancel(pc)
        self.assertEqual(pc.systems, tuple(SYSTEMS))


class CardTests(Base):
    def test_card_lines(self):
        self.assertEqual(mm.card_lines({"client": False})[2], "bad")
        self.assertIn("Not set up", mm.card_lines({"client": True})[0])
        self.assertIn("Not paired", mm.card_lines({"client": True, "host": "h"})[0])
        head, detail, tone = mm.card_lines({"client": True, "host": "h", "paired": True, "games": 1, "checked": "just now"})
        self.assertEqual(tone, "ok")
        self.assertIn("1 game", head)
        self.assertNotIn("1 games", head)
        self.assertIn("Start + Select + L1 + R1", detail)
        self.assertEqual(mm.card_lines({"client": True, "host": "h", "paired": True,
                                        "last": {"state": "error", "message": "boom"}})[2], "bad")
        self.assertIn("PIN  4821", mm.card_lines({"pairing": True, "pin": "4821", "host": "h"})[0])

    def test_draw_extra_draws_only_on_the_page(self):
        import pygame
        pygame.init()
        c = pygame.Surface((720, 480))
        c.fill((10, 10, 10))
        before = pygame.image.tobytes(c, "RGB")
        mm.draw_extra(c, SimpleNamespace(items=[1, 2]))
        self.assertEqual(pygame.image.tobytes(c, "RGB"), before)
        menu = mm.page(self.app)
        mm.draw_extra(c, menu)
        self.assertNotEqual(pygame.image.tobytes(c, "RGB"), before)


if __name__ == "__main__":
    unittest.main()
