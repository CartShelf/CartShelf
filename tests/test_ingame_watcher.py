"""The in-game menu end to end on a PC with fakes (cartshelf/ingame/watcher.py, kit.py, draw.py): a fake /proc with a running game,
fb0 as a plain file (the game on its second page), a scripted pad, a fake drawing child, fake light / sound and RetroArch. The game is
always unfrozen and its page put back byte for byte; the gates (setting, no game, a port that keeps MENU, keys down, low memory);
the actions after unfreezing; the pre-drawn pieces and the full menu's drawing."""
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cartshelf.ingame import kit, menu as menu_mod, pad, procs, screen, watcher  # noqa: E402

W, H, STRIDE = 720, 480, 2880
INFO = {"xres": W, "yres": H, "xv": W, "yv": 960, "xo": 0, "yo": 480, "bpp": 32, "stride": STRIDE}
LAUNCHER = ["/usr/bin/python", "/usr/bin/emulatorlauncher"]


def fake_proc(root: Path, tree: dict):
    for pid, (ppid, start, argv) in tree.items():
        d = root / str(pid)
        d.mkdir(parents=True)
        (d / "stat").write_text(f"{pid} (x) S {ppid} " + " ".join(["0"] * 17) + f" {start} 0 0")
        (d / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")


GBA = {10: (1, 5, LAUNCHER + ["-system", "gba", "-rom", "/userdata/roms/gba/Kirby.gba"]),
       11: (10, 6, ["/usr/bin/retroarch", "-L", "mgba_libretro.so"])}


class FakePad:
    """Batches of (code, value) come one per wait(); keys_down() from `down`."""

    def __init__(self, batches=(), down=()):
        self.batches, self.down, self.grabbed, self.log = [list(b) for b in batches], set(down), False, []

    def wait(self, timeout):
        if self.batches:
            return True
        time.sleep(min(timeout or 0, 0.01))
        return False

    def events(self):
        batch = self.batches.pop(0) if self.batches else []
        if not batch:
            time.sleep(0.03)                       # an empty batch: a moment with no key
        now, wall = time.monotonic(), time.time()
        return [(now, wall, c, v) for c, v in batch]

    def keys_down(self):
        return set(self.down)

    def wait_all_up(self, timeout, step=0.02):
        self.log.append("all up")
        return True

    def take(self):
        assert not self.down, "never taken while a key is down"
        self.grabbed = True
        self.log.append("take")

    def release(self):
        self.grabbed = False
        self.log.append("release")


class FakeDrawer:
    def __init__(self, args):
        self.args, self.views, self.stopped, self._said = args, [], False, False

    def send(self, view):
        self.views.append(view)
        return True

    def lines(self):
        if self.views and not self._said:
            self._said = True
            return ["ready 900", "drawn 12"]
        return []

    def stop(self):
        self.stopped = True


class FakeLevels:
    def __init__(self):
        self.set_calls = []

    def read(self):
        return 40, 60

    def set(self, key, value):
        self.set_calls.append((key, value))


from tests.fake_retroarch import RealisticRA as FakeRA  # noqa: E402 - RetroArch 1.22.2's own way with commands (G3c)



def join_sleep_threads(limit: float = 5.0) -> None:
    """Waits for the sleep-wait threads (a second try starts a new one from the first)."""
    import threading
    end = time.monotonic() + limit
    while time.monotonic() < end:
        left = [t for t in threading.enumerate() if t.name == "sleep-wait" and t.is_alive()]
        if not left:
            return
        left[0].join(0.5)
    raise AssertionError("a sleep-wait thread is still running")

class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.tmp, True)
        self.data, self.proc = self.tmp / "data", self.tmp / "proc"
        self.data.mkdir()
        self.fb = self.tmp / "fb0"
        self.page0 = bytes([1, 2, 3, 0]) * (W * H)
        self.page1 = bytes([200, 150, 100, 0]) * (W * H)
        self.fb.write_bytes(self.page0 + self.page1)
        (self.tmp / "meminfo").write_text("MemTotal: 973000 kB\nMemAvailable:   340000 kB\n")
        self.sent, self.drawers, self.ra, self.levels, self.ran = [], [], FakeRA(), FakeLevels(), []

    def watcher(self, pad_, tree=GBA):
        import shutil
        shutil.rmtree(self.proc, True)                 # (a fresh fake /proc for each watcher)
        if tree:
            fake_proc(self.proc, tree)
        else:
            self.proc.mkdir(exist_ok=True)

        def drawer(args):
            d = FakeDrawer(args)
            self.drawers.append(d)
            return d
        return watcher.Watcher(self.data, pad=pad_, proc=str(self.proc), fb=str(self.fb), kill=lambda p, s: self.sent.append((p, s)),
                               levels=self.levels, drawer=drawer, ra=self.ra, run=lambda cmd: self.ran.append(cmd),
                               meminfo=str(self.tmp / "meminfo"), page_copy=str(self.tmp / "page.raw"), screen_info=INFO,
                               suspend_lock=str(self.tmp / "knulli-suspend.lock"), locks=str(self.tmp / "locks"),
                               slept=lambda: None, stats_paths=(str(self.tmp / "suspend_stats"),), swaps=str(self.tmp / "swaps"),
                               self_status=str(self.tmp / "status"), clear_refs=str(self.tmp / "clear_refs"))

    def suspending(self, on: bool = True) -> None:
        """A fake /proc/locks with (or without) knulli-suspend's flock on the fake lock file."""
        lock = self.tmp / "knulli-suspend.lock"
        lock.touch()
        st = os.stat(lock)
        dev = f"{os.major(st.st_dev):02x}:{os.minor(st.st_dev):02x}" if hasattr(os, "major") else "00:13"
        other = "1: POSIX  ADVISORY  WRITE 812 00:13:4242 0 EOF\n"
        mine = f"2: FLOCK  ADVISORY  WRITE 1234 {dev}:{st.st_ino} 0 EOF\n2: -> FLOCK  ADVISORY  WRITE 1240 {dev}:{st.st_ino} 0 EOF\n"
        (self.tmp / "locks").write_text(other + (mine if on else ""))


class Opening(Base):
    def test_a_tap_freezes_draws_and_gives_everything_back(self):
        p = FakePad([[(pad.DOWN, 1), (pad.DOWN, 0)], [(pad.B, 1)]])
        w = self.watcher(p)
        action = w.open(time.time())
        self.assertEqual(action, "resume")
        self.assertEqual(self.sent[:2], [(10, procs.SIGSTOP), (11, procs.SIGSTOP)])
        self.assertEqual(self.sent[2:], [(11, procs.SIGCONT), (10, procs.SIGCONT)])
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)          # both pages exactly as before
        self.assertEqual(p.log, ["take", "all up", "release"])                   # given back only when every key is up
        self.assertFalse(p.grabbed)
        d = self.drawers[0]
        self.assertTrue(d.stopped)
        self.assertIn("--offset", d.args)
        self.assertEqual(d.args[d.args.index("--offset") + 1], str(480 * STRIDE))   # the page on screen (the second)
        self.assertEqual(d.views[0]["rows"][0]["key"], "resume")
        self.assertEqual(d.views[-1]["sel"], 1)                                  # the cursor moved: drawn again
        self.assertEqual([n for n, _ in w.timings], ["first pixel", "full menu"])
        self.assertFalse((self.tmp / "page.raw").exists())

    def test_everything_comes_back_when_something_breaks(self):
        class Broken(FakePad):
            def events(self):
                raise RuntimeError("the pad broke")
        p = Broken([[(pad.A, 1)]])
        w = self.watcher(p)
        with self.assertRaises(RuntimeError):
            w.open(time.time())
        self.assertEqual([s for _, s in self.sent].count(procs.SIGCONT), 2)
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)
        self.assertFalse(p.grabbed)

    def test_the_gates(self):
        for why in ("off", "no game", "port keeps MENU", "key down", "low memory"):
            with self.subTest(why=why):
                self.tearDown_one()
                tree = dict(GBA)
                down = ()
                if why == "off":
                    (self.data / "config.json").write_text(json.dumps({"ingame_menu": False}))
                if why == "no game":
                    tree = {}
                if why == "port keeps MENU":
                    gptk = self.tmp / "isaac.gptk"
                    gptk.write_text("guide = tab\n")
                    tree = {10: (1, 5, LAUNCHER + ["-system", "ports", "-rom", "/r/Isaac.sh"]),
                            12: (10, 6, ["/x/gptokeyb", "isaac", "-c", str(gptk)])}
                if why == "key down":
                    down = (pad.MENU,)
                if why == "low memory":         # (under PAUSED_FLOOR_MB: the game is paused by default)
                    (self.tmp / "meminfo").write_text("MemAvailable:   39000 kB\n")
                p = FakePad([[(pad.B, 1)]], down=down)
                self.assertIsNone(self.watcher(p, tree).open(time.time()))
                self.assertEqual(self.sent, [])
                self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)

    def tearDown_one(self):
        import shutil
        shutil.rmtree(self.proc, True)
        for f in ("config.json",):
            (self.data / f).unlink(missing_ok=True)
        (self.tmp / "meminfo").write_text("MemAvailable:   340000 kB\n")
        (self.tmp / "swaps").unlink(missing_ok=True)
        self.sent.clear()

    def test_keys_inside_the_menu(self):
        # (no state yet: Load state is passed over, so three Downs (Save state, Rewind) reach Brightness)
        p = FakePad([[(pad.DOWN, 1)], [(pad.DOWN, 1)], [(pad.DOWN, 1)], [(pad.RIGHT, 1)],                         # Brightness 40 -> 45
                     [(pad.VOL_UP, 1)],                                                            # Vol: the sound
                     [(pad.MENU, 1), (pad.VOL_DOWN, 1)], [(pad.VOL_DOWN, 0), (pad.MENU, 0)],      # MENU + Vol: the light
                     [(pad.MENU, 1), (pad.START, 1)]])                                              # MENU + START: quit
        self.assertEqual(self.watcher(p).open(time.time()), "quit")
        self.assertEqual(self.levels.set_calls, [("brightness", 45), ("volume", 65), ("brightness", 40)])
        self.assertIn("QUIT", self.ra.sent)

    def test_left_right_on_another_tab_never_moves_a_slider(self):
        """Stage 3: the cursor stays on Brightness in the Menu tab, but on Achievements Left / Right are that tab's."""
        p = FakePad([[(pad.DOWN, 1)], [(pad.DOWN, 1)], [(pad.DOWN, 1)],                            # Menu: on Brightness
                     [(pad.R1, 1)], [(pad.RIGHT, 1)], [(pad.LEFT, 1)],                             # Achievements
                     [(pad.L1, 1)], [(pad.RIGHT, 1)],                                              # Menu again: the slider
                     [(pad.R1, 1)], [(pad.RIGHT, 1)],                                              # Achievements again
                     [(pad.R1, 1)], [(pad.RIGHT, 1)],                                              # Controls (2026-12-17)
                     [(pad.B, 1)]])
        self.assertEqual(self.watcher(p).open(time.time()), "resume")
        self.assertEqual(self.levels.set_calls, [("brightness", 45)])

    def test_the_pads_own_key_after_menu_is_never_a_key_held(self):
        """SP timing test, 2026-12-01, ingame.log: "tap: keys still down [354]: not a tap" after real taps. The kernel still shows
        354 down 0.1 s after the MENU release (the pad lets it go ~180 ms later): the gate must not count it."""
        from unittest import mock
        sys.path.insert(0, str(Path(__file__).resolve().parent))              # (found also when this module runs by itself)
        self.addCleanup(sys.path.remove, sys.path[0])
        import test_ingame_parts as tp
        rule = __import__("cartshelf.ingame.taps", fromlist=["TapRule"]).TapRule()
        for t, code, value in ((45.270, pad.MENU, 1), (45.430, pad.MENU, 0), (45.440, pad.AFTER_MENU, 1)):   # the real order
            rule.feed(t, code, value)
        self.assertTrue(rule.due(45.540))                                     # a tap ...
        with mock.patch("os.open", return_value=99):
            real = pad.Pad("/dev/input/event1", ioctl=tp.FakeIoctl(keys=[pad.AFTER_MENU]))
        w = self.watcher(real)
        self.assertIsNotNone(w.gates())                                       # ... and the menu opens (354 still "down")
        with mock.patch("os.open", return_value=99):
            held = pad.Pad("/dev/input/event1", ioctl=tp.FakeIoctl(keys=[pad.AFTER_MENU, pad.A]))
        import shutil
        shutil.rmtree(self.proc, True)
        self.assertIsNone(self.watcher(held).gates())                         # a real key held still stops it

    def test_a_menu_tap_resumes(self):
        p = FakePad([[(pad.MENU, 1)], [(pad.MENU, 0)]])
        self.assertEqual(self.watcher(p).open(time.time()), "resume")


SWAPS_HEAD = "Filename\t\t\t\tType\t\tSize\t\tUsed\t\tPriority\n"


def zram(size_mb, used_mb, name="/dev/zram0"):
    return f"{name}                              partition\t{size_mb * 1024}\t\t{used_mb * 1024}\t\t-2\n"


class MemoryGate(Base):
    """A big port 2026-12-07 (ingame.log 12:33:55-12:34:25, "tap: MemAvailable 68-69 MB < 80 MB: the menu stays shut").
    Pause game (the default; manager's OK after the SP install showed zram 759 of 767 MB used, so its credit was ~2 MB): the game is
    frozen before the menu builds anything, so MemAvailable alone at least PAUSED_FLOOR_MB, no zram credit. Keep running: a quarter
    of the free zram swap counts with MemAvailable (at most ZRAM_COUNT_MB), disk swap never, MemAvailable alone at least
    HARD_FLOOR_MB. Under FLOOR_MB an opening is lean."""

    def mem(self, avail_mb, swaps=""):
        (self.tmp / "meminfo").write_text(f"MemTotal: 973000 kB\nMemAvailable: {avail_mb * 1024} kB\n")
        (self.tmp / "swaps").write_text(SWAPS_HEAD + swaps)

    def keep_running(self):
        (self.data / "config.json").write_text(json.dumps({watcher.RUN_KEY: True}))

    def test_free_zram_is_read_and_disk_swap_never(self):
        p = self.tmp / "swaps"
        p.write_text(SWAPS_HEAD + zram(768, 200) + zram(64, 64, "/dev/zram1") + "/dev/mmcblk0p3 partition 1048576 0 -3\n"
                     + "a line that isn't one\n" + "/dev/zram2 partition x y -2\n")
        self.assertEqual(watcher.zram_free_mb(str(p)), 568)
        self.assertEqual(watcher.zram_mb(str(p)), (264, 832))                                  # (used, total): zram only
        self.assertEqual(watcher.zram_free_mb(str(self.tmp / "none")), 0)
        self.assertIsNone(watcher.zram_mb(str(self.tmp / "none")))
        (self.tmp / "meminfo").write_text("MemAvailable:   70656 kB\n")                     # 69 MB
        self.assertEqual(watcher.headroom(str(self.tmp / "meminfo"), str(p)), (69, 48))        # (568 / 4 = 142: at most 48)
        p.write_text(SWAPS_HEAD + zram(768, 728))
        self.assertEqual(watcher.headroom(str(self.tmp / "meminfo"), str(p)), (69, 10))
        (self.tmp / "meminfo").write_text("MemAvailable:   204800 kB\n")
        self.assertEqual(watcher.headroom(str(self.tmp / "meminfo"), str(p)), (200, 0))
        self.assertEqual(watcher.headroom(str(self.tmp / "none"), str(p)), (None, 0))
        p.write_text(SWAPS_HEAD + "/dev/mmcblk0p3 partition 1048576 0 -3\n")
        self.assertIsNone(watcher.zram_mb(str(p)))                                             # disk swap only: no zram

    def test_68_mb_with_full_zram_opens_lean_with_the_game_paused(self):
        """The SP after the zram install: zram 759 of 767 MB used, MemAvailable 68 MB. Paused, no zram credit is needed."""
        self.mem(68, zram(767, 759))
        (self.tmp / "status").write_text("Name:\tpython3\nVmPeak:\t   40000 kB\nVmHWM:\t   31744 kB\nVmRSS:\t   30720 kB\n")
        w = self.watcher(FakePad([[(pad.B, 1)]]))
        w.still = ("an older opening's", {"geo": "kept"})
        with self.assertLogs("cartshelf.ingame", "INFO") as logs:
            self.assertEqual(w.open(time.time()), "resume")
        text = "\n".join(logs.output)
        self.assertIn("tap: MemAvailable 68 MB >= 40 MB with the game paused (zram 759 of 767 MB used): opening (lean: nothing "
                      "kept after)", text)
        self.assertIn("memory: menu up: MemAvailable 68 MB (68 MB at the tap); this process VmHWM 31 MB, VmRSS 30 MB", text)
        self.assertIn("memory: menu closed: MemAvailable 68 MB (68 MB at the tap)", text)
        self.assertLess(text.index("memory: menu up"), text.index("menu: game given back"))
        self.assertEqual((self.tmp / "clear_refs").read_text(), "5")      # the peak counted from the tap
        self.assertTrue(w.lean)
        self.assertIsNone(w.still)
        self.assertEqual(self.sent[:2], [(10, procs.SIGSTOP), (11, procs.SIGSTOP)])
        self.assertEqual([s for _, s in self.sent].count(procs.SIGCONT), 2)
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)

    def test_the_paused_floor_is_40_mb_swap_or_not(self):
        for name, avail, swaps, opens, words in (
                ("39, no swap", 39, "", False, "tap: MemAvailable 39 MB < 40 MB with the game paused: the menu stays shut (the "
                                               "game needs it)"),
                ("39, empty zram", 39, zram(768, 0), False, "tap: MemAvailable 39 MB < 40 MB with the game paused (zram 0 of 768 "
                                                            "MB used): the menu stays shut"),
                ("40, no swap", 40, "", True, "tap: MemAvailable 40 MB >= 40 MB with the game paused: opening (lean"),
                ("79, disk swap", 79, "/dev/mmcblk0p3 partition 1048576 0 -3\n", True,
                 "tap: MemAvailable 79 MB >= 40 MB with the game paused: opening (lean")):
            with self.subTest(name):
                self.sent.clear()
                self.mem(avail, swaps)
                w = self.watcher(FakePad([[(pad.B, 1)]]))
                with self.assertLogs("cartshelf.ingame", "INFO") as logs:
                    self.assertEqual(w.open(time.time()), "resume" if opens else None)
                self.assertIn(words, "\n".join(logs.output))
                self.assertEqual([s for _, s in self.sent].count(procs.SIGSTOP), 2 if opens else 0)
                self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)

    def test_keep_running_opens_with_its_zram_and_keeps_nothing(self):
        self.keep_running()
        self.mem(69, zram(768, 300))
        w = self.watcher(FakePad([[(pad.B, 1)]]))
        w.still = ("an older opening's", {"geo": "kept"})
        with self.assertLogs("cartshelf.ingame", "INFO") as logs:
            self.assertEqual(w.open(time.time()), "resume")
        self.assertIn("tap: MemAvailable 69 MB + 48 MB of free zram swap counted >= 80 MB (Keep running) (zram 300 of 768 MB used): "
                      "opening (lean: nothing kept after)", "\n".join(logs.output))
        self.assertTrue(w.lean)
        self.assertTrue(w.run_now)
        self.assertIsNone(w.still)
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)
        self.assertEqual([s for _, s in self.sent].count(procs.SIGCONT), 2)      # (fb0: paused anyway, and given back)

    def test_keep_running_stays_shut_without_enough_zram_with_disk_swap_only_and_under_the_hard_floor(self):
        self.keep_running()
        for name, avail, swaps, words in (
                ("no swap", 69, "", "tap: MemAvailable 69 MB < 80 MB (Keep running): the menu stays shut (the game needs it)"),
                ("little zram", 69, zram(768, 728), "tap: MemAvailable 69 MB + 10 MB of free zram swap counted < 80 MB (Keep "
                                                    "running) (zram 728 of 768 MB used): the menu stays shut"),
                ("full zram", 68, zram(767, 759), "tap: MemAvailable 68 MB + 2 MB of free zram swap counted < 80 MB (Keep "
                                                          "running) (zram 759 of 767 MB used): the menu stays shut"),
                ("disk swap", 69, "/dev/mmcblk0p3 partition 1048576 0 -3\n", "tap: MemAvailable 69 MB < 80 MB (Keep running): the "
                                                                              "menu stays shut"),
                ("hard floor", 31, zram(768, 0), "tap: MemAvailable 31 MB < 32 MB (the least, swap or not; Keep running) (zram 0 of "
                                                 "768 MB used): the menu stays shut")):
            with self.subTest(name):
                self.sent.clear()
                self.mem(avail, swaps)
                with self.assertLogs("cartshelf.ingame", "WARNING") as logs:
                    self.assertIsNone(self.watcher(FakePad([[(pad.B, 1)]])).open(time.time()))
                self.assertIn(words, "\n".join(logs.output))
                self.assertEqual(self.sent, [])
                self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)

    def test_with_memory_to_spare_the_swaps_are_never_read(self):
        from unittest import mock
        with mock.patch.object(watcher, "zram_mb", side_effect=AssertionError("/proc/swaps read")):
            w = self.watcher(FakePad([[(pad.B, 1)]]))
            self.assertEqual(w.open(time.time()), "resume")
        self.assertFalse(w.lean)


class KitPath(Base):
    """Stage 2 (owner's pick D): with CartShelf's pre-drawn pieces the first frame IS the full menu; no drawing child."""

    def setUp(self):
        super().setUp()
        import pygame
        from cartshelf import art, menu_look
        pygame.init()
        art.reset_fonts()
        menu_look.clear()
        self.addCleanup(menu_look.clear)                # (run last: no font made here outlives pygame.quit)
        self.addCleanup(art.reset_fonts)
        self.addCleanup(pygame.quit)
        kit.prepare(self.data, "Kirby & The Amazing Mirror", "Game Boy Advance  ·  2 h played")

    def test_the_whole_menu_at_once(self):
        class Slow(FakeLevels):
            def read(self):
                time.sleep(0.05)                       # knulli-audio's ~70 ms on the SP
                return 35, 70
        self.levels = Slow()
        p = FakePad([[], [], [], [], [], [(pad.DOWN, 1)], [(pad.B, 1)]])
        w = self.watcher(p)
        self.assertEqual(w.open(time.time()), "resume")
        self.assertEqual(self.drawers, [])                                       # no pygame child
        names = [n for n, _ in w.timings]
        self.assertEqual(names, ["first pixel", "full menu"])
        self.assertLess(w.timings[1][1] - w.timings[0][1], 5)                    # the same frame
        self.assertEqual(w.known, (35, 70))                                      # the real levels came in while it was open
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)          # and the game's page is back exactly
        self.assertEqual(p.log, ["take", "all up", "release"])

    def test_the_kit_is_read_at_a_tap_and_let_go_after(self):
        """Owner: "Load on first tap": nothing read or held while the game plays; read when the menu opens, gone when it closes."""
        from unittest import mock
        reads = []
        real = kit.load_kit

        def counting(path):
            reads.append(path)
            return real(path)
        p = FakePad([[(pad.B, 1)]])
        w = self.watcher(p)
        with mock.patch.object(kit, "load_kit", counting):
            end = time.monotonic() + 0.1
            w.run(until=lambda: time.monotonic() > end)           # playing, no tap
            self.assertEqual(reads, [])
            p.batches = [[(pad.B, 1)]]
            w.open(time.time())
            self.assertEqual(sorted(Path(r).name for r in reads), [kit.BASE, kit.GAME_KIT])     # the pieces + this game's header
            p.batches = [[(pad.B, 1)]]
            w.open(time.time())
            self.assertEqual(len(reads), 4)                       # read again (from the page cache), not kept
        held = [k for k, v in vars(w).items() if isinstance(v, (dict, tuple)) and len(v) and isinstance(v, dict) and "hints" in v]
        self.assertEqual(held, [])

    def test_a_damaged_kit_falls_back_to_the_placeholder(self):
        (kit.folder(self.data) / kit.BASE).write_bytes(b"CSK1 broken")
        p = FakePad([[(pad.B, 1)]])
        w = self.watcher(p)
        self.assertEqual(w.open(time.time()), "resume")
        self.assertEqual(len(self.drawers), 1)                                   # the cold start draws it
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)


class TwoPointOne(Base):
    """Stage 2.1 (SP timing test + the owner's asks, 2026-12-01): held keys repeat; the slow reads happen in the tap's own 0.1 s
    wait; a timing line per phase."""

    def test_held_keys_keep_stepping_not_too_fast(self):
        """Owner: "can holding left or right on volume and brightness keep adjusting it? not too fast but keep doing in the
        direction held? Same for holding the volume rocker or menu+volume rocker"."""
        idle = [[] for _ in range(27)]                                   # ~0.8 s with the key held (an empty batch = 0.03 s)
        p = FakePad([[(pad.DOWN, 1)], [(pad.DOWN, 0)], [(pad.DOWN, 1)], [(pad.DOWN, 0)], [(pad.DOWN, 1)], [(pad.DOWN, 0)],
                     # (no state yet: Load is passed over; Rewind)
                     [(pad.RIGHT, 1)]] + idle + [[(pad.RIGHT, 0)]] + [[] for _ in range(10)] + [[(pad.B, 1)]])
        self.watcher(p).open(time.time())
        steps = [v for k, v in self.levels.set_calls if k == "brightness"]
        self.assertGreaterEqual(len(steps), 3)                            # at once, then every 0.15 s after 0.4 s
        self.assertLessEqual(len(steps), 6)                               # not too fast
        self.assertEqual(steps, sorted(steps))
        self.levels.set_calls.clear()
        import shutil
        shutil.rmtree(self.proc, True)
        p = FakePad([[(pad.MENU, 1), (pad.VOL_DOWN, 1)]] + idle + [[(pad.VOL_DOWN, 0), (pad.MENU, 0)]] + [[(pad.B, 1)]])
        self.watcher(p).open(time.time())
        light = [v for k, v in self.levels.set_calls if k == "brightness"]
        self.assertGreaterEqual(len(light), 3)                            # MENU + Vol held: the light keeps going down
        self.assertEqual(light, sorted(light, reverse=True))

    def test_a_tap_reads_ahead_in_its_own_wait_a_chord_never(self):
        from unittest import mock
        reads = []
        real = procs.table

        def counting(path):
            reads.append(path)
            return real(path)
        with mock.patch.object(procs, "table", counting), self.assertLogs("cartshelf.ingame", level="INFO") as logs:
            w = self.watcher(FakePad([[(pad.MENU, 1)], [(pad.MENU, 0)]]))
            opened = []
            real_open = w.open

            def open_once(tap_wall=None):
                w.pad = FakePad([[(pad.B, 1)]])
                opened.append(real_open(tap_wall))
            w.open = open_once
            end = time.monotonic() + 0.5
            w.run(until=lambda: time.monotonic() > end or opened)
        self.assertEqual(opened, ["resume"])
        self.assertEqual(len(reads), 1)                                   # read once, during the wait, and used at the opening
        self.assertTrue(any("gates+kit (prefetched)" in line for line in logs.output))
        self.assertTrue(any(line.split("timing: ", 1)[-1].startswith("decided") for line in logs.output if "timing: decided" in line))
        reads.clear()
        with mock.patch.object(procs, "table", counting):
            w2 = self.watcher(FakePad([[(pad.MENU, 1), (pad.START, 1)], [(pad.START, 0), (pad.MENU, 0)]]))
            w2.open = lambda tap_wall=None: None
            end = time.monotonic() + 0.4
            w2.run(until=lambda: time.monotonic() > end)
        self.assertEqual(reads, [])                                       # MENU + START: nothing read while the game plays
        self.assertIsNone(w2.prefetched)

    def test_the_watcher_starts_light(self):
        """Owner: "As little overhead as possible": waiting for a tap needs the tap rule and the pad only."""
        import subprocess
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import cartshelf.ingame.watcher as w; "
                "print(sorted(m for m in sys.modules if m.startswith('cartshelf')), w.kit is None, "
                "sorted(m for m in ('argparse', 'socket', 'dataclasses', 'logging', 'json', 'pathlib', 're', 'enum', 'signal') "
                "if m in sys.modules))")
        out = subprocess.run([sys.executable, "-S", "-c", code, str(Path(__file__).resolve().parent.parent)], capture_output=True,
                             text=True, timeout=60).stdout.strip()
        # (SP timing test: 15.8 MB idle; on the PC these imports were +7.4 MB of working set, now +1.8)
        self.assertIn("'cartshelf.ingame.pad', 'cartshelf.ingame.taps', 'cartshelf.ingame.watcher'] True []", out)

    def test_the_menus_modules_load_once_as_the_watcher_starts(self):
        """Owner 2026-12-04 ("Yes, load at game start"): main() loads them right after the start, before the wait for a tap (the
        game is still loading), logs how long it took, and leaves no thread behind. In-game menu Off: no watcher, nothing loaded."""
        import subprocess
        code = ("import sys, threading; sys.path.insert(0, sys.argv[1]); import cartshelf.ingame.watcher as w\n"
                "class P:\n    path = '/dev/input/fake'\n    def close(self): pass\n"
                "w.pad_mod.Pad = lambda device: P()\nw.parent_death_signal = lambda: False\n"
                "w.setting_on = lambda data: sys.argv[3] == 'on'\nseen = []\n"
                "w.Watcher.run = lambda self: seen.append((w.kit is not None, w.procs is not None, threading.active_count()))\n"
                "rc = w.main(['--data', sys.argv[2]])\n"
                "print(rc, seen, w.kit is not None)")
        repo = str(Path(__file__).resolve().parent.parent)
        for setting, want in (("on", "0 [(True, True, 1)] True"), ("off", "0 [] False")):
            log = self.data / "ingame.log"
            log.unlink(missing_ok=True)
            out = subprocess.run([sys.executable, "-S", "-c", code, repo, str(self.data), setting], capture_output=True, text=True,
                                 timeout=60)
            self.assertEqual(out.stdout.strip(), want, out.stderr[-2000:])
            text = log.read_text(encoding="utf-8") if log.exists() else ""
            if setting == "on":
                lines = text.splitlines()
                self.assertRegex(text, r"INFO menu modules loaded at the start in \d+ ms\n")
                self.assertLess(next(i for i, ln in enumerate(lines) if "watcher started" in ln),
                                next(i for i, ln in enumerate(lines) if "menu modules loaded" in ln))
            else:
                self.assertNotIn("menu modules", text)

    def test_a_failed_load_at_the_start_leaves_them_for_the_first_tap(self):
        from unittest import mock
        with mock.patch.object(watcher, "_lazy", side_effect=ImportError("no module named geom")), \
                mock.patch.object(watcher, "note") as note:
            watcher.load_at_start()
        note.assert_called_once_with("menu modules not loaded at the start (ImportError: no module named geom): loaded at the first tap")

    def test_the_first_opening_imports_only_what_it_needs(self):
        """2026-12-04: the game's first opening was decided 376 / 663 ms on the SP (later ones 100): the watcher's first imports
        and kit reads run inside the 0.1 s tap wait (prefetch). Those modules no longer pull in logging, pathlib, socket or
        dataclasses (+ inspect); the kit reads and the level card's file check use plain paths."""
        import subprocess
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import cartshelf.ingame.watcher as w; w._lazy(); "
                "w.kit.load_kit(w.kit.file(sys.argv[2], w.kit.BASE)); w.kit.load(w.kit.file(sys.argv[2], w.kit.GAME_KIT)); "
                "w.kit.game_info(sys.argv[2]); w.procs.table(sys.argv[2]); "
                "w.Watcher(sys.argv[2], layer_open=lambda: None).bar_possible(); "
                "print(sorted(m for m in ('logging', 'pathlib', 'socket', 'dataclasses', 'inspect', 'cartshelf.device') "
                "if m in sys.modules))")
        out = subprocess.run([sys.executable, "-S", "-c", code, str(Path(__file__).resolve().parent.parent), str(self.data)],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.strip(), "[]", out.stderr[-2000:])

    def test_blend_loads_with_the_menu_modules(self):
        """Still-part plan 2026-12-05, cut 1: blend (kit.put's mixing) loads with the other menu modules at the watcher's start, not
        at the first opening's still part (~45 ms on the SP); importing the watcher alone still doesn't load it."""
        import subprocess
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import cartshelf.ingame.watcher as w; "
                "before = 'cartshelf.ingame.blend' in sys.modules; w._lazy(); print(before, 'cartshelf.ingame.blend' in sys.modules)")
        out = subprocess.run([sys.executable, "-S", "-c", code, str(Path(__file__).resolve().parent.parent)],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(out.stdout.strip(), "False True", out.stderr[-2000:])

    def test_the_levels_are_made_beside_the_first_frame_and_a_slider_waits_for_them(self):
        """2026-12-04 (B): Levels (cartshelf.device's import + the settings read) is made in LevelsJob's thread, not on the main
        thread before the first frame. A slider moved meanwhile waits for that one: never lost, never a second one made."""
        import threading
        from unittest import mock
        made, go, fake, count = threading.Event(), threading.Event(), FakeLevels(), []

        def slow(data):
            count.append(data)
            made.set()
            go.wait(5)
            return fake
        w = watcher.Watcher(str(self.data))
        w._levels_lock = threading.Lock()
        with mock.patch.object(watcher, "Levels", slow):
            job = watcher.LevelsJob(w._levels_obj)
            self.assertTrue(made.wait(5))                    # being made in the job's thread; this thread goes on
            self.assertIsNone(job.take())
            t = threading.Thread(target=w._set, args=("volume", 30))
            t.start()
            time.sleep(0.1)
            self.assertEqual(fake.set_calls, [])             # the slider waits for the one being made
            go.set()
            t.join(5)
            self.assertTrue(job._done.wait(5))
        self.assertEqual(fake.set_calls, [("volume", 30)])
        self.assertEqual(job.take(), (40, 60))
        self.assertEqual(len(count), 1)

    def test_a_levels_object_that_cant_be_made_leaves_the_menu_working(self):
        from unittest import mock
        w = watcher.Watcher(str(self.data))
        with mock.patch.object(watcher, "Levels", side_effect=OSError("no device")), self.assertLogs("cartshelf.ingame", "WARNING"):
            job = watcher.LevelsJob(w._levels_obj)
            self.assertTrue(job._done.wait(5))
            w._set("volume", 30)                             # (nothing to set: logged, no exception)
        self.assertIsNone(job.take())

    def test_rows_and_menus_compare_and_print_as_before(self):
        a = menu_mod.Row("save", "Save state", "choice", 2, options=((1, "Slot 1"),))
        self.assertEqual(a, menu_mod.Row("save", "Save state", "choice", 2, options=((1, "Slot 1"),)))
        self.assertNotEqual(a, menu_mod.Row("save", "Save state", "choice", 3, options=((1, "Slot 1"),)))
        self.assertEqual(repr(menu_mod.Row("resume", "Resume")),
                         "Row(key='resume', label='Resume', kind='action', value=0, right='', help='', off=False, options=(), "
                         "help_key='')")
        m1, m2 = menu_mod.Menu([a]), menu_mod.Menu([a])
        self.assertEqual(m1, m2)
        m1.changed.append("volume")
        self.assertEqual(m2.changed, [])                     # (each menu its own list, as field(default_factory=list))
        self.assertNotEqual(m1, m2)
        with self.assertRaises(TypeError):
            hash(a)                                          # (unhashable, as a dataclass with eq)

    def test_the_setting_without_json(self):
        for text, on in (('{"ingame_menu": false}', False), ('{"a": 1,\n "ingame_menu" :  false }', False),
                         ('{"ingame_menu": true}', True), ('{"other": false}', True), ('{damaged', True), ('', True)):
            with self.subTest(text=text):
                (self.data / "config.json").write_text(text)
                self.assertEqual(watcher.setting_on(self.data), on)
                self.assertEqual(watcher.setting_on(str(self.data)), on)

    def test_start_and_end_lines_without_logging(self):
        logf = self.data / "ingame.log"
        old = watcher.LOG_FILE[0]
        self.addCleanup(lambda: watcher.LOG_FILE.__setitem__(0, old))
        watcher.LOG_FILE[0] = str(logf)
        watcher.note("watcher started (pid 1, pad /dev/input/event1)")
        self.assertRegex(logf.read_text(), r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d INFO watcher started")


class After(Base):
    def test_rewind_retroarch_menu_and_rewind_on(self):
        """Owner's pick A (2026-12-18): Rewind sends REWIND one a frame for the chosen seconds (Knulli's granularity 2: 30 a second);
        RetroArch menu sends MENU_TOGGLE; Rewind's "Off" row writes <system>.rewind=1 into knulli.conf for the next start."""
        from unittest import mock
        from cartshelf.ingame import retroarch
        cfg = self.tmp / "retroarchcustom.cfg"
        cfg.write_text('rewind_enable = "true"\nrewind_granularity = "2"\n')
        conf = self.tmp / "knulli.conf"
        conf.write_text("# Knulli\nglobal.ratio=auto\n")
        w = self.watcher(FakePad([]))
        w.conf_path = str(conf)
        args = {"system": "gba", "rom": "/userdata/roms/gba/Kirby.gba"}
        t = {}
        with mock.patch.object(retroarch, "config_paths", lambda argv: [str(cfg)]):
            self.ra.sent.clear()
            w.after("rewind", "retroarch", t, [], args, slot=5)
            w.rewinding.join(10)
            self.assertEqual(self.ra.sent.count("REWIND"), 150)
            self.assertEqual(set(self.ra.sent), {"REWIND"})
        self.ra.sent.clear()
        w.after("ra_menu", "retroarch", t, [], args)
        self.assertEqual(self.ra.sent, ["MENU_TOGGLE"])
        w.after("rewind_on", "retroarch", t, [], args)
        self.assertEqual(conf.read_text(), "# Knulli\nglobal.ratio=auto\ngba.rewind=1\n")
        self.assertIn("Rewind is on from this game's next start", self.ra.messages)
        w.after("rewind_on", "retroarch", t, [], {"system": "psx"})          # Knulli never rewinds PlayStation: nothing written
        self.assertNotIn("psx.rewind", conf.read_text())

    def test_rewind_stops_when_the_menu_opens_again(self):
        from cartshelf.ingame import retroarch
        ra = type("RA", (), {"sent": [], "command": lambda self, c: self.sent.append(c) or "", "wait": lambda self, s: None})()
        state = {"n": 0}

        def stop():
            state["n"] += 1
            return state["n"] > 20
        self.assertEqual(retroarch.rewind(ra, 300, stop=stop), 20)
        self.assertEqual(retroarch.rewind_steps(10, []), 600)              # no granularity line: one frame a step

    def test_save_and_load_go_to_retroarch_after_unfreezing(self):
        """Stage 2.1 (owner: choose the slot with Left / Right; "Newest slot"): RetroArch's own states, by slot, sent after the
        game runs again."""
        import shutil
        saves = self.tmp / "saves"
        (saves / "gba").mkdir(parents=True)

        def run(keys):
            shutil.rmtree(self.proc, True)
            fake_proc(self.proc, GBA)
            self.ra.sent.clear()
            w.pad = FakePad([[(k, 1)] for k in keys])
            w.open(time.time())
            self.assertEqual(self.sent[-1][1], procs.SIGCONT)
            return list(self.ra.sent)
        w = self.watcher(FakePad([]))
        w.saves = str(saves)
        self.ra.folder, self.ra.stem = str(saves / "gba"), "Kirby"          # (RetroArch as it really takes commands: G3c)
        from cartshelf.ingame import retroarch
        last = lambda cmds: (cmds.count("STATE_SLOT_PLUS"), cmds[-1])      # noqa: E731 - (the steps up, the save)
        with self.assertLogs("cartshelf.ingame", "INFO") as logs:
            self.assertEqual(last(run([pad.DOWN, pad.A])), (1, "SAVE_STATE"))          # no state yet: a new slot, 1
        self.assertIn("retroarch save slot 1: written", "\n".join(logs.output))
        self.assertEqual(self.ra.saved, [1])
        for n, age in ((1, 3600), (3, 60)):
            f = saves / "gba" / ("Kirby.state" + str(n))
            f.write_bytes(b"x")
            os.utime(f, (time.time() - age, time.time() - age))
        got = run([pad.DOWN, pad.A])                                                  # the newest slot, 3 (replaced)
        self.assertEqual(got, retroarch.save_to(3, top=3))
        self.assertEqual(self.ra.saved[-1], 3)
        self.assertEqual(last(run([pad.DOWN, pad.RIGHT, pad.A])), (4, "SAVE_STATE"))   # one Right: "New slot" (4)
        self.assertEqual(self.ra.saved[-1], 4)
        self.assertEqual(run([pad.DOWN, pad.LEFT, pad.LEFT, pad.A]), retroarch.save_to(1, top=4))   # an older slot, from 4
        self.assertEqual(self.ra.saved[-1], 1)                                        # (the old way wrote 5 here)
        self.assertEqual(run([pad.DOWN, pad.DOWN, pad.LEFT, pad.A]), ["LOAD_STATE_SLOT 1"])
        self.assertEqual(w.last_loaded, {"/userdata/roms/gba/Kirby.gba": 1})
        self.assertEqual(run([pad.DOWN, pad.DOWN, pad.A]), ["LOAD_STATE_SLOT 1"])    # Load starts on the slot loaded last
        self.assertEqual(self.ra.messages, [])                                        # every save where it was meant to go

    def save_world(self, ra_auto=True, config=None):
        """A GBA game with states 1 and 2, its RetroArch on slot 2 (as auto-index leaves it at the start), a watcher."""
        import shutil
        saves = self.tmp / "saves"
        (saves / "gba").mkdir(parents=True)
        for n in (1, 2):
            f = saves / "gba" / f"Kirby.state{n}"
            f.write_bytes(b"old %d" % n)
            os.utime(f, (time.time() - 600 + 60 * n, time.time() - 600 + 60 * n))      # (2 the newest)
        tree = dict(GBA)
        if config is not None:
            cfg = self.tmp / "retroarchcustom.cfg"
            cfg.write_text(config)
            tree[11] = (10, 6, ["/usr/bin/retroarch", "-L", "mgba_libretro.so", "--config", str(cfg)])
        self.ra = FakeRA(folder=str(saves / "gba"), stem="Kirby", slot=2, auto_index=ra_auto)
        w = self.watcher(FakePad([]), tree)
        w.saves = str(saves)

        def save(keys):
            shutil.rmtree(self.proc, True)
            fake_proc(self.proc, tree)
            w.pad = FakePad([[(k, 1)] for k in keys])
            return w.open(time.time())
        return w, saves, save

    def test_incremental_savestates_off_saves_into_the_slot_itself(self):
        """Knulli's "incremental savestates" off: savestate_auto_index false, so SAVE_STATE has no +1. Read from RetroArch's own
        --config file."""
        w, saves, save = self.save_world(ra_auto=False, config='video_driver = "gl"\nsavestate_auto_index = "false"\n')
        save([pad.DOWN, pad.LEFT, pad.A])                                             # Slot 1 (from the newest, 2)
        self.assertEqual(self.ra.saved, [1])
        self.assertEqual((saves / "gba" / "Kirby.state2").read_bytes(), b"old 2")     # the other slot untouched
        self.assertEqual(self.ra.sent.count("STATE_SLOT_PLUS"), 2)                   # from -1: up to 1 itself

    def test_a_save_that_missed_its_slot_is_said_in_the_game_and_on_the_next_menu(self):
        """(b): which state file really changed is checked; not the chosen one = a warning line, RetroArch's own on-screen message,
        and the next menu's first row says so once. Here RetroArch has auto-index off but its config can't be read (default on)."""
        from unittest import mock
        w, saves, save = self.save_world(ra_auto=False)
        with self.assertLogs("cartshelf.ingame", "WARNING") as logs:
            save([pad.DOWN, pad.LEFT, pad.A])                                         # Slot 1 chosen, RetroArch saves 0
        self.assertIn("retroarch save slot 1: RetroArch wrote slot 0 instead (incremental savestates on)", logs.output[0])
        self.assertEqual(self.ra.messages, ["Saved into slot 0, not slot 1"])
        rows = []
        real = menu_mod.rows
        with mock.patch.object(menu_mod, "rows", lambda *a, **k: rows.append(real(*a, **k)) or rows[-1]):
            save([pad.B])                                                             # the next opening
            save([pad.B])                                                             # and the one after
        self.assertEqual((rows[0][0].help_key, rows[0][0].help), ("save_moved", menu_mod.HELP["save_moved"]))
        self.assertEqual(rows[1][0].help_key, "")                                     # once
        self.assertEqual(menu_mod.Menu(rows[0]).view()["rows"][0]["help_key"], "save_moved")

    def test_a_save_with_no_file_at_all(self):
        w, saves, save = self.save_world()
        self.ra.folder = None                                                         # RetroArch writes nothing
        with self.assertLogs("cartshelf.ingame", "WARNING") as logs:
            save([pad.DOWN, pad.A])
        self.assertIn("retroarch save slot 2: no state file was written", logs.output[0])
        self.assertEqual(self.ra.messages, ["The save state may not have been written"])
        self.assertEqual(w.save_notice, {"/userdata/roms/gba/Kirby.gba": "save_missing"})

    def test_quitting_a_port_the_knulli_way_and_marking_it_for_the_loop(self):
        (self.data / "handoff").mkdir()
        (self.data / "handoff" / "playing").write_text("1\n")
        tree = {20: (1, 5, LAUNCHER + ["-system", "ports", "-rom", "/r/Papers.sh"]), 21: (20, 6, ["/bin/bash", "/r/Papers.sh"]),
                22: (21, 7, ["./PapersPlease"])}
        p = FakePad([[(pad.UP, 1)], [(pad.A, 1)], [(pad.A, 1)]])
        w = self.watcher(p, tree)
        import cartshelf.ingame.procs as pr
        real = pr.close
        closed = []
        pr.close = lambda t, tree_, **kw: closed.append(tree_)
        try:
            self.assertEqual(w.open(time.time()), "quit")
        finally:
            pr.close = real
        self.assertEqual(closed, [[20, 21, 22]])
        self.assertTrue((self.data / "handoff" / "exit-pressed").exists())      # comes back as a normal quit, no error
        self.assertEqual(self.ra.sent, [])

    def test_a_stop_signal_during_the_quit_s_close_sweep_waits_until_the_kill_9_is_sent(self):
        """G3 2026-12-04: the start loop's TERM to the watcher came in the middle of the close sweep (TERM, wait, kill -9), so
        SlayTheSpire2 (it ignores TERM) never got the kill -9 and stayed on with ppid 1. Now the signal waits for the sweep."""
        import cartshelf.ingame.procs as pr
        from cartshelf.ingame import watcher as wmod
        (self.data / "handoff").mkdir()
        (self.data / "handoff" / "playing").write_text("1\n")
        tree = {20: (1, 5, LAUNCHER + ["-system", "ports", "-rom", "/r/StS2.sh"]), 21: (20, 6, ["/bin/bash", "/r/StS2.sh"]),
                22: (21, 7, ["./SlayTheSpire2"])}
        steps = []

        def close(t, tree_, kill=None, **kw):
            steps.append("TERM")
            wmod.on_stop(15, None)                   # the loop's TERM arrives during the wait: no SystemExit here
            steps.append("kill -9")
        real = pr.close
        pr.close = close
        try:
            w = self.watcher(FakePad([[(pad.UP, 1)], [(pad.A, 1)], [(pad.A, 1)]]), tree)
            with self.assertRaises(SystemExit) as end:
                w.open(time.time())
        finally:
            pr.close = real
        self.assertEqual(end.exception.code, 0)
        self.assertEqual(steps, ["TERM", "kill -9"])                             # the sweep ran to its end first
        self.assertEqual(wmod.HOLD, {"on": False, "pending": False})
        with self.assertRaises(SystemExit):
            wmod.on_stop(15, None)                                               # any other time: the watcher ends at once
        pr.close = lambda t, tree_, **kw: steps.append("quiet")                 # no signal during the sweep: nothing raised
        try:
            w = self.watcher(FakePad([[(pad.UP, 1)], [(pad.A, 1)], [(pad.A, 1)]]), tree)
            self.assertEqual(w.open(time.time()), "quit")
        finally:
            pr.close = real
        self.assertEqual(steps[-1], "quiet")
        src = Path(wmod.__file__).read_text(encoding="utf-8")
        self.assertIn("_signal.signal(getattr(_signal, name), on_stop)", src)

    def test_no_sleep_while_hidden(self):
        """The stopgap (2026-12-03): no Sleep row, so nothing in the menu runs knulli-suspend with the game frozen."""
        from unittest import mock
        with mock.patch.object(menu_mod, "SLEEP", False):
            m = menu_mod.Menu(menu_mod.rows("port"))
            self.assertNotIn("sleep", [r.key for r in m.rows])
            p = FakePad([[(pad.UP, 1)], [(pad.UP, 1)], [(pad.UP, 1)], [(pad.A, 1)], [(pad.B, 1)]])
            self.assertEqual(self.watcher(p).open(time.time()), "resume")      # (Up x3: Quit game, RetroArch menu, Volume; A: nothing)
        self.assertEqual(self.ran, [])

    def test_sleep_closes_the_menu_and_runs_the_game_first(self):
        """The fix (2026-12-03): Sleep closes the menu (the game's page back, the pad given back), unfreezes every process of the
        game, then runs Knulli's suspend, as the power button during play. Before, it suspended with the game frozen: with a
        Weston port (StS2) the frozen seatd couldn't answer the kernel's console switch and the SP hung. RetroArch the same way."""
        from unittest import mock
        weston = {20: (1, 5, LAUNCHER + ["-system", "ports", "-rom", "/userdata/roms/ports/StS2.sh"]),
                  21: (20, 6, ["/bin/bash", "/userdata/roms/ports/StS2.sh"]), 22: (21, 7, ["seatd", "-g", "video"]),
                  23: (21, 8, ["weston", "--backend=fbdev"]), 24: (23, 9, ["./SlayTheSpire2"])}
        for name, tree in (("weston port", weston), ("retroarch", GBA)):
            with self.subTest(name), mock.patch.object(menu_mod, "SLEEP", True), mock.patch.object(watcher, "SLEEP_SETTLE_S", 0):
                self.fb.write_bytes(self.page0 + self.page1)
                events = []
                ups = 3 if name == "retroarch" else 2                         # Up from Resume: Quit game, (RetroArch menu), Sleep; A
                p = FakePad([[(pad.UP, 1)]] * ups + [[(pad.A, 1)]])
                w = self.watcher(p, tree)
                w.kill = lambda pid, sig: events.append(("signal", pid, sig))
                w._run = lambda cmd: events.append(("run", tuple(cmd)))
                real_release = p.release
                p.release = lambda: (events.append(("release",)), real_release())
                self.assertEqual(w.open(time.time()), "sleep")
                self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)          # the game's page is back, no menu left
                self.assertFalse(p.grabbed)
                stops = [e[1] for e in events if e[0] == "signal" and e[2] == procs.SIGSTOP]
                conts = [i for i, e in enumerate(events) if e[0] == "signal" and e[2] == procs.SIGCONT]
                self.assertEqual(stops, sorted(tree))                                    # parents first
                self.assertEqual([events[i][1] for i in conts], sorted(tree, reverse=True))   # deepest first
                run = events.index(("run", tuple(watcher.SLEEP_CMD)))
                self.assertEqual(run, len(events) - 1)                                   # the suspend comes last ...
                self.assertLess(max(conts), run)                                         # ... after the game runs again
                self.assertLess(events.index(("release",)), min(conts))                  # (the pad was given back first)

    def test_a_suspend_from_outside_closes_the_menu_and_runs_the_game(self):
        """Fix 2026-12-03: a power press, a lid close or Knulli's idle suspend while the menu is open (the game frozen, the pad
        taken, so idlewatcher sees no key) runs knulli-suspend. Its lock shows in /proc/locks; the menu then closes at once and
        the whole game runs again, so the kernel's console switch is answered and the SP sleeps normally (no hang in a Weston
        port). The menu's own Sleep isn't run: the suspend is already under way."""
        tree = {20: (1, 5, LAUNCHER + ["-system", "ports", "-rom", "/r/StS2.sh"]), 21: (20, 6, ["seatd"]), 22: (20, 7, ["weston"]),
                23: (22, 8, ["./SlayTheSpire2"])}

        class Late(FakePad):
            def __init__(self, at, fire):
                super().__init__([[] for _ in range(40)])
                self.n, self.at, self.fire = 0, at, fire

            def wait(self, timeout):
                self.n += 1
                if self.n == self.at:
                    self.fire()                    # the power key, a few passes after the menu opened
                return super().wait(timeout)
        self.suspending(False)
        p = Late(4, self.suspending)
        w = self.watcher(p, tree)
        self.assertEqual(w.open(time.time()), "resume")
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)           # the game's page back
        self.assertFalse(p.grabbed)
        self.assertEqual([pid for pid, s in self.sent if s == procs.SIGCONT], [23, 22, 21, 20])
        self.assertEqual(self.ran, [])
        self.assertLess(p.n, 12)                                                  # at once, not at the end of the batches

    def test_no_suspend_no_closing(self):
        self.suspending(False)
        self.assertFalse(watcher.suspend_started(str(self.tmp / "knulli-suspend.lock"), str(self.tmp / "locks")))
        p = FakePad([[] for _ in range(5)] + [[(pad.B, 1)]])
        self.assertEqual(self.watcher(p).open(time.time()), "resume")
        self.assertEqual(p.batches, [])                                           # it stayed open until B
        self.assertFalse(watcher.suspend_started(str(self.tmp / "missing.lock"), str(self.tmp / "locks")))   # no lock file yet
        self.suspending(True)
        self.assertTrue(watcher.suspend_started(str(self.tmp / "knulli-suspend.lock"), str(self.tmp / "locks")))
        self.assertFalse(watcher.suspend_started(str(self.tmp / "knulli-suspend.lock"), str(self.tmp / "no-locks")))

    def test_sleep_unfreezes_anything_still_stopped_and_logs_the_wake(self):
        from unittest import mock
        tree = {20: (1, 5, LAUNCHER + ["-system", "ports", "-rom", "/r/StS2.sh"]), 21: (20, 6, ["seatd"]), 22: (20, 7, ["weston"])}
        w = self.watcher(FakePad(), tree)
        stat = self.proc / "22" / "stat"
        stat.write_text(stat.read_text().replace(" S ", " T "))                       # (stopped by something else)
        events = []

        class Child:
            def wait(self, timeout=None):
                events.append(("waited",))
                return 0
        w.kill = lambda pid, sig: events.append(("signal", pid, sig))
        w._run = lambda cmd: (events.append(("run", tuple(cmd))), Child())[1]
        with mock.patch.object(watcher, "SLEEP_SETTLE_S", 0), mock.patch.object(watcher, "IO_POLL_S", 0):
            w.sleep([20, 21, 22])
        join_sleep_threads()
        self.assertEqual(events, [("signal", 22, procs.SIGCONT), ("run", tuple(watcher.SYNC_CMD)), ("waited",),
                                  ("run", tuple(watcher.SLEEP_CMD)), ("waited",)])
        self.assertEqual(procs.still_stopped([20, 21, 22, 99], str(self.proc)), [22])   # (gone: not stopped)

    # -- fix 2026-12-03b: the SP test's refused sleep in RetroArch (its overdue autosave stuck in a FUSE write at the freeze) --------

    def sleep_rig(self, slept, stats_after=None, tree=None):
        """A watcher whose knulli-suspend is a fake: each run appends to `runs`, its wait() moves the sleep clock by the next value
        of `slept` and (when given) writes `stats_after` into the fake suspend_stats."""
        tree = tree or {20: (1, 5, LAUNCHER + ["-system", "gba", "-rom", "/r/a.gba"]), 21: (20, 6, ["retroarch"])}
        w = self.watcher(FakePad(), tree)
        clock, steps, runs = [100.0], list(slept), []
        stats = self.tmp / "suspend_stats"

        class Child:
            def __init__(self, cmd):
                self.cmd = cmd

            def wait(self, timeout=None):
                if self.cmd == watcher.SLEEP_CMD:
                    clock[0] += steps.pop(0)
                    if stats_after is not None:
                        stats.write_text(stats_after)
                return 0
        w._run = lambda cmd: (runs.append(tuple(cmd)), Child(list(cmd)))[1]
        w.slept = lambda: clock[0]
        return w, runs

    def run_sleep(self, w, pids=(20, 21)):
        from unittest import mock
        with mock.patch.object(watcher, "SLEEP_SETTLE_S", 0), mock.patch.object(watcher, "IO_POLL_S", 0), \
                self.assertLogs("cartshelf.ingame", level="INFO") as logs:
            w.sleep(list(pids))
            join_sleep_threads()
        return "\n".join(logs.output)

    STATS_BEFORE = "success: 3\nfail: 0\nfailed_freeze: 0\nfailed_prepare: 0\nfailures:\n  last_failed_dev:\t\n\t\t\t\n"
    STATS_REFUSED = ("success: 3\nfail: 1\nfailed_freeze: 1\nfailed_prepare: 0\nfailures:\n  last_failed_dev:\t\n\t\t\t\n"
                     "  last_failed_errno:\t-16\n\t\t\t0\n  last_failed_step:\tfreeze\n\t\t\t\n")

    def test_a_real_sleep_is_logged_as_awake(self):
        w, runs = self.sleep_rig([42.0])
        out = self.run_sleep(w)
        self.assertEqual(runs, [tuple(watcher.SYNC_CMD), tuple(watcher.SLEEP_CMD)])     # sync first, then the suspend
        self.assertIn("awake (asleep 42 s)", out)
        self.assertNotIn("refused", out)

    def test_a_refused_sleep_is_logged_and_tried_once_more(self):
        """The SP test's step 3: knulli-suspend returned 0 after 20 s but the SP never slept (Freezing of tasks failed). The log
        says so with the kernel's own counters, and one more try follows after the same settle; it sleeps."""
        (self.tmp / "suspend_stats").write_text(self.STATS_BEFORE)
        w, runs = self.sleep_rig([0.0, 30.0], stats_after=self.STATS_REFUSED)
        out = self.run_sleep(w)
        self.assertIn("sleep refused by the kernel (fail +1, failed_freeze +1; last step freeze, errno -16)", out)
        self.assertIn("one more try", out)
        self.assertIn("awake (asleep 30 s)", out)
        self.assertEqual(runs, [tuple(watcher.SYNC_CMD), tuple(watcher.SLEEP_CMD)] * 2)   # each try: sync, then the suspend

    def test_only_one_more_try(self):
        (self.tmp / "suspend_stats").write_text(self.STATS_BEFORE)
        w, runs = self.sleep_rig([0.0, 0.0, 0.0], stats_after=self.STATS_REFUSED)
        out = self.run_sleep(w)
        self.assertEqual(runs.count(tuple(watcher.SLEEP_CMD)), 1 + watcher.SLEEP_RETRIES)
        self.assertEqual(out.count("sleep refused by the kernel"), 1 + watcher.SLEEP_RETRIES)

    def test_no_second_try_when_the_kernel_counted_no_failure(self):
        """knulli-suspend itself chose not to suspend (the counters can be read and didn't move): trying again would do the same."""
        (self.tmp / "suspend_stats").write_text(self.STATS_BEFORE)
        w, runs = self.sleep_rig([0.0, 30.0], stats_after=self.STATS_BEFORE)
        out = self.run_sleep(w)
        self.assertIn("sleep refused by the kernel (no failure counted by the kernel)", out)
        self.assertNotIn("one more try", out)
        self.assertEqual(runs.count(tuple(watcher.SLEEP_CMD)), 1)

    def test_unreadable_counters_still_get_one_more_try(self):
        w, runs = self.sleep_rig([0.0, 30.0])                       # (no suspend_stats file: 4.9 without debugfs)
        out = self.run_sleep(w)
        self.assertIn("sleep refused by the kernel (the kernel's suspend_stats can't be read)", out)
        self.assertIn("awake (asleep 30 s)", out)

    def test_no_second_try_when_the_game_is_gone_or_frozen_again(self):
        words = {"gone": "the game has ended", "frozen": "the game is frozen", "open": "the menu is open again (Keep running)"}
        for change in ("gone", "frozen", "open"):           # ("open": Keep running opens the menu without freezing the game)
            with self.subTest(change):
                (self.tmp / "suspend_stats").write_text(self.STATS_BEFORE)
                w, runs = self.sleep_rig([0.0, 30.0], stats_after=self.STATS_REFUSED)
                real = w._run

                def run(cmd, real=real, change=change, w=w):
                    child = real(cmd)
                    if list(cmd) == watcher.SLEEP_CMD:          # while the first suspend runs: the game ends / the menu opens
                        import shutil
                        if change == "open":
                            w.menu_open = True
                        for pid in ("20", "21") if change != "open" else ():
                            if change == "gone":
                                shutil.rmtree(self.proc / pid)
                            else:
                                s = self.proc / pid / "stat"
                                s.write_text(s.read_text().replace(" S ", " T "))
                    return child
                w._run = run
                out = self.run_sleep(w)
                self.assertIn("no second try: " + words[change], out)
                self.assertEqual(runs.count(tuple(watcher.SLEEP_CMD)), 1)

    def test_not_started_while_another_suspend_runs(self):
        self.suspending(True)
        w, runs = self.sleep_rig([30.0])
        out = self.run_sleep(w)
        self.assertIn("a suspend is already under way", out)
        self.assertNotIn(tuple(watcher.SLEEP_CMD), runs)

    def test_the_suspend_waits_until_the_game_is_off_the_disk(self):
        """A process of the game in state D (waiting on the disk: the autosave's FUSE write) holds the suspend back until it's done;
        sync runs after that."""
        from unittest import mock
        w, runs = self.sleep_rig([30.0])
        stat = self.proc / "21" / "stat"
        stat.write_text(stat.read_text().replace(" S ", " D "))
        polls = []

        def fake_sleep(s):
            polls.append(s)
            if len(polls) == 4:                                    # the write ends a few polls later
                stat.write_text(stat.read_text().replace(" D ", " S "))
        with mock.patch.object(watcher.time, "sleep", fake_sleep):
            out = self.run_sleep(w)
        self.assertGreaterEqual(len(polls), 5)                     # settle + 3 busy polls + 1 clean poll (two clean reads)
        self.assertEqual(runs, [tuple(watcher.SYNC_CMD), tuple(watcher.SLEEP_CMD)])
        self.assertNotIn("still wait on the disk", out)
        # stuck for good: it gives up after SLEEP_IO_WAIT_S, says so, and sleeps anyway
        w2, runs2 = self.sleep_rig([30.0])
        stat2 = self.proc / "21" / "stat"
        stat2.write_text(stat2.read_text().replace(" S ", " D "))
        with mock.patch.object(watcher, "SLEEP_IO_WAIT_S", 0):
            out = self.run_sleep(w2)
        self.assertIn("1 of the game's processes still wait on the disk: suspending anyway", out)
        self.assertEqual(runs2, [tuple(watcher.SYNC_CMD), tuple(watcher.SLEEP_CMD)])

    def test_suspend_stats_both_layouts(self):
        f = self.tmp / "stats-file"
        f.write_text(self.STATS_REFUSED)
        got = watcher.suspend_stats((str(self.tmp / "missing"), str(f)))
        self.assertEqual((got["fail"], got["failed_freeze"], got["last_failed_step"], got["last_failed_errno"]), ("1", "1", "freeze", "-16"))
        self.assertEqual(got["last_failed_dev"], "")
        d = self.tmp / "stats-dir"
        d.mkdir()
        for k, v in (("success", "3\n"), ("fail", "2\n"), ("last_failed_step", "freeze\n")):
            (d / k).write_text(v)
        self.assertEqual(watcher.suspend_stats((str(d), str(f))), {"success": "3", "fail": "2", "last_failed_step": "freeze"})
        self.assertEqual(watcher.suspend_stats((str(self.tmp / "missing"),)), {})
        self.assertEqual(watcher.refusal({}, {"fail": "1"})[0], None)
        s = watcher.slept_so_far()
        self.assertTrue(s is None or s > -0.01)                 # (two clocks read one after the other: up to a microsecond under 0)


class Waiting(Base):
    def test_a_tap_opens_a_hold_never(self):
        opened = []
        p = FakePad([[(pad.MENU, 1)], [(pad.MENU, 0)]])
        w = self.watcher(p)
        w.open = lambda tap_wall=None: opened.append(tap_wall)
        end = time.monotonic() + 0.4
        w.run(until=lambda: time.monotonic() > end)
        self.assertEqual(len(opened), 1)
        p2 = FakePad([[(pad.MENU, 1)]] + [[] for _ in range(1)])
        w2 = self.watcher(p2, tree={})
        w2.open = lambda tap_wall=None: opened.append(tap_wall)
        end = time.monotonic() + 0.3
        w2.run(until=lambda: time.monotonic() > end)
        self.assertEqual(len(opened), 1)                                        # still held: nothing

    def test_no_wake_ups_while_the_game_plays(self):
        """Owner: "As little overhead as possible": with no key the watcher sleeps in select() with no timeout."""
        class Counting(FakePad):
            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                self.timeouts = []

            def wait(self, timeout):
                self.timeouts.append(timeout)
                return super().wait(timeout)
        p = Counting([[(pad.MENU, 1)], [(pad.MENU, 0)]])
        w = self.watcher(p)
        w.open = lambda tap_wall=None: None
        end = time.monotonic() + 0.3
        w.run(until=lambda: time.monotonic() > end)
        self.assertIsNone(p.timeouts[0])                         # idle: blocked on the pad, nothing else
        self.assertTrue(any(t is not None and t <= 0.11 for t in p.timeouts))   # only to decide a tap, 0.1 s after a release
        self.assertIn(watcher.parent_death_signal(), (True, False))              # (never raises, also off Linux)

    def test_setting(self):
        self.assertTrue(watcher.setting_on(self.data))
        (self.data / "config.json").write_text(json.dumps({"ingame_menu": False}))
        self.assertFalse(watcher.setting_on(self.data))
        (self.data / "config.json").write_text("{damaged")
        self.assertTrue(watcher.setting_on(self.data))


class FirstFrame(Base):
    def test_the_game_shows_behind_the_placeholder(self):
        pieces = {"logo": (4, 2, bytes([9, 9, 9, 255]) * 8), "spin0": (kit.SPIN, kit.SPIN, bytes([7, 7, 7, 255]) * kit.SPIN ** 2)}
        buf = watcher.first_frame(self.page1, INFO, pieces, 7)
        px = lambda x, y: tuple(buf[y * STRIDE + x * 4:y * STRIDE + x * 4 + 3])     # noqa: E731
        self.assertEqual(px(600, 300), (106, 79, 53))                            # the game, dimmed: never blank
        from cartshelf.ingame import geom
        self.assertEqual(px(geom.LOGO_XY[0] + 1, geom.LOGO_XY[1] + 1), (9, 9, 9))    # the logo (pick A: smaller, higher)
        sx, sy = kit.spinner_at(rows=7)
        self.assertEqual(px(sx + 1, sy + 1), (7, 7, 7))
        self.assertEqual(px(300, 400), tuple(screen.bgrx(screen.PANEL)[:3]))   # the panel

    def test_animations_off_a_still_loading_line(self):
        """CartShelf's one Animations setting Off (owner 2026-12-02): the placeholder's spinner is still words, and never turns."""
        still = (80, 20, bytes([5, 6, 7, 255]) * 80 * 20)
        pieces = {"spin0": (kit.SPIN, kit.SPIN, bytes([7, 7, 7, 255]) * kit.SPIN ** 2), "loading": still}
        buf = watcher.first_frame(self.page1, INFO, pieces, 7, animate=False)
        sx, sy = kit.spinner_at(rows=7)
        x, y = sx + kit.SPIN // 2 - 40, sy + kit.SPIN // 2 - 10
        self.assertEqual(tuple(buf[(y + 1) * STRIDE + (x + 1) * 4:(y + 1) * STRIDE + (x + 1) * 4 + 3]), (5, 6, 7))
        self.assertNotIn(bytes([7, 7, 7, 255]) * 4, bytes(buf))                  # no spinner frame
        on = watcher.first_frame(self.page1, INFO, pieces, 7)                      # On: the spinner as before
        self.assertEqual(tuple(on[(sy + 1) * STRIDE + (sx + 1) * 4:(sy + 1) * STRIDE + (sx + 1) * 4 + 3]), (7, 7, 7))

    def test_animations_off_the_placeholder_never_turns(self):
        import pygame
        from cartshelf import art, menu_look
        pygame.init()
        art.reset_fonts()
        menu_look.clear()
        self.addCleanup(menu_look.clear)
        self.addCleanup(art.reset_fonts)
        self.addCleanup(pygame.quit)
        kit.prepare(self.data, "Kirby", "", {"key": "gba:Kirby.gba", "animate": False})
        pieces, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
        self.assertIn("loading", pieces)
        broken = {k: v for k, v in pieces.items() if k != "hints"}                # no full menu: the placeholder + cold start
        writes = []
        real = screen.Screen.write

        def write(self_, off, data):
            writes.append(len(data))
            return real(self_, off, data)
        from unittest import mock
        with mock.patch.object(kit, "load_kit", return_value=(broken, meta)), mock.patch.object(screen.Screen, "write", write):
            p = FakePad([[] for _ in range(12)] + [[(pad.B, 1)]])              # ~0.4 s: several spinner turns when On
            self.assertEqual(self.watcher(p).open(time.time()), "resume")
        self.assertEqual([n for n in writes if n < W * H * 4], [])               # only whole pages: no spinner pieces written
        self.assertEqual(self.fb.read_bytes(), self.page0 + self.page1)


class Pieces(unittest.TestCase):
    def setUp(self):
        import pygame
        from cartshelf import art, menu_look
        pygame.init()
        art.reset_fonts()                       # (fonts made before another test's pygame.quit are dead)
        menu_look.clear()
        self.addCleanup(menu_look.clear)        # (run last: no font made here outlives pygame.quit)
        self.addCleanup(art.reset_fonts)
        self.addCleanup(pygame.quit)
        self.data = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.data, True)

    def test_prepared_once_read_without_pygame(self):
        kit.prepare(self.data, "The Minish Cap", "Game Boy Advance  ·  3 h 05 min played")
        got, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
        self.assertLessEqual({"logo", "resume", "tag"} | {f"spin{i}" for i in range(kit.SPIN_FRAMES)}, set(got))   # the placeholder
        self.assertTrue(kit.has_menu(got, meta))                                                                   # the full menu
        for kind, keys in kit.KINDS.items():
            for key in keys:
                self.assertIn(f"row_on_{kind}_{key}", got)
                self.assertIn(f"row_off_{key}", got)
        from cartshelf.ingame import blend
        for name, (w, h, data) in got.items():
            if name.startswith(("c_", "p_", "bat_", "ach_", "ctl_dev", "ctl_scope", "ctl_reset", "ctl_h_", "help_", "tabbar4_", "tabbar5_")) or name in ("tag", "ctl_own"):   # over the game / the tab's one-liners
                self.assertTrue(blend.is_see(data), name)
            else:
                self.assertEqual(len(data), w * h * 4, name)          # the plain look: everything else flat
        size = (kit.folder(self.data) / kit.BASE).stat().st_size
        self.assertLess(size, 2_500_000)                                     # what the watcher holds while a game runs
        self.assertEqual(kit.game_info(self.data)["title"], "The Minish Cap")
        self.assertIn("header", kit.load(kit.folder(self.data) / kit.GAME_KIT))
        before = (kit.folder(self.data) / kit.BASE).stat().st_mtime_ns
        kit.prepare(self.data, "Forager", "Ports")
        self.assertEqual((kit.folder(self.data) / kit.BASE).stat().st_mtime_ns, before)      # not drawn again
        self.assertEqual(kit.game_info(self.data)["title"], "Forager")

    def test_drawn_again_when_the_rows_or_words_change(self):
        """A kit drawn for other rows or words (an install that shows / hides Sleep, a reworded help line) is drawn again before
        the next game, and the watcher never uses it meanwhile (each row's colour comes from its place)."""
        from unittest import mock
        kit.prepare(self.data, "Forager", "Ports")
        pieces, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
        self.assertEqual(meta["words"], kit.menu_words())
        self.assertTrue(kit.has_menu(pieces, meta))
        old = dict(meta, words={**meta["words"], "rows": {"other": ["resume", "brightness", "volume", "sleep", "quit"]}})
        self.assertFalse(kit.has_menu(pieces, old))                             # (the slower fallback draws it instead)
        kit.write(kit.folder(self.data) / kit.BASE, pieces, old)
        with mock.patch.object(kit, "draw_menu_pieces", wraps=kit.draw_menu_pieces) as drawn:
            kit.prepare(self.data, "Forager", "Ports")
        self.assertEqual(drawn.call_count, 1)
        self.assertEqual(kit.load_kit(kit.folder(self.data) / kit.BASE)[1]["words"], kit.menu_words())
        for kind, keys in kit.KINDS.items():
            self.assertEqual(list(keys), [r.key for r in menu_mod.rows("retroarch" if kind == "retroarch" else "port")])

    def test_the_kits_menu_looks_like_the_pygame_one(self):
        """The watcher's menu from the pieces (no pygame) against draw.compose's (pygame, menu_look): nearly every pixel the same."""
        import pygame
        from cartshelf.ingame import draw
        kit.prepare(self.data, "The Minish Cap", "Game Boy Advance  ·  3 h 05 min played")
        pieces, meta = kit.load_kit(kit.folder(self.data) / kit.BASE)
        header = kit.load(kit.folder(self.data) / kit.GAME_KIT)["header"]
        page = bytes([200, 150, 100, 0]) * (W * H)
        info = {"stride": STRIDE, "xres": W, "yres": H}
        for kind, age, sel, armed in (("retroarch", "12 min ago", 1, False), ("retroarch", "None yet", 3, False),
                                      ("port", "None yet", -1, True), ("port", "None yet", -1, None), ("retroarch", "Just now", 2, False)):
            with self.subTest(kind=kind, sel=sel):
                slots = [(1, time.time() - 12 * 60), (3, time.time() - 30)] if age != "None yet" else []
                m = menu_mod.Menu(menu_mod.rows(kind, slots, 40, 65, now=time.time()))
                m.sel, m.armed = sel % len(m.rows), bool(armed)
                if armed is None:
                    self.assertTrue(m.show_closing())
                if armed:
                    m.rows[m.sel].right = menu_mod.AGAIN
                ours = kit.compose(kit.frame_base(page, info, pieces, header), STRIDE, m.view(), kind, pieces, meta)
                theirs = draw.bgrx(draw.compose(draw._surface_from(page, W, H, STRIDE),
                                                {**m.view(), "title": "The Minish Cap",
                                                 "info": "Game Boy Advance  ·  3 h 05 min played"}))
                differ = sum(1 for i in range(0, len(ours), 4) if abs(ours[i] - theirs[i]) + abs(ours[i + 1] - theirs[i + 1])
                             + abs(ours[i + 2] - theirs[i + 2]) > 24)
                self.assertLess(differ, W * H // 400, f"{differ} pixels differ")     # < 0.25 %: the bars' round ends, kerning

    def test_damaged_or_old_kits_mean_a_plainer_frame(self):
        path = kit.folder(self.data) / kit.BASE
        path.parent.mkdir(parents=True)
        for raw in (b"", b"XXXX", b"CSK1\x05\x00\x00\x00{bad}", kit.MAGIC + b"\x0f\x00\x00\x00" + b'{"_version": 0}'):
            path.write_bytes(raw)
            self.assertEqual(kit.load(path), {})


class FullMenu(unittest.TestCase):
    def test_the_drawing_child_draws_the_menu_into_the_page_on_screen(self):
        from cartshelf.ingame import draw
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        page1 = bytes([200, 150, 100, 0]) * (W * H)
        fb, page = tmp / "fb0", tmp / "page.raw"
        fb.write_bytes(bytes(W * H * 4) + page1)
        page.write_bytes(page1)
        m = menu_mod.Menu(menu_mod.rows("retroarch", [(1, time.time() - 12 * 60)], 40, 60, now=time.time()))
        view = {**m.view(), "title": "The Minish Cap", "info": "Game Boy Advance  ·  paused"}
        out = io.StringIO()
        draw.main(["--page", str(page), "--fb", str(fb), "--offset", str(480 * STRIDE)], stdin=io.StringIO(json.dumps(view) + "\n"),
                  stdout=out)
        said = out.getvalue().split("\n")
        self.assertTrue(said[0].startswith("ready") and said[1].startswith("drawn"))
        raw = fb.read_bytes()
        self.assertEqual(raw[:W * H * 4], bytes(W * H * 4))                     # the other page untouched
        drawn = raw[W * H * 4:]
        px = lambda x, y: tuple(drawn[y * STRIDE + x * 4:y * STRIDE + x * 4 + 3])     # noqa: E731
        self.assertEqual(px(600, 300), (106, 79, 53))                           # the game behind, dimmed as the placeholder
        header = b"".join(drawn[y * STRIDE:y * STRIDE + 430 * 4] for y in range(20, 70))
        self.assertNotEqual(header, screen.bgrx(screen.PANEL) * (430 * 50))     # the logo and the name are drawn on the panel

@unittest.skipUnless(os.name == "posix", "select on a pipe: Linux (the SP)")
class RealChild(unittest.TestCase):
    def test_the_drawer_hears_its_child_without_waiting(self):
        script = "\n".join(["import sys", "print('ready 5', flush=True)", "for line in sys.stdin:",
                            "    print('drawn 1', flush=True)", ""])
        d = watcher.Drawer([sys.executable, "-c", script])
        deadline = time.monotonic() + 5
        got = []
        while "ready 5" not in got and time.monotonic() < deadline:
            got += d.lines()
            time.sleep(0.01)
        self.assertIn("ready 5", got)
        self.assertTrue(d.send({"sel": 0}))
        while "drawn 1" not in got and time.monotonic() < deadline:
            got += d.lines()
            time.sleep(0.01)
        self.assertIn("drawn 1", got)
        d.stop()
        self.assertIsNotNone(d.p.returncode)


if __name__ == "__main__":
    unittest.main()
