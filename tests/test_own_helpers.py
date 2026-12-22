"""cartshelf/own_helpers.py (2026-12-22): CartShelf's background scripts told apart from games, and the ones an update left running
from the old version replaced. On a fake /proc, and once with a real shell; only processes this test made get a signal."""
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cartshelf import device, own_helpers as oh  # noqa: E402

OLD = "/userdata/roms/ports/cartshelf/app/device/knulli/"
ROUTE = "Iface\tDestination\tGateway\nwlan0\t{}\t0101A8C0\n"


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.proc, self.data = self.tmp / "proc", self.tmp / "data"
        self.app = self.tmp / "system" / "app"
        for d in (self.proc, self.data, self.app / "device" / "knulli"):
            d.mkdir(parents=True)
        (self.app / "cartshelf").mkdir()
        (self.app / "main.py").write_text("")
        (self.app / "cartshelf" / "__init__.py").write_text("")
        for name in (oh.WIFI, oh.CHARGER):
            (self.app / "device" / "knulli" / name).write_text("#!/bin/bash\n")
        self.new = str(self.app / "device" / "knulli" / oh.WIFI)
        self.routes = self.tmp / "route"
        self.routes.write_text(ROUTE.format("00000000"))
        self.killed, self.started, self.slept = [], [], []
        for p in (mock.patch.object(device, "CUSTOM_SH", self.tmp / "custom.sh"),):
            p.start()
            self.addCleanup(p.stop)

    def add(self, pid, *args, ppid=1, fd=None):
        d = self.proc / str(pid)
        d.mkdir()
        (d / "cmdline").write_bytes("\0".join(args).encode() + b"\0")
        (d / "stat").write_text(f"{pid} (x y) S {ppid} 1 1 0")
        if fd:
            (d / "fd").mkdir()
            os.symlink("/dev/null", d / "fd" / "0")
            os.symlink(fd, d / "fd" / "255")

    def helper(self, pid=300, script=OLD + oh.WIFI, work=("sleep", "20"), **kw):
        self.add(pid, "/bin/bash", script, "run", "/userdata/system/cartshelf", **kw)
        self.add(pid + 1, *work, ppid=pid)

    def kill(self, pid, sig):
        self.killed.append((pid, sig))
        shutil.rmtree(self.proc / str(pid))

    def wifi(self, on_sleep=None, **kw):
        def sleep(s):
            self.slept.append(s)
            if on_sleep:
                on_sleep()
        return oh.refresh_wifi(self.data, proc=self.proc, app=self.app, routes=self.routes, sleep=sleep,
                               popen=lambda cmd, **k: self.started.append((cmd, k)), **{"kill": self.kill, **kw})


class Names(unittest.TestCase):
    def test_the_list_is_the_shipped_folder(self):
        shipped = {p.name for p in (ROOT / "device" / "knulli").glob("*.sh")}
        self.assertEqual(oh.NAMES, shipped - {"CartShelf.sh", "CartShelf Diagnostics.sh"})     # (those two are in the Ports folder)


class Wifi(Tmp):
    def test_the_old_one_is_replaced(self):
        self.helper()
        self.assertEqual(self.wifi(), "replaced")
        self.assertEqual(self.killed, [(300, signal.SIGTERM)])
        (cmd, kw), = self.started
        self.assertEqual(cmd, ["/bin/bash", self.new, "run", str(self.data)])
        self.assertTrue(kw["start_new_session"])                           # (stays while CartShelf is closed for a game)

    def test_this_versions_own_is_left_alone(self):
        self.helper(script=self.new, fd=self.new)
        self.assertEqual(self.wifi(), "")
        self.assertEqual((self.killed, self.started), ([], []))

    def test_an_update_in_the_same_folder(self):
        """the command line reads the same; the shell still holds the script of app.prev"""
        self.helper(script=self.new, fd=str(self.tmp / "system/app.prev/device/knulli" / oh.WIFI))
        self.assertEqual(self.wifi(), "replaced")

    def test_never_while_it_works_on_wifi(self):
        self.helper(work=("sleep", "2"))                                    # between its Wi-Fi off and on
        self.assertEqual(self.wifi(), "later")
        self.assertEqual((self.killed, self.started), ([], []))
        self.assertGreaterEqual(sum(self.slept), oh.WAIT_S)
        (self.proc / "301" / "cmdline").write_bytes(b"connmanctl\0enable\0wifi\0")
        self.assertEqual(self.wifi(), "later")

        def done():
            (self.proc / "301" / "cmdline").write_bytes(b"sleep\x0020\0")
        self.assertEqual(self.wifi(on_sleep=done), "replaced")

    def test_never_without_a_connection(self):
        """(Wi-Fi may be off by the helper's own hand: only it would switch it on again)"""
        self.helper()
        self.routes.write_text(ROUTE.format("0001A8C0"))
        self.assertEqual(self.wifi(), "later")
        self.assertEqual(self.killed, [])

    def test_only_what_is_certainly_ours(self):
        for pid, args in enumerate((
                ("bash", "/userdata/roms/ports/Game.sh"),
                ("bash", "/userdata/roms/ports/Game.sh", "run", OLD + oh.WIFI),
                ("bash", "/somewhere/else/device/knulli/wifi-wake.sh", "run", "/x"),      # no CartShelf in that folder
                ("bash", OLD + oh.WIFI, "check", "/x"),                                    # a check by hand
                ("nano", OLD + oh.WIFI, "run"),
                ("bash", "/userdata/system/wifi-wake.sh", "run", "/x")), 400):
            self.add(pid, *args)
        self.assertEqual(self.wifi(), "")
        self.assertEqual((self.killed, self.started), ([], []))

    def test_one_that_ignores_the_term_is_left_alone(self):
        self.helper()
        self.assertEqual(self.wifi(kill=lambda pid, sig: self.killed.append((pid, sig))), "later")
        self.assertEqual((self.killed, self.started), ([(300, signal.SIGTERM)], []))     # never a kill -9, never two helpers

    @unittest.skipUnless(os.path.isdir("/proc/self/fd") and shutil.which("bash"), "needs Linux and bash")
    def test_with_a_real_shell(self):
        old = self.tmp / "ports" / "app"
        (old / "device" / "knulli").mkdir(parents=True)
        (old / "cartshelf").mkdir()
        (old / "main.py").write_text("")
        (old / "cartshelf" / "__init__.py").write_text("")
        text = "while :; do sleep 20; done\n"
        for a in (old, self.app):
            (a / "device" / "knulli" / oh.WIFI).write_text(text)
        kids = []

        def spawn(cmd, **kw):
            kids.append(subprocess.Popen(cmd, **kw))

        def tidy():
            for k in kids:
                try:
                    os.killpg(k.pid, signal.SIGKILL)                       # (its own session: the shell and its sleep)
                except ProcessLookupError:
                    pass
                k.wait(5)
        self.addCleanup(tidy)
        spawn(["/bin/bash", str(old / "device/knulli" / oh.WIFI), "run", str(self.data)], start_new_session=True)
        bystander = subprocess.Popen(["sleep", "30"])
        self.addCleanup(bystander.wait, 5)
        self.addCleanup(bystander.kill)

        def go(**kw):
            def sleep(s):
                kids[0].poll()                                              # (reap it: here it is this test's child, not init's)
                time.sleep(min(s, 0.1))
            return oh.refresh_wifi(self.data, app=self.app, routes=self.routes, popen=spawn, sleep=sleep)
        self.assertEqual(go(), "replaced")
        self.assertEqual(kids[0].wait(5), -signal.SIGTERM)
        self.assertEqual(len(kids), 2)
        end = time.monotonic() + 5
        while kids[1].pid not in oh.running(oh.WIFI, "run") and time.monotonic() < end:
            time.sleep(0.01)
        self.assertIsNone(kids[1].poll())
        self.assertEqual(go(), "")                                          # the new one is this version's: left alone
        self.assertIsNone(bystander.poll())


class Charger(Tmp):
    def test_the_old_watcher_is_replaced(self):
        run = lambda: oh.refresh_charger(self.data, proc=self.proc, app=self.app, kill=self.kill, start=self.started.append)  # noqa: E731
        self.assertEqual(run(), "")
        self.add(500, "/bin/sh", OLD + oh.CHARGER, "watch", "/userdata/system/cartshelf")
        self.assertEqual(run(), "replaced")
        self.assertEqual((self.killed, self.started), ([(500, signal.SIGTERM)], [self.data]))
        self.add(501, "/bin/sh", str(self.app / "device/knulli" / oh.CHARGER), "watch", "/userdata/system/cartshelf")
        self.assertEqual(run(), "")


if __name__ == "__main__":
    unittest.main()
