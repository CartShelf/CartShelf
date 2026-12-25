"""The in-game menu's parts with fakes (cartshelf/ingame/pad.py, procs.py, screen.py): the pad's events, keys down and grab; the game's
process tree from a fake /proc (the SP proof test's real trees), freezing that always ends, Knulli's way of closing a game, the ports
that keep MENU; fb0 as a plain file: the page on screen found after a page flip, put back byte for byte, the dimmed backdrop."""
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf.ingame import pad, procs, screen  # noqa: E402


def ev(typ, code, value, sec=100, usec=0):
    return pad.EVENT.pack(sec, usec, typ, code, value)


class FakeIoctl:
    def __init__(self, keys=(), hats=None):
        self.keys, self.hats, self.calls = list(keys), dict(hats or {}), []

    def __call__(self, fd, req, arg):
        self.calls.append(req)
        if req == pad.EVIOCGKEY:
            bits = bytearray(pad.KEY_BYTES)
            for k in (self.keys.pop(0) if self.keys and isinstance(self.keys[0], (set, list, tuple)) else self.keys):
                bits[k // 8] |= 1 << (k % 8)
            return bytes(bits)
        if req == pad.EVIOCGRAB:
            return 0
        for axis in (pad.ABS_HAT0X, pad.ABS_HAT0Y):
            if req == pad.EVIOCGABS(axis):
                return pad.ABSINFO.pack(self.hats.get(axis, 0), -1, 1, 0, 0, 0)
        raise OSError("unknown ioctl")


def make_pad(ioctl=None):
    with mock.patch("os.open", return_value=99):
        return pad.Pad("/dev/input/event1", ioctl=ioctl or FakeIoctl())


class Pad(unittest.TestCase):
    def test_find_by_name(self):
        with tempfile.NamedTemporaryFile("w", delete=False, suffix=".txt") as f:
            f.write('I: Bus=0000\nN: Name="axp2202-pek"\nH: Handlers=kbd event0 \n\n'
                    'I: Bus=0019\nN: Name="Anbernic RG34XX-SP Controller"\nH: Handlers=kbd js0 event1 \n')
        self.addCleanup(os.unlink, f.name)
        self.assertEqual(pad.find(f.name), "/dev/input/event1")
        self.assertEqual(pad.find(f.name + ".missing"), pad.FALLBACK)

    def test_keys_and_the_dpad_as_keys(self):
        p = make_pad()
        data = (ev(pad.EV_KEY, pad.MENU, 1, 100, 500000) + ev(0, 0, 0) + ev(pad.EV_KEY, pad.MENU, 0)
                + ev(pad.EV_ABS, pad.ABS_HAT0Y, 1) + ev(pad.EV_ABS, pad.ABS_HAT0Y, 0)
                + ev(pad.EV_ABS, pad.ABS_HAT0X, -1) + ev(pad.EV_ABS, pad.ABS_HAT0X, 1) + ev(pad.EV_ABS, 0, 30))
        with mock.patch("os.read", return_value=data):
            got = [(code, value) for _, _, code, value in p.events()]
        self.assertEqual(got, [(pad.MENU, 1), (pad.MENU, 0), (pad.DOWN, 1), (pad.DOWN, 0), (pad.LEFT, 1),
                               (pad.LEFT, 0), (pad.RIGHT, 1)])
        with mock.patch("os.read", return_value=ev(pad.EV_KEY, pad.A, 1, 100, 500000)):
            self.assertEqual(p.events()[0][1], 100.5)                  # the event's own time, for the timings

    def test_keys_down_and_waiting_for_all_up(self):
        f = FakeIoctl(keys=[{pad.MENU}, {pad.MENU}, set()])
        p = make_pad(f)
        with mock.patch.object(p, "wait", return_value=False):
            self.assertTrue(p.wait_all_up(1.0))
        self.assertEqual(make_pad(FakeIoctl(hats={pad.ABS_HAT0Y: -1})).keys_down(), {pad.UP})
        self.assertEqual(make_pad(FakeIoctl(keys=[pad.AFTER_MENU])).keys_down(), set())     # the pad's own key after MENU
        self.assertEqual(make_pad(FakeIoctl(keys=[pad.AFTER_MENU, pad.A])).keys_down(), {pad.A})
        stuck = make_pad(FakeIoctl(keys=[pad.A]))
        with mock.patch.object(stuck, "wait", return_value=False):
            self.assertFalse(stuck.wait_all_up(0.05, step=0.01))

    def test_take_and_give_back(self):
        f = FakeIoctl()
        p = make_pad(f)
        p.take()
        self.assertTrue(p.grabbed)
        with mock.patch("os.close"):
            p.close()
        self.assertFalse(p.grabbed)
        self.assertEqual(f.calls.count(pad.EVIOCGRAB), 2)


def fake_proc(root: Path, procs_: dict):
    """procs_: pid -> (ppid, start, argv)."""
    for pid, (ppid, start, argv) in procs_.items():
        d = root / str(pid)
        d.mkdir(parents=True)
        fields = ["S", str(ppid)] + ["0"] * 17 + [str(start)] + ["0"] * 5
        (d / "stat").write_text(f"{pid} ({os.path.basename(argv[0])[:15]}) " + " ".join(fields))
        (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
    (root / "self").mkdir()


LAUNCHER = ["/usr/bin/python", "/usr/bin/emulatorlauncher", "-p1index", "0"]
STS2 = {   # the proof test's StS2 tree (13 processes), plus CartShelf's loop and an old launcher that ended
    3115: (1, 10, ["/bin/bash", "cartshelf-loop.sh"]),
    9072: (3115, 500, LAUNCHER + ["-system", "ports", "-rom", "/userdata/roms/ports/Slay the Spire 2.sh"]),
    9130: (9072, 501, ["/bin/bash", "/userdata/roms/ports/Slay the Spire 2.sh"]),
    9198: (9130, 502, ["tee", "/userdata/roms/ports/sts2/log.txt"]),
    9318: (9130, 503, ["/userdata/system/.local/share/PortMaster/gptokeyb", "-1", "SlayTheSpire2"]),
    9319: (9130, 504, ["/bin/bash", "/tmp/weston/westonwrap.sh", "headless"]),
    9353: (9319, 505, ["./seatd"]),
    9358: (9319, 506, ["./wp_weston", "-c", "/tmp/weston/weston.ini"]),
    9365: (9319, 507, ["/userdata/roms/ports/sts2/SlayTheSpire2", "--display-driver", "x11"]),
    9436: (9358, 508, ["bin/Xwayland", ":0"]),
    7000: (3115, 100, LAUNCHER + ["-system", "gba", "-rom", "old.gba"]),
}


class Procs(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.root, True)

    def test_the_newest_launchers_tree_parents_first_never_ourselves(self):
        tree_ = dict(STS2)
        tree_[4242] = (9130, 509, ["python3", "-m", "cartshelf.ingame.watcher"])
        fake_proc(self.root, tree_)
        t = procs.table(str(self.root))
        got = procs.game_tree(t, me=4242)
        self.assertEqual(got[0], 9072)
        self.assertEqual(set(got), {9072, 9130, 9198, 9318, 9319, 9353, 9358, 9365, 9436})
        self.assertLess(got.index(9319), got.index(9358))
        self.assertLess(got.index(9358), got.index(9436))
        self.assertEqual(procs.kind(t, got), "port")
        self.assertEqual(procs.launch_args(t, got)["rom"], "/userdata/roms/ports/Slay the Spire 2.sh")
        self.assertEqual(procs.game_tree({1: (0, 1, ["/sbin/init"])}, me=5), [])

    def test_kinds(self):
        fake_proc(self.root, {10: (1, 5, LAUNCHER + ["-system", "gba", "-rom", "k.gba"]),
                              11: (10, 6, ["/usr/bin/retroarch", "-L", "mgba_libretro.so"])})
        t = procs.table(str(self.root))
        self.assertEqual(procs.kind(t, procs.game_tree(t, me=1)), "retroarch")
        self.assertEqual(procs.kind({10: (1, 5, LAUNCHER + ["-system", "nds"]), 11: (10, 6, ["./drastic"])}, [10, 11]), "standalone")

    def test_frozen_always_ends_and_in_order(self):
        sent = []
        kill = lambda p, s: sent.append((p, s))          # noqa: E731
        with self.assertRaises(RuntimeError):
            with procs.frozen([1, 2, 3], kill):
                raise RuntimeError("the menu broke")
        self.assertEqual(sent, [(1, procs.SIGSTOP), (2, procs.SIGSTOP), (3, procs.SIGSTOP),
                                (3, procs.SIGCONT), (2, procs.SIGCONT), (1, procs.SIGCONT)])
        sent.clear()

        def gone(p, s):
            if p == 2:
                raise ProcessLookupError
            sent.append((p, s))
        with procs.frozen([1, 2], gone):
            pass
        self.assertEqual(sent, [(1, procs.SIGSTOP), (1, procs.SIGCONT)])

    def test_closing_the_knulli_way(self):
        sent, alive = [], {2: True, 3: True}
        procs.close({}, [1, 2, 3], kill=lambda p, s: sent.append((p, s)), alive=lambda p: alive.get(p, False), wait_s=0.05,
                    sleep=lambda s: None)
        self.assertEqual([s for s in sent if s[1] == procs.SIGTERM], [(3, procs.SIGTERM), (2, procs.SIGTERM)])   # deepest first
        self.assertIn((3, procs.SIGKILL), sent)                         # still there after the wait
        self.assertNotIn((1, procs.SIGTERM), sent)                      # the launcher ends with its game

    def test_an_ended_process_its_parent_has_not_collected_is_not_waited_for(self):
        """SP 4 2026-12-24: the Quit waited its whole 4 s for zombies."""
        proc = self.root / "proc"
        for pid, state in ((2, "Z"), (3, "S")):
            (proc / str(pid)).mkdir(parents=True)
            (proc / str(pid) / "stat").write_text(f"{pid} (a game) {state} 1 1 1 0")
        self.assertEqual([procs.runs(p, str(proc)) for p in (2, 3, 4)], [False, True, False])

    def test_ports_that_keep_menu_are_skipped(self):
        for text, skip in (('guide = tab\nstart = enter\n', True), ('guide = \\"\n', True), ('start = enter\nback = esc\n', False),
                           ('guide =\n', False), ('# guide = tab\n', False)):
            with self.subTest(text=text):
                gptk = self.root / "game.gptk"
                gptk.write_text(text)
                t = {1: (0, 1, LAUNCHER + ["-system", "ports"]), 2: (1, 2, ["/x/gptokeyb2", "Game", "-c", str(gptk)])}
                self.assertEqual(procs.skipped(t, [1, 2]), skip)
        self.assertFalse(procs.skipped({1: (0, 1, ["gptokeyb", "-1", "SlayTheSpire2"])}, [1]))


class Screen(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, d, True)
        self.path = d / "fb0"
        self.w, self.h, self.stride = 720, 480, 2880
        self.page0, self.page1 = bytes([10, 20, 30, 0]) * (self.w * self.h), bytes([200, 100, 50, 0]) * (self.w * self.h)
        self.path.write_bytes(self.page0 + self.page1)
        self.info = {"xres": 720, "yres": 480, "xv": 720, "yv": 960, "xo": 0, "yo": 480, "bpp": 32, "stride": 2880}

    def test_the_page_on_screen_is_put_back_exactly(self):
        s = screen.Screen(str(self.path), info=lambda: self.info)
        off = s.page_offset()
        self.assertEqual(off, 480 * 2880)                               # the game showed its second page
        saved = s.page(off)
        self.assertEqual(saved, self.page1)
        s.write(off, screen.backdrop(saved, self.stride, self.w, self.h))
        self.assertNotEqual(s.page(off), self.page1)
        s.write(off, saved)
        s.close()
        self.assertEqual(self.path.read_bytes(), self.page0 + self.page1)      # both pages exactly as they were

    def test_backdrop_dims_the_game_and_draws_the_panel(self):
        out = screen.backdrop(self.page1, self.stride, self.w, self.h)
        px = lambda x, y: tuple(out[y * self.stride + x * 4:y * self.stride + x * 4 + 3])     # noqa: E731
        self.assertEqual(px(10, 10), (26, 19, 18))                          # the panel (B, G, R)
        self.assertEqual(px(screen.PANEL_W, 5), (72, 62, 60))               # its edge
        self.assertEqual(px(600, 300), (int(200 * 0.53), int(100 * 0.53), int(50 * 0.53)))   # the game, dimmed, never blank
        self.assertEqual(len(out), len(self.page1))

    def test_paste(self):
        buf = bytearray(self.page0)
        piece = bytes([1, 2, 3, 255]) * 6
        screen.paste(buf, self.stride, 5, 7, 3, 2, piece)
        self.assertEqual(buf[7 * self.stride + 20:7 * self.stride + 32], bytes([1, 2, 3, 255]) * 3)
        self.assertEqual(buf[9 * self.stride + 20:9 * self.stride + 24], bytes([10, 20, 30, 0]))


if __name__ == "__main__":
    unittest.main()
